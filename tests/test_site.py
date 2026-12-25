"""Ochiq veb-sayt: sahifalar, kirish (raqamni botda tasdiqlash), o'quv yo'li, ariza, sertifikat."""
import re
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import learn_api, learn_files, site_api
from app import web_auth as WA
from app.agent_api import make_app
from app.bot import cabinet, learn_load, leads, weblogin
from app.db.models import (Base, Certificate, Lead, LearnProgress, LearnQuestion, LearnRun, LearnTest, LearnTopic, Setting, Staff, WebLogin,
                           WebSession)
from app.logic import figures
from app.logic import learn as L
from app.logic import learnfile as LF
from app.logic import onboard as OB
from app.logic import terms as T
from tests.test_goal import _init

H = {"X-Elnur": "1"}
ROZI = {"v": T.VERSION, "rozi": "katta"}
N_ALL = sum(len(l) for ss in LF.parse_text((Path(learn_api.__file__).parent / "content/mavzular.txt").read_text("utf-8")).order.values()
            for _, l in ss)


class FakeBot:
    def __init__(self):
        self.sent = []

    async def get_me(self):
        return NS(username="test_bot")

    async def send_message(self, chat, text, **kw):
        self.sent.append((chat, text))


@pytest.fixture
async def env(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    for m in (learn_api, site_api, WA, leads, weblogin, learn_load, learn_files):
        monkeypatch.setattr(m, "Session", sess)
    WA._hits.clear()
    cabinet._UNAME.clear()
    await learn_api.ensure_seed()
    bot = FakeBot()
    yield NS(db=sess, bot=bot, app=make_app(bot))
    cabinet._UNAME.clear()
    await eng.dispose()


async def post(c, path, **d):
    r = await c.post("/s/api/" + path, json=d, headers=H)
    return r.status, await r.json()


async def confirm(sess, link, tg, right=True):
    """Botdagi tugmani bosish."""
    code = link.split("start=w")[1]
    async with sess() as s:
        num = (await s.get(WebLogin, code)).num
    out = []

    async def ans(*a, **k): out.append(a)
    c = NS(data=f"wlg:{code}:{num if right else 0}", from_user=NS(id=tg, full_name="Vali Aliyev"), answer=ans, message=NS(edit_text=ans))
    await weblogin.choose(c)
    return out


async def login(c, env, tg):
    _, r = await post(c, "login/start", **ROZI)
    await confirm(env.db, r["link"], tg)
    _, p = await post(c, "login/poll")
    assert p["status"] == "ok"


async def right(sess, run, q, i):
    """To'g'ri javobning ko'rsatilgan o'rni."""
    async with sess() as s:
        r = (await s.execute(select(LearnRun).where(LearnRun.token == run))).scalar_one()
        return r.perms[i].index((await s.get(LearnQuestion, r.qids[i])).answer)


async def solve(c, env, kind, ref, good):
    _, r = await post(c, "run/start", kind=kind, ref=ref)
    for i, q in enumerate(r["qs"]):
        a = await right(env.db, r["run"], q, i)
        await post(c, "run/answer", run=r["run"], i=i, a=a if i < good else (a + 1) % len(q["o"]))
    await post(c, "run/finish", run=r["run"])
    return r


async def test_site_opens_and_assets_load(env):
    async with TestClient(TestServer(env.app)) as c:
        r = await c.get("/")
        html = await r.text()
        assert r.status == 200 and r.content_type == "text/html" and "ELNUR EDU" in html
        assert "noindex" in r.headers["X-Robots-Tag"]
        for x in [x for x in re.findall(r'(?:src|href)="([^"]+)"', html) if not x.startswith("http")]:
            assert (await c.get("/" + x)).status == 200, x
        assert (await c.get("/agent/ping")).status == 200
        for bad in ("/config.py", "/../config.py", "/site/index.html", "/.env"):
            assert (await c.get(bad)).status == 404


def test_seed_is_valid():
    d = L.seed()
    order = LF.parse_text((Path(learn_api.__file__).parent / "content/mavzular.txt").read_text("utf-8")).order
    codes = [c for ss in order.values() for _, l in ss for c, _ in l] + ["m2-12"]      # m2-12: geometriya rejasi kelguncha yashirin
    assert len(codes) == len(set(codes)) and set(d["content"]) <= set(codes)
    for q in d["questions"]:
        assert q["topic"] in codes and 0 <= q["answer"] < len(q["options"]) == len(set(q["options"]))
        assert not q.get("figure") or figures.check(q["figure"]) is None


def test_pct_and_pick():
    assert L.pct([1, 0, .5, 0]) == 40 and L.pct([1, 0, 1, 80]) == 90
    rows = [NS(id=i, level="oson" if i < 15 else "orta" if i < 24 else "qiyin") for i in range(30)]
    a = L.pick(rows, 10, set())
    assert [sum(q.level == x for q in a) for x in ("oson", "orta", "qiyin")] == [5, 3, 2]
    b = L.pick(rows, 10, {q.id for q in a})
    assert not {q.id for q in a} & {q.id for q in b}                        # qayta testda yangi savollar


async def test_api_needs_header_and_login(env):
    async with TestClient(TestServer(env.app)) as c:
        assert (await c.post("/s/api/me", json={})).status == 403           # boshqa saytdan so'rov
        st, r = await post(c, "me")
        assert st == 200 and r["user"] is None and "prog" not in r
        assert not any(k in str(r) for k in ("answer", "solution"))
        assert (await post(c, "step", code="m2-104", kind="dars"))[0] == 401
        assert (await post(c, "run/start", kind="test", ref="m2-104"))[1]["login"]


async def test_login_flow(env):
    async with TestClient(TestServer(env.app)) as c, TestClient(TestServer(make_app(env.bot))) as thief:
        _, r = await post(c, "login/start", **ROZI)
        assert (await post(c, "login/poll"))[1]["status"] == "yangi"
        await confirm(env.db, r["link"], 77)
        assert (await post(thief, "login/poll"))[1]["status"] == "eskirdi"  # boshqa brauzer kira olmaydi
        assert (await post(c, "login/poll"))[1]["status"] == "ok"
        assert (await post(c, "login/poll"))[1]["status"] == "eskirdi"      # bir martalik
        assert (await post(c, "me"))[1]["user"]["name"] == "Vali Aliyev"
        async with env.db() as s:
            tok = (await s.execute(select(WebSession))).scalar_one()
            assert len(tok.key) == 64 and tok.tg_id == 77
        await post(c, "logout")
        assert (await post(c, "me"))[1]["user"] is None
        _, r = await post(c, "login/start", **ROZI)
        await confirm(env.db, r["link"], 77, right=False)
        assert (await post(c, "login/poll"))[1]["status"] == "rad"


async def test_login_inside_telegram(env):
    async with TestClient(TestServer(env.app)) as c:
        assert (await post(c, "login/init", init="hash=soxta"))[0] == 400
        assert (await post(c, "login/init", init=_init(55), **ROZI))[0] == 200
        assert (await post(c, "me"))[1]["user"]


async def test_learning_path(env):
    async with TestClient(TestServer(env.app)) as c, TestClient(TestServer(make_app(env.bot))) as other:
        await login(c, env, 5)
        await login(other, env, 6)
        assert (await post(c, "step", code="m2-104", kind="dars"))[0] == 200
        assert (await post(c, "step", code="m2-07", kind="dars"))[0] == 400   # bo'sh mavzu
        _, r = await post(c, "run/start", kind="mashq", ref="m2-104")
        assert len(r["qs"]) == 10 and all("a" not in q and "s" not in q for q in r["qs"])
        a = await right(env.db, r["run"], None, 0)
        assert set((await post(c, "run/answer", run=r["run"], i=0, a=(a + 1) % 4))[1]) == {"ok"}   # vazifa: kalit topshirilguncha yopiq
        assert (await post(other, "run/answer", run=r["run"], i=1, a=0))[0] == 400
        assert (await post(c, "run/start", kind="mashq", ref="m2-104"))[1]["run"] == r["run"]   # davom etadi
        await post(c, "run/finish", run=r["run"])
        _, res = await post(c, "run/result", run=r["run"])
        assert res["items"][0]["m"] == (a + 1) % 4 and res["items"][0]["a"] == a and res["items"][0]["s"]
        assert (await post(c, "me"))[1]["prog"]["m2-104"] == [1, 0, 1, 0]
        assert "mistakes" not in (await post(other, "topic", code="m2-104"))[1]
        t = await solve(c, env, "test", "m2-104", 6)
        assert (await post(other, "run/result", run=t["run"]))[0] == 400
        assert (await post(c, "me"))[1]["prog"]["m2-104"][3] == 60
        assert (await post(c, "run/answer", run=t["run"], i=0, a=0))[0] == 400                 # topshirilgan
        t2 = await solve(c, env, "test", "m2-104", 8)
        _, res = await post(c, "run/result", run=t2["run"])
        assert res["p"] == 80 and sum(q["m"] == q["a"] for q in res["items"]) == 8
        assert (await post(c, "me"))[1]["prog"]["m2-104"][3] == 80
        assert (await post(other, "me"))[1]["prog"] == {}


def _bq(topic, i, part=None):
    return LearnQuestion(topic=topic, level="oson", sub="", text=f"{topic} {part} {i}", options=["1", "2", "3", "4"], answer=0, solution="", part=part)


async def test_exit_test_differs_from_task(env):
    async with env.db() as s:
        s.add_all([_bq("m2-07", i) for i in range(30)] + [_bq("m2-08", i, "vazifa") for i in range(12)] + [_bq("m2-08", i, "chiqish") for i in range(20)])
        await s.commit()
    async with TestClient(TestServer(env.app)) as c:
        await login(c, env, 5)
        for code, nv in (("m2-07", 10), ("m2-08", 12)):
            _, v = await post(c, "run/start", kind="mashq", ref=code)
            _, x = await post(c, "run/start", kind="test", ref=code)
            _, m = await post(c, "me")
            row = next(t for s in m["tracks"]["m2"]["sec"] for t in s["topics"] if t["c"] == code)
            assert (len(v["qs"]), len(x["qs"])) == (nv, 15) == (row["v"], row["x"])
            async with env.db() as s:
                a, b = [(await s.execute(select(LearnRun).where(LearnRun.token == r["run"]))).scalar_one().qids for r in (v, x)]
            assert not set(a) & set(b)


async def test_section_exam_repeats_old_sections(env):
    async with env.db() as s:
        ts = (await s.execute(select(LearnTopic).where(LearnTopic.track == "fz", LearnTopic.active).order_by(LearnTopic.pos))).scalars().all()
        one, two = [next(t for t in ts if t.sec_n == n) for n in (1, 2)]
        await s.execute(delete(LearnQuestion).where(LearnQuestion.topic.like("fz-%")))
        s.add_all([_bq(t.code, i) for t in (one, two) for i in range(40)])
        await s.commit()
    async with TestClient(TestServer(env.app)) as c:
        await login(c, env, 5)
        for n, old in ((1, 30), (2, 6)):
            r = await solve(c, env, "nazorat", f"fz:{n}", 21)
            async with env.db() as s:
                ids = (await s.execute(select(LearnRun).where(LearnRun.token == r["run"]))).scalar_one().qids
                got = [(await s.get(LearnQuestion, i)).topic for i in ids]
            assert len(got) == 30 and got.count(one.code) == old
        _, m = await post(c, "me")
        assert m["secs"] == {"fz:1": 70, "fz:2": 70} and [s["nz"] for s in m["tracks"]["fz"]["sec"][:3]] == [30, 30, 0]


async def test_review_schedule(env):
    async def prog():
        async with env.db() as s:
            return (await s.execute(select(LearnProgress).where(LearnProgress.topic == "m2-104"))).scalar_one()

    async def move():                                                # takrorlash kuni keldi
        async with env.db() as s:
            (await s.execute(select(LearnProgress).where(LearnProgress.topic == "m2-104"))).scalar_one().rev_due = date.today()
            await s.commit()
    async with TestClient(TestServer(env.app)) as c:
        await login(c, env, 5)
        await solve(c, env, "test", "m2-104", 6)
        assert (await prog()).rev_due is None                            # o'tmagan mavzu takrorlanmaydi
        await solve(c, env, "test", "m2-104", 8)
        assert (await prog()).rev_due == date.today() + timedelta(days=1)
        assert (await post(c, "run/start", kind="takror", ref=""))[1]["empty"]
        await move()
        assert (await post(c, "me"))[1]["review"]["n"] == 2
        for hit, stage, days in ((2, 1, 3), (2, 2, 7), (0, 1, 1), (2, 2, 7), (2, 3, 21), (2, 4, 45)):
            await move()
            await solve(c, env, "takror", "", hit)
            p = await prog()
            assert (p.rev_stage, p.rev_due) == (stage, date.today() + timedelta(days=days))
        await move()
        await solve(c, env, "takror", "", 2)
        assert (await prog()).rev_due is None                            # beshinchisidan keyin tugadi
        assert (await post(c, "me"))[1]["review"]["topics"] == 0


async def test_video_quiz(env):
    txt = """#MAVZU m2-07
video: %s
#DARS
sarlavha: a
matn: b
#VIDEOSAVOL
vaqt: 2:35
savol: ikkinchi
A) x
B) y
C) z
javob: C
yechim: chunki z
#VIDEOSAVOL
vaqt: 0:40
savol: birinchi
A) x
B) y
javob: A
#OXIRI
"""
    p = LF.finish(LF.parse_text(txt % "https://cdn.example.uz/dars.mp4"))
    assert not p.topics['m2-07'].errors and [q["t"] for q in p.topics['m2-07'].quiz] == [40, 155]
    assert LF.finish(LF.parse_text((txt % "").replace("0:40", "2:35"))).topics['m2-07'].errors
    assert LF.finish(LF.parse_text((txt % "").replace("0:40", "birozdan keyin"))).topics['m2-07'].errors
    x = LF.finish(LF.parse_text((txt % "").replace("vaqt: 0:40", "vaqt:"))).topics["m2-07"]      # vaqti keyin qo'yiladi
    assert not x.errors and x.warnings and x.quiz[-1]["t"] is None
    async with env.db() as s:
        await learn_files.save(s, p, {})
        await s.commit()
    async with TestClient(TestServer(env.app)) as c:
        _, t = await post(c, "topic", code="m2-07")
        assert [set(q) for q in t["videos"][0]["quiz"]] == [{"t", "q", "o"}] * 2         # kalit sahifaga berilmaydi
        assert (await post(c, "quiz", code="m2-07", i=1, a=0, n=1))[1] == {"ok": True, "right": False}
        assert (await post(c, "quiz", code="m2-07", i=1, a=1, n=2))[1] == {"ok": True, "right": False, "a": 2, "s": "chunki z"}
        assert (await post(c, "quiz", code="m2-07", i=0, a=0, n=1))[1]["right"]
        for bad in (dict(i=5, a=0, n=1), dict(i=0, a="0", n=1), dict(i=-1, a=0, n=1)):
            assert (await post(c, "quiz", code="m2-07", **bad))[0] == 400


async def test_many_videos(env):
    q = "#VIDEOSAVOL\nvaqt: %s\nsavol: %s\nA) x\nB) y\njavob: B\n"
    head = "#MAVZU m2-07\n#DARS\nsarlavha: a\nmatn: b\n"
    vids = lambda one, two: f"#VIDEO\nnomi: Bir\nhavola: {one}\n" + q % ("1:00", "s1") + f"#VIDEO\nnomi: Ikki\nhavola: {two}\n" + q % ("", "s2") + q % ("0:30", "s3")
    pack = lambda txt: LF.finish(LF.parse_text(txt + "#OXIRI\n"))
    p = pack(head + vids("", "https://youtu.be/abcdefghijk"))
    assert not p.topics["m2-07"].errors and [len(v["quiz"]) for v in p.topics["m2-07"].videos] == [1, 2]
    assert pack(head + q % ("1:00", "s") + vids("", "")).topics["m2-07"].errors                    # egasiz savol
    async def put(p, repo):
        async with env.db() as s:
            await learn_files.save(s, p, {}, repo=repo)
            await s.commit()
    async with TestClient(TestServer(env.app)) as c:
        await put(pack(head + vids("", "")), True)
        assert (await post(c, "topic", code="m2-07"))[1]["videos"] == []                      # havolasiz video ko'rinmaydi
        async with env.db() as s:                                                             # havola botdan qo'yildi
            t = (await s.execute(select(LearnTopic).where(LearnTopic.code == "m2-07"))).scalar_one()
            t.content = learn_files.set_video(t.content, 2, "ABCDEFGHIJK")
            await s.commit()
        await put(pack(head + vids("https://youtu.be/abcdefghijk", "")), True)                # yangilangan fayl uni o'chirmaydi
        _, t = await post(c, "topic", code="m2-07")
        assert [(v["h"], v["v"], [x["q"] for x in v["quiz"]]) for v in t["videos"]] == [("Bir", "abcdefghijk", ["s1"]), ("Ikki", "ABCDEFGHIJK", ["s3"])]
        assert (await post(c, "quiz", code="m2-07", v=1, i=0, a=1, n=1))[1]["right"]
        assert (await post(c, "quiz", code="m2-07", v=2, i=0, a=1, n=1))[0] == 400
    assert LF.links("m2-07 2 https://youtu.be/abcdefghijk")[0] == {"m2-07:2": "abcdefghijk"}
    assert learn_files.set_video({"video": "a"}, 2, "b")["videos"] == [{"h": "", "v": "a", "quiz": []}, {"h": "", "v": "b", "quiz": []}]


async def test_test_kind_hides_key_until_finish(env):
    async with TestClient(TestServer(env.app)) as c:
        await login(c, env, 5)
        _, r = await post(c, "run/start", kind="test", ref="m2-104")
        _, x = await post(c, "run/answer", run=r["run"], i=0, a=1)
        assert set(x) == {"ok"}
        assert (await post(c, "run/result", run=r["run"]))[0] == 400
        for bad in (dict(i=99, a=0), dict(i=0, a=9), dict(i="0", a=1), dict(i=True, a=1)):
            assert (await post(c, "run/answer", run=r["run"], **bad))[0] == 400
        assert (await post(c, "run/start", kind="test", ref="m1-01"))[1]["empty"]


async def test_guest_sample_and_level(env):
    async with TestClient(TestServer(env.app)) as c:
        r = await solve(c, env, "namuna", "", 5)
        assert len(r["qs"]) == 5 and (await post(c, "run/result", run=r["run"]))[1]["p"] == 100
        r = await solve(c, env, "daraja", "m2", 3)
        _, x = await post(c, "run/result", run=r["run"])
        assert x["start"] == x["items"][3]["c"]
        r = await solve(c, env, "daraja", "m2", 99)
        assert (await post(c, "run/result", run=r["run"]))[1]["start"].startswith("m2-")


async def test_open_goal_erase(env):
    async with TestClient(TestServer(env.app)) as c:
        await login(c, env, 5)
        await post(c, "open", code="m2-09")
        assert (await post(c, "way", f="Matematika", why="zzz", k="m2"))[0] == 400
        assert (await post(c, "way", f="Matematika", why="milliy", lvl="0", k="m2"))[0] == 200
        _, m = await post(c, "me")
        assert m["opened"] == ["m2-09"] and m["user"]["way"] == {"f": "Matematika", "why": "milliy", "lvl": "0", "k": "m2"}
        await solve(c, env, "variant", "m2", 4)
        assert (await post(c, "erase"))[0] == 200
        async with env.db() as s:
            for M in (LearnProgress, LearnRun, WebSession):
                assert not (await s.execute(select(func.count(M.id)))).scalar()
            assert await OB.erase(s, 5) == 0


async def test_lead_goes_to_admin(env):
    async with env.db() as s:
        s.add(Staff(full_name="Admin A", roles="admin", current_role="admin", tg_id=900))
        await s.commit()
    async with TestClient(TestServer(env.app)) as c:
        ok = dict(name="aliyev <b>vali", tel="90 555 01 23", ok=True, fan="Fizika")
        assert (await post(c, "lead", **ok))[0] == 400                       # belgilar bilan ism o'tmaydi
        ok["name"] = "aliyev vali"
        assert (await post(c, "lead", **{**ok, "tel": "12"}))[0] == 400
        assert (await post(c, "lead", **{**ok, "ok": False}))[0] == 400
        assert (await post(c, "lead", **ok))[0] == 200
        assert (await post(c, "lead", **ok))[0] == 200
        assert (await post(c, "lead", **ok))[0] == 200
        assert (await post(c, "lead", **ok))[0] == 429                       # soatiga 6 ta
    async with env.db() as s:
        x = (await s.execute(select(Lead))).scalar_one()                     # takror yozilmadi
        assert (x.child_name, x.phone, x.note) == ("Aliyev Vali", "+998905550123", "Saytdan")
    assert len(env.bot.sent) == 1 and env.bot.sent[0][0] == 900


async def test_certificate_check(env):
    async with env.db() as s:
        s.add(Certificate(kind="moc_level", ref="moc:1", who="z1", name="Test Odam", token="a1b2c3d4", data={"category": "Matematika", "date": "1-dekabr"}))
        await s.commit()
    async with TestClient(TestServer(env.app)) as c:
        _, r = await post(c, "cert", code="c1_a1b2c3d4")
        assert r["found"] and r["name"] == "Test Odam" and r["moc"]
        for bad in ("1_xxxx", "1", "1_", "", "²_a", "abc"):
            assert (await post(c, "cert", code=bad))[1] == {"ok": True, "found": False}


# ======================= kontent yuklash =======================
def _q(n, extra=""):
    return (f"#SAVOL\nqiyinlik: o‘rta\nkichik: Amallar\nsavol: {n} + [[1|2]] ni toping\nva yozing\nA) {n}\nB) {n}1\nC) {n}2\nD) {n}3\n"
            f"javob: B) {n}1\nyechim: 1) avval\nA) bu yechim ichida\n{extra}\n")


def test_file_parse():
    p = LF.finish(LF.parse_text(LF.TEMPLATE))
    t = p.topics["m2-87"]
    assert not p.errors and not t.errors and len(t.goals) == 3 and t.video == ""
    assert t.lesson[0]["f"] == ["2 + 3 · 4 = 2 + 12 = 14", "(2 + 3) · 4 = 5 · 4 = 20"] and "18 : 6 = 3\n2) Keyin" in t.questions[1]["solution"]
    assert t.questions[0]["answer"] == 0 and len(t.questions[0]["options"]) == 4
    q = LF.parse_text("#MAVZU m1-02\n" + _q(7)).topics["m1-02"].questions[0]
    assert q["text"].endswith("\nva yozing") and q["answer"] == 1 and q["level"] == "orta" and "A) bu yechim" in q["solution"]


@pytest.mark.parametrize("body,err", [
    (_q(1).replace("D) 13\n", ""), "javoblar"), (_q(1).replace("javob: B) 11", "javob: E"), "javob"), (_q(1) + _q(1), "takrori"),
    (_q(1).replace("|2]]", "|2]"), "kasr"), (_q(1).replace("D) 13", "D) 12"), "bir xil"), ("#MISOL\nsavol: x\nqadam: yolg'iz", "qadam"),
    ("#DARS\nmatn: a", "sarlavha"), ("#DARS\nsarlavha: a\nchizma: <svg><script>1</script></svg>", "1-dars"), ("", "bo'sh"),
    ("#DARS\nsarlavha: a\nchizma: <svg viewBox='0 0 1 1'>\n#OXIRI", "yopilmagan")])
def test_file_errors(body, err):
    p = LF.finish(LF.parse_text("#MAVZU m1-02\n" + body))
    assert err in " ".join(p.topics["m1-02"].errors), p.topics["m1-02"].errors


def test_solution_keeps_answer_line():
    """Yechimdagi «Javob: …» qatori yechimda qoladi va to'g'ri javob harfini o'zgartirmaydi."""
    q = LF.parse_text(LF.TEMPLATE).topics["m2-87"].questions[1]
    assert q["solution"].endswith("30 − 3 = 27\nJavob: 27") and q["answer"] == 3
    b = "#VAZIFA\nsavol: x\nA) 1\nB) 2\nC) 3\nD) 4\n"
    one = lambda t: LF.parse_text("#MAVZU m2-87\n" + b + t).topics["m2-87"].questions[0]                # noqa: E731
    q = one("javob: B\nyechim: Bir gap.\nJavob: D nuqta\nJavob: C")
    assert q["answer"] == 1 and q["solution"] == "Bir gap.\nJavob: D nuqta\nJavob: C"
    q = one("yechim: Bir gap.\nJavob: 2 sm\njavob: B")                                               # harf yechimdan keyin yozilgan
    assert q["answer"] == 1 and q["solution"] == "Bir gap.\nJavob: 2 sm"


def test_links():
    ok, bad = LF.links("m1-01 https://youtu.be/abcdefghijk?si=1\nfz-02: https://www.youtube.com/watch?app=desktop&v=ABCDEFGHIJ_\nsalom")
    assert ok == {"m1-01": "abcdefghijk", "fz-02": "ABCDEFGHIJ_"} and bad == ["salom"]
    assert LF.youtube("https://evil.uz/abcdefghijk") == ""


class LoadBot(FakeBot):
    def __init__(self, files):
        super().__init__()
        self.files, self.gone = files, []

    async def download(self, fid):
        import io
        return io.BytesIO(self.files[fid])

    async def send_document(self, chat, f, **kw):
        self.files["pdf1"] = f.data
        return NS(message_id=9, document=NS(file_id="pdf1"))

    async def delete_message(self, chat, mid):
        self.gone.append(mid)


async def test_bulk_load(env):
    import io
    import zipfile
    out = []

    async def ans(*a, **k): out.append((a[0] if a else "", k))
    msg = NS(answer=ans, edit_reply_markup=ans)
    boss, other = NS(id=900), NS(id=901)
    async with env.db() as s:
        s.add(Staff(tg_id=900, full_name="Rahbar", roles="rahbar", current_role="rahbar"))
        s.add(Staff(tg_id=901, full_name="Ustoz", roles="oqituvchi", current_role="oqituvchi"))
        await s.commit()
        old = (await s.execute(select(func.count(LearnQuestion.id)).where(LearnQuestion.topic == "m2-104", LearnQuestion.active))).scalar()
    assert old > 0
    txt = ("#TARTIB fz\nbolim: Yangi bo'lim\nfz-02 |\nfz-990 | Yangi mavzu\n#MAVZU fz-990\n" + "".join(_q(i) for i in range(12))
           + "#MAVZU m2-104\n" + _q(5) + "#MAVZU fz-02\n#SAVOL\nsavol: chala\n#MAVZU bi-999\nnomi: Yo'q\n#MARKAZ\nmanzil: Sinov ko'chasi\nxarita: javascript:1\n#KURS\nnomi: Kimyo\nnarx: 1 so'm")
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("a/hammasi.txt", txt)
        z.writestr("fz-990 konspekt.pdf", b"%PDF-1.4 x")
        z.writestr("nomsiz.pdf", b"%PDF")
    bot = LoadBot({"zip": b.getvalue()})
    doc = NS(file_name="k.zip", file_id="zip", file_size=100, mime_type="application/zip")
    await learn_load.got_doc(NS(document=doc, from_user=other, answer=ans, caption=None), bot)
    assert not out                                           # faqat rahbar
    await learn_load.got_doc(NS(document=doc, from_user=boss, answer=ans, caption=None), bot)
    rep, kw = out[-1]
    assert "❌ <code>fz-02</code>" in rep and "✅ <code>fz-990</code>" in rep and "bunday mavzu yo'lda yo'q" in rep and "yashirinadi" in rep and "nomsiz.pdf" in rep
    data = kw["reply_markup"].inline_keyboard[0][0].callback_data
    n = len(out)
    await learn_load.confirm(NS(data=data, from_user=other, answer=ans, message=msg), bot)
    assert "Eskirgan" in out[n][0]
    await learn_load.confirm(NS(data=data, from_user=boss, answer=ans, message=msg), bot)
    assert "Mavzu: 2" in out[-1][0] and "PDF: 1" in out[-1][0] and bot.gone == [9]
    async with env.db() as s:
        act = [t.code for t in (await s.execute(select(LearnTopic).where(LearnTopic.track == "fz", LearnTopic.active).order_by(LearnTopic.pos))).scalars()]
        assert act == ["fz-02", "fz-990"]
        new = (await s.execute(select(LearnTopic).where(LearnTopic.code == "fz-990"))).scalar_one()
        top = (await s.execute(select(func.max(LearnTopic.sec_n)).where(LearnTopic.track == "fz"))).scalar()
        assert new.sec_n == top == 15                        # yangi bo'lim eski bo'lim raqamini egallamaydi
        assert (await s.execute(select(func.count(LearnQuestion.id)).where(LearnQuestion.topic == "m2-104", LearnQuestion.active))).scalar() == 1
        assert (await s.execute(select(func.count(LearnQuestion.id)).where(LearnQuestion.topic == "m2-104"))).scalar() == old + 1
        t = (await s.execute(select(LearnTopic).where(LearnTopic.code == "m2-104"))).scalar_one()
        assert t.content["lesson"]                           # berilmagan qism o'zgarmaydi
        assert (await s.get(Setting, "site:info")).value["markaz"] == {"manzil": "Sinov ko'chasi"}

    # botdagi video va matnli havola
    async def rep_(*a, **k): out.append((a[0], k))
    v = NS(video=NS(file_id="vid", file_name=None), caption="FZ 990 dars", from_user=boss, answer=ans, reply=rep_)
    await learn_load.got_video(v)
    assert "Video qo'yildi" in out[-1][0]
    v.caption = "kodsiz"
    await learn_load.got_video(v)
    assert "Qaysi mavzu" in out[-1][0]
    env.app["bot"] = bot
    async with TestClient(TestServer(env.app)) as c:
        _, r = await post(c, "topic", code="fz-990")
        assert r["lesson"] == [{"h": "Yangi mavzu", "p": ""}] and r["tgv"] == "https://t.me/test_bot?start=vfz-990" and "vid" not in str(r["videos"])
        assert r["pdf"] == "/s/pdf/fz-990"
        g = await c.get("/s/pdf/fz-990")
        assert g.status == 200 and g.content_type == "application/pdf" and (await g.read()).startswith(b"%PDF")
        assert (await c.get("/s/pdf/fz-02")).status == 404
        _, i = await post(c, "info")
        assert i["site"]["kurs"][0]["nomi"] == "Kimyo"
    sent = []

    async def av(fid, **k): sent.append((fid, k))
    assert await learn_load.send_video(NS(answer_video=av, answer=ans), "vfz-990") and sent[0][0] == "vid" and sent[0][1]["protect_content"]
    assert not await learn_load.send_video(NS(answer_video=av, answer=ans), "vali")

    async def clear(): out.append(("clear", {}))
    await learn_load.got_text(NS(text="m2-07 https://youtu.be/abcdefghijk\nzz", from_user=boss, answer=ans), NS(clear=clear))
    assert "1 ta mavzuga" in out[-1][0] and "zz" in out[-1][0]


def test_zip_bad():
    assert LF.read("a.zip", b"yomon").errors and LF.read("a.txt", b"\xff\xfe\x00").errors
    assert LF.read("a.txt", b"salom").empty
    assert LF.parse_text("#MARKAZ\nmanzil:\n#KURS\nnomi:").empty          # bo'sh qolip eskisini o'chirmaydi


async def _codes(s, *codes):
    return dict((await s.execute(select(LearnTopic.code, LearnTopic.title).where(LearnTopic.code.in_(codes)))).all())


async def test_plan_applied_once(env):
    """Ro'yxat bir marta qo'yiladi; qayta ishga tushganda rahbar o'zgartirgani buzilmaydi, versiya oshsa faqat o'sha yo'l yangilanadi."""
    async with env.db() as s:
        rows = {t.code: t for t in (await s.execute(select(LearnTopic).where(LearnTopic.active))).scalars()}
        assert len(rows) == N_ALL and not [c for c in rows if c[:2] == "m1"] and [c for c in rows if c[:2] == "gm"] == ["gm-73", "gm-91", "gm-92", "gm-93", "gm-94"]
        sec: dict = {}
        for t in rows.values():
            sec.setdefault((t.track, t.sec_n), set()).add(t.sec)
        assert all(len(v) == 1 for v in sec.values())
        rows["bi-01"].title = "Rahbar nomi"
        await s.commit()
    await learn_api.ensure_seed()
    async with env.db() as s:
        assert (await _codes(s, "bi-01"))["bi-01"] == "Rahbar nomi"
        (await s.get(Setting, "learn:plan")).value = {**learn_api.PLAN, "fz": 2}
        (await s.execute(select(LearnTopic).where(LearnTopic.code == "fz-01"))).scalar_one().title = "Eski"
        await s.commit()
    await learn_api.ensure_seed()
    async with env.db() as s:
        got = await _codes(s, "bi-01", "fz-01")
        assert got["bi-01"] == "Rahbar nomi" and got["fz-01"] != "Eski"


async def test_plan_upgrades_old_base(env):
    """Eski ro'yxatli server: namuna savollar yangi mavzusiga ko'chadi, chiqqan mavzular yashirinadi, natija va dars o'chmaydi."""
    async with env.db() as s:
        n = (await s.execute(select(func.count(LearnQuestion.id)))).scalar()
        for q in (await s.execute(select(LearnQuestion).where(LearnQuestion.topic == "m2-104"))).scalars():
            q.topic = "m2-06"
        s.add(LearnTopic(code="m2-06", track="m2", sec_n=2, sec="Tenglamalar", pos=1500, title="Tenglama va sistemalar", content={"lesson": [{"h": "x"}]}))
        s.add(LearnTopic(code="gm-15", track="gm", sec_n=1, sec="A", pos=2000, title="Balandlik", content={}))
        s.add(LearnProgress(tg_id=5, topic="m2-06", best=80))
        await s.delete(await s.get(Setting, "learn:plan"))
        await s.commit()
    await learn_api.ensure_seed()
    async with env.db() as s:
        cnt = lambda *w: select(func.count(LearnQuestion.id)).where(*w)                                  # noqa: E731
        assert (await s.execute(cnt())).scalar() == n and (await s.execute(cnt(LearnQuestion.topic == "m2-104"))).scalar() == 10
        hid = {t.code: t for t in (await s.execute(select(LearnTopic).where(LearnTopic.active.is_(False)))).scalars()}
        assert set(hid) == {"m2-06", "gm-15"} and hid["m2-06"].content["lesson"]
        assert (await s.execute(select(LearnProgress.best))).scalar() == 80
    async with TestClient(TestServer(env.app)) as c:
        await login(c, env, 5)
        _, m = await post(c, "me")
        assert list(m["tracks"]) == list(L.TRACKS) and [t["c"] for x in m["tracks"]["gm"]["sec"] for t in x["topics"]] == ["gm-73", "gm-91", "gm-92", "gm-93", "gm-94"] and m["prog"]["m2-06"][3] == 80


async def test_note_reaches_boss(env):
    async with env.db() as s:
        s.add_all([Staff(full_name="Rahbar", tg_id=1, current_role="rahbar", active=True), Staff(full_name="Admin", tg_id=2, current_role="admin", active=True)])
        s.add_all([_bq("gm-73", i) for i in range(60)])
        await s.commit()
    async with TestClient(TestServer(env.app)) as c:
        assert (await post(c, "note", code="gm-73", text="salom dunyo"))[0] == 401
        await login(c, env, 5)
        env.bot.sent.clear()
        assert (await post(c, "note", code="gm-73", text=" "))[0] == 400 and (await post(c, "note", code="gm-99", text="xato bor"))[0] == 400
        assert (await post(c, "note", code="gm-73", place="Vazifa, 4-savol", text="3 < 5 chizma yo'q"))[0] == 200
        assert [i for i, _ in env.bot.sent] == [1] and "Konus" in env.bot.sent[0][1] and "3 &lt; 5" in env.bot.sent[0][1]
        async with env.db() as s:
            assert "Oxirgi fikrlar" in (await learn_load._card(s, "gm-73"))[0]
        async with env.db() as s:                                                              # bitta mavzuli bo'limda nazorat yo'q
            await s.execute(delete(LearnTopic).where(LearnTopic.code.in_(["gm-91", "gm-92", "gm-93", "gm-94"])))
            await s.commit()
        assert (await post(c, "run/start", kind="nazorat", ref="gm:1"))[1]["empty"]
        assert (await post(c, "me"))[1]["tracks"]["gm"]["sec"][0]["nz"] == 0
        for _ in range(19):
            await post(c, "note", code="gm-73", text="yana bitta")
        assert (await post(c, "note", code="gm-73", text="yigirma birinchi"))[0] == 400


def test_three_digit_codes():
    p = LF.parse_text("#TARTIB m2\nbolim: A\nm2-99 | Bir\nm2-100 | Ikki\n#MAVZU m2-100\nnomi: Ikki")
    assert not p.errors and [c for c, _ in p.order["m2"][0][1]] == ["m2-99", "m2-100"] and "m2-100" in p.topics
    assert LF.links("m2-100 https://youtu.be/abcdefghijk")[0] == {"m2-100": "abcdefghijk"}


# ======================= bo'lim nazorati va sinov imtihoni =======================
def _tq(n, link="m2-01"):
    return _q(n).replace("kichik: Amallar", f"mavzu: {link}")


def _pack(txt):
    return LF.finish(LF.parse_text(txt))


def test_tests_parse():
    p = _pack("#NAZORAT m2-87\nvaqt: 30 daqiqa\nsavollar: 10\n" + "".join(_tq(i) for i in range(12))
              + "#IMTIHON m2 1\nnomi: Birinchi\nizoh: a\nb\n" + "".join(_tq(i, "m2-104") for i in range(10)))
    a, b = p.tests.values()
    assert not p.errors and not a.errors and not b.errors and (a.minutes, a.count, len(a.questions)) == (30, 10, 12)
    assert (b.ref, b.title, b.note, b.questions[0]["link"], b.questions[0]["sub"]) == ("m2:1", "Birinchi", "a\nb", "m2-104", "")
    assert not _pack("#IMTIHON m2 1\nholat: yopiq").tests["imtihon m2 1"].errors


@pytest.mark.parametrize("txt,err", [
    ("#IMTIHON m2 1\n" + _tq(1), "kamida 10"), ("#IMTIHON zz 1\n" + _tq(1), "yo'l va raqam"), ("#NAZORAT 5\n", "mavzu kodi"),
    ("#IMTIHON m2 1\nsavollar: 50\n" + "".join(_tq(i) for i in range(10)), "«savollar: 50»"), ("#IMTIHON m2 1\nvaqt: ko'p\n", "«vaqt»"),
    ("#IMTIHON m2 1\n#DARS\nsarlavha: a\nmatn: b", "faqat #MAVZU"), ("#IMTIHON m2 1\nholat: yopiq\n#IMTIHON m2 1\nholat: yopiq", "ikki marta")])
def test_tests_errors(txt, err):
    p = _pack(txt)
    assert err in " ".join(p.errors + [e for t in p.tests.values() for e in t.errors])


def test_spread_even():
    rows = [NS(id=i, topic=f"t{i % 5}", link=None, level=("oson", "orta", "qiyin")[i // 5 % 3]) for i in range(100)]
    got = L.spread(rows, 20, set())
    assert len({q.id for q in got}) == 20 and {sum(q.topic == f"t{k}" for q in got) for k in range(5)} == {4}
    assert [sum(q.level == v for q in got) for v in ("oson", "orta", "qiyin")] == [10, 6, 4]
    assert not {q.id for q in L.spread(rows, 20, {q.id for q in got})} & {q.id for q in got}


async def _load(env, txt):
    p = _pack(txt)
    async with env.db() as s:
        ts = await learn_load._topics(s)
        learn_load.unknown(p, {t.code: t.title for t in ts}, {t.code: (t.track, t.sec_n) for t in ts})
        r = await learn_load.save(s, p, {})
        await s.commit()
    return p, r


async def test_own_tests_run(env):
    nz = "#NAZORAT m2-01\n" + "".join(_tq(i, "m2-88") for i in range(10))
    p, r = await _load(env, nz + "#IMTIHON m2 2\nnomi: Ikkinchi\nvaqt: 40\n" + "".join(_tq(i + 50, "m2-104") for i in range(11))
                       + "#IMTIHON m2 3\n" + "".join(_tq(i, "m2-06") for i in range(10)))
    assert r["tests"] == 2 and "m2-06" in learn_load.report(p, {})                    # yo'q mavzuga bog'langan imtihon yuklanmaydi
    async with TestClient(TestServer(env.app)) as c:
        assert (await post(c, "run/start", kind="imtihon", ref="m2:2"))[1]["login"]
        await login(c, env, 5)
        _, m = await post(c, "me")
        sec = m["tracks"]["m2"]["sec"]
        assert sec[0]["own"]["n"] == 10 and sec[0]["own"]["min"] is None and sec[1]["own"] is None and sec[0]["q"] == 0
        assert [(x["no"], x["t"], x["n"], x["min"]) for x in m["tracks"]["m2"]["exams"]] == [(2, "Ikkinchi", 11, 40)]
        t = await solve(c, env, "nazorat", f"m2:{sec[0]['n']}", 7)
        _, x = await post(c, "run/result", run=t["run"])
        assert x["p"] == 70 and {q["c"] for q in x["items"]} == {"m2-88"} and x["items"][0]["t"].startswith("Tub")
        _, e = await post(c, "run/start", kind="imtihon", ref="m2:2")
        assert 2390 < e["left"] <= 2400 and len(e["qs"]) == 11 and "a" not in e["qs"][0] and e["qs"][0]["q"].startswith("50")
        a = await right(env.db, e["run"], None, 0)
        await post(c, "run/answer", run=e["run"], i=0, a=a)
        async with env.db() as s:                                                     # sahifa yopildi, vaqt tugadi
            x = (await s.execute(select(LearnRun).where(LearnRun.token == e["run"]))).scalar_one()
            x.ends_at -= learn_api.timedelta(hours=1)
            await s.commit()
        _, m = await post(c, "me")
        assert m["exams"] == {"m2:2": 9} and m["secs"] == {f"m2:{sec[0]['n']}": 70} and m["hist"][0]["t"] == "Ikkinchi"
        assert (await post(c, "run/start", kind="imtihon", ref="m2:9"))[1]["empty"]
        await _load(env, "#IMTIHON m2 2\nholat: yopiq")
        assert (await post(c, "me"))[1]["tracks"]["m2"]["exams"] == []
        assert (await post(c, "run/start", kind="imtihon", ref="m2:2"))[1]["empty"]
    async with env.db() as s:
        assert len((await s.execute(select(LearnTest))).scalars().all()) == 2


async def test_two_tests_same_section(env):
    q = "".join(_tq(i) for i in range(10))
    p, r = await _load(env, "#NAZORAT m2-01\n" + q + "#NAZORAT m2-88\n" + q)
    assert r["tests"] == 1 and "ikkita nazorat" in p.tests["nazorat m2-88"].errors[0]


# ======================= repodagi mavzu fayllari o'zi qo'yiladi =======================
def test_repo_files_valid():
    order = LF.parse_text((Path(learn_api.__file__).parent / "content/mavzular.txt").read_text("utf-8")).order
    names = {c for ss in order.values() for _, l in ss for c, _ in l}
    seen = set()
    for f in sorted(learn_files.DIR.glob("*.txt")):
        p = LF.read(f.name, f.read_bytes())
        assert not p.errors and not p.empty, f.name
        for x in [*p.topics.values(), *p.tests.values()]:
            assert not x.errors, (f.name, x.errors)
        assert set(p.topics) <= names and not set(p.topics) & seen, f.name
        seen |= set(p.topics)


async def _view(env, code="m2-87"):
    async with env.db() as s:
        t = (await s.execute(select(LearnTopic).where(LearnTopic.code == code))).scalar_one()
        return dict(t.content or {}), sorted(q.text for q in await learn_files._active(s, code))


async def test_repo_load_cycle(env, monkeypatch, tmp_path):
    monkeypatch.setattr(learn_files, "DIR", tmp_path)
    mk = lambda h, a, b: f"#MAVZU m2-87\n#DARS\nsarlavha: {h}\nmatn: x\n" + "".join(_q(i) for i in range(a, b))       # noqa: E731
    f = tmp_path / "m2-87.txt"
    f.write_text(mk("Bir", 0, 3), "utf-8")
    (tmp_path / "yomon.txt").write_text("#MAVZU m2-01\n#DARS\nmatn: sarlavhasiz", "utf-8")
    assert await learn_files.load_repo() == ["m2-87 Natural sonlar va ular ustida amallar"]
    assert await learn_files.load_repo() == []                                        # ikkinchi marta qo'yilmaydi
    c, q = await _view(env)
    assert c["lesson"][0]["h"] == "Bir" and len(q) == 3 and "own" not in c and not (await _view(env, "m2-01"))[0]

    f.write_text(mk("Ikki", 10, 14), "utf-8")                                         # fayl yangilandi
    assert len(await learn_files.load_repo()) == 1
    c, q = await _view(env)
    assert c["lesson"][0]["h"] == "Ikki" and len(q) == 4

    out = []

    async def ans(*a, **k): out.append((a, k))
    boss = NS(id=900)
    async with env.db() as s:
        s.add(Staff(tg_id=900, full_name="Rahbar", roles="rahbar", current_role="rahbar"))
        await s.commit()
    await learn_load.got_text(NS(text="M2-87", from_user=boss, answer=ans), None)
    btns = [b[0].callback_data for b in out[-1][1]["reply_markup"].inline_keyboard]
    assert btns == ["lkm:del:m2-87", "lkm:back:m2-87"] and "Savol: 4" in out[-1][0][0]
    tap = lambda d, u=boss: learn_load.topic_cb(NS(data=d, from_user=u, answer=ans, message=NS(edit_text=ans)))      # noqa: E731
    await tap(btns[1])
    assert (await _view(env))[0]["lesson"][0]["h"] == "Bir" and len((await _view(env))[1]) == 3
    await tap(btns[1])
    assert (await _view(env))[0]["lesson"][0]["h"] == "Ikki"
    await tap(btns[0], NS(id=5))
    assert len((await _view(env))[1]) == 4                                             # begona odam o'chira olmaydi
    await tap(btns[0])
    assert await _view(env) == ({}, []) and await learn_files.load_repo() == []       # olingan mavzu o'zi qaytib kelmaydi
    await tap(btns[1])
    assert len((await _view(env))[1]) == 4

    await _load(env, "#MAVZU m2-87\n" + "".join(_q(i) for i in range(30, 35)))         # botdan savollar yuklandi
    f.write_text(mk("Uch", 50, 52), "utf-8")
    await learn_files.load_repo()
    c, q = await _view(env)
    assert c["lesson"][0]["h"] == "Uch" and len(q) == 5 and q[0].startswith("30")      # qo'lda yuklangan savollar qoldi
    f.unlink()
    await learn_files.load_repo()
    assert len((await _view(env))[1]) == 5                                             # qo'lda tahrirlangan mavzu o'chmaydi


async def test_repo_keeps_earlier_manual(env, monkeypatch, tmp_path):
    """Bu tizimdan oldin botdan yuklangan boshqa matn saqlanadi; xuddi shu matn yoki namuna bo'lsa, fayl boshqaradi."""
    monkeypatch.setattr(learn_files, "DIR", tmp_path)
    async with env.db() as s:
        rows = {t.code: t for t in (await s.execute(select(LearnTopic))).scalars()}
        rows["fz-18"].content = {"lesson": [{"h": "Rahbar matni", "p": "a"}]}
        await s.commit()
    for c in ("fz-18", "m2-104"):
        (tmp_path / f"{c}.txt").write_text(f"#MAVZU {c}\n#DARS\nsarlavha: Fayl\nmatn: x\n" + _q(1), "utf-8")
    await learn_files.load_repo()
    c, q = await _view(env, "fz-18")
    assert c["lesson"][0]["h"] == "Rahbar matni" and len(q) == 1
    c, q = await _view(env, "m2-104")
    assert c["lesson"][0]["h"] == "Fayl" and len(q) == 1


async def test_tell_boss(env):
    async with env.db() as s:
        s.add(Staff(tg_id=900, full_name="Rahbar", roles="rahbar", current_role="rahbar"))
        await s.commit()
    await learn_load.tell_boss(env.bot, ["m2-87 A & B"])
    assert env.bot.sent[0][0] == 900 and "A &amp; B" in env.bot.sent[0][1]
