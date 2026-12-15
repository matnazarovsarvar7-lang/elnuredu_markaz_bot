"""Testlar Mini App'da: so'rash → rahbar fayl yuklaydi → o'qituvchi tasdiqlaydi → natija kiritish → yakunlash."""
from datetime import date, time

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import online_api as API
from app.db.models import Base, Enrollment, Exam, Group, Staff, Student, Test, TestPaper
from tests.test_goal import _init
from tests.test_tests import build


class Bot:
    def __init__(self): self.sent = []
    async def send_message(self, chat_id, text, **kw): self.sent.append((chat_id, text))
    async def send_photo(self, chat_id, *a, **kw): self.sent.append((chat_id, "photo"))
    async def send_media_group(self, chat_id, *a, **kw): self.sent.append((chat_id, "media"))
    async def send_document(self, chat_id, *a, **kw): self.sent.append((chat_id, "doc"))


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    import sys
    for _n, _m in list(sys.modules.items()):
        if _n.startswith("app.") and hasattr(_m, "Session"):
            monkeypatch.setattr(_m, "Session", sess)
    from app.db import session as DS
    monkeypatch.setattr(DS, "Session", sess)
    async with sess() as s:
        boss = Staff(full_name="Rahbar", tg_id=32, roles="rahbar", current_role="rahbar", phone="+998900000032")
        tea = Staff(full_name="Ustoz", tg_id=34, roles="oqituvchi", current_role="oqituvchi", phone="+998900000034")
        oth = Staff(full_name="Boshqa", tg_id=35, roles="oqituvchi", current_role="oqituvchi", phone="+998900000035")
        adm = Staff(full_name="Admin", tg_id=33, roles="admin", current_role="admin", phone="+998900000033")
        s.add_all([boss, tea, oth, adm]); await s.flush()
        g = Group(name="9-sinf", days="har", start_time=time(16, 0), teacher_id=tea.id)
        s.add(g); await s.flush()
        for n in ("Ali Valiyev", "Bobur Karimov"):
            st = Student(full_name=n); s.add(st); await s.flush()
            s.add(Enrollment(student_id=st.id, group_id=g.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1)))
        await s.commit()
        gid = g.id
    app = web.Application()
    app["bot"] = Bot()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess, c.bot, c.gid = sess, app["bot"], gid
        yield c
    await eng.dispose()


async def _p(cli, path, tg, **kw):
    return await (await cli.post("/o/api/st/t/" + path, json={"init": _init(tg), **kw})).json()


async def test_roles(cli):
    for tg in (33, 999):
        assert not (await _p(cli, "list", tg))["ok"]
    assert (await cli.post("/o/api/st/t/list", json={})).status == 403


async def test_request_validation_and_ownership(cli):
    assert not (await _p(cli, "request", 35, gid=cli.gid, topic="Kasrlar", n=10))["ok"]        # boshqa o'qituvchi guruhi
    assert not (await _p(cli, "request", 34, gid=cli.gid, topic="ab", n=10))["ok"]
    assert not (await _p(cli, "request", 34, gid=cli.gid, topic="Kasrlar", n=3))["ok"]
    assert not (await _p(cli, "request", 34, gid=cli.gid, topic="Kasrlar", n=10, tokens=["yo'q"]))["ok"]
    assert not (await _p(cli, "request", 34, gid=cli.gid, topic="Kasrlar", n=10, planned="kecha"))["ok"]
    r = await _p(cli, "request", 34, gid=cli.gid, topic="Kasrlar", n=10, planned="2026-12-05")
    assert r["ok"] and r["tid"]
    assert any(c == 32 for c, _ in cli.bot.sent)                                                # rahbarga bordi
    lst = await _p(cli, "list", 34)
    t = lst["tests"][0]
    assert t["status"] == "sorov" and t["can_cancel"] and not t["can_upload"] and not t["can_review"]
    lb = (await _p(cli, "list", 32))["tests"][0]
    assert lb["can_upload"]
    assert not (await _p(cli, "list", 35))["tests"]                                              # boshqa o'qituvchi ko'rmaydi
    assert (await _p(cli, "cancel", 34, tid=r["tid"]))["ok"]


async def test_full_cycle(cli):
    async with cli.sess() as s:
        g = await s.get(Group, cli.gid)
        ex = Exam(group_id=g.id, date=date(2026, 12, 3), week=date(2026, 11, 30), status="reja")
        s.add(ex); await s.commit(); eid = ex.id
    ro = await _p(cli, "roster", 34, gid=cli.gid, eid=eid)
    assert ro["ok"] and len(ro["students"]) == 2 and not any(x["taken"] for x in ro["students"])
    assert not (await _p(cli, "roster", 35, gid=cli.gid))["ok"]
    r = await _p(cli, "request", 34, gid=cli.gid, eid=eid, topic="Kasrlar", n=10)
    assert r["ok"]
    tid = r["tid"]
    assert not (await _p(cli, "upload", 34, tid=tid, text=build()))["ok"]                       # o'qituvchi yuklay olmaydi
    bad = await _p(cli, "upload", 32, tid=tid, text="#TEST\nsavollar_soni: 10\n#OXIRI\n" + "x" * 30)
    assert not bad["ok"]
    up = await _p(cli, "upload", 32, tid=tid, text=build())
    assert up["ok"], up
    rv = await _p(cli, "review", 34, tid=tid)
    assert rv["ok"] and rv["questions"] and "<b>" not in up["summary"]
    assert not (await _p(cli, "review", 35, tid=tid))["ok"]
    assert not (await _p(cli, "approve", 35, tid=tid))["ok"]
    assert (await _p(cli, "return", 34, tid=tid, note="3-savol xato"))["ok"]
    async with cli.sess() as s:
        assert (await s.get(Test, tid)).status == "qaytarildi"
    up = await _p(cli, "upload", 32, tid=tid, text=build())
    assert up["ok"]
    assert (await _p(cli, "approve", 34, tid=tid))["ok"]
    pp = await _p(cli, "papers", 34, tid=tid)
    assert pp["ok"] and len(pp["items"]) == 2 and not pp["finished"]
    p1, p2 = pp["items"]
    async with cli.sess() as s:
        key = (await s.get(TestPaper, p1["pid"])).key
    a = await _p(cli, "ans", 34, pid=p1["pid"], text=key)
    assert a["ok"] and a["correct"] == len(key)
    assert not (await _p(cli, "ans", 35, pid=p1["pid"], text=key))["ok"]
    assert not (await _p(cli, "ans", 34, pid=p1["pid"], text="A"))["ok"]                        # uzunligi mos emas
    w = await _p(cli, "finish", 34, tid=tid)
    assert w["ok"] and w.get("warn") == "left"                                                    # ikkinchisi kiritilmagan
    assert (await _p(cli, "absent", 34, pid=p2["pid"]))["ok"]
    f = await _p(cli, "finish", 34, tid=tid)
    assert f["ok"] and not f.get("warn"), f
    async with cli.sess() as s:
        assert (await s.get(Exam, eid)).status == "otdi"
    assert (await _p(cli, "papers", 34, tid=tid))["finished"]


async def test_format_choice_kept_until_review_and_online_approve(cli):
    """Onlayn/qog'oz tanlovi so'rovdan tasdiqlashgacha saqlanadi; onlayn tasdiqda chop etilmaydi."""
    r = await _p(cli, "request", 34, gid=cli.gid, topic="Kasrlar", n=10, fmt="online")
    tid = r["tid"]
    async with cli.sess() as s:
        assert (await s.get(Test, tid)).meta["want"] == "online"
    assert (await _p(cli, "upload", 32, tid=tid, text=build()))["ok"]
    rv = await _p(cli, "review", 34, tid=tid)
    assert rv["want"] == "online"
    cli.bot.sent.clear()
    assert (await _p(cli, "approve", 34, tid=tid, online=True))["ok"]
    async with cli.sess() as s:
        t = await s.get(Test, tid)
        assert t.meta["mode"] == "online" and t.meta["want"] == "online"
    assert not any(tg == 33 and what == "doc" for tg, what in cli.bot.sent)          # adminga chop etishga bormadi


async def test_default_format_is_paper_and_admin_gets_print(cli):
    r = await _p(cli, "request", 34, gid=cli.gid, topic="Kasrlar", n=10, fmt="qogoz")
    tid = r["tid"]
    assert (await _p(cli, "upload", 32, tid=tid, text=build()))["ok"]
    assert (await _p(cli, "review", 34, tid=tid))["want"] == "qogoz"
    cli.bot.sent.clear()
    assert (await _p(cli, "approve", 34, tid=tid))["ok"]
    async with cli.sess() as s:
        assert (await s.get(Test, tid)).meta["mode"] == "qogoz"
    assert any(tg == 33 and what == "doc" for tg, what in cli.bot.sent)               # admin chop etadi


async def test_own_upload_online_skips_printing(cli):
    from app.bot import tests_flow as TF
    cli.bot.sent.clear()
    r = await TF.ingest_test_file(cli.bot, 34, build(), {"gid": cli.gid, "fmt": "online"}, 34)
    assert r["own"]
    async with cli.sess() as s:
        t = await s.get(Test, r["tid"])
        assert t.status == "tasdiq" and t.meta["mode"] == "online"
        assert len((await s.execute(select(TestPaper).where(TestPaper.test_id == t.id))).scalars().all()) == 2
    assert not any(tg == 33 and what == "doc" for tg, what in cli.bot.sent)
    assert any(tg == 34 and "onlayn" in str(w).lower() for tg, w in cli.bot.sent)         # ochish tugmasi taklifi


async def test_boss_report_only_finished(cli):
    from datetime import datetime, timedelta
    from app import test_online as TO
    from app.bot import tests_flow as TF
    r = await TF.ingest_test_file(cli.bot, 34, build(), {"gid": cli.gid, "fmt": "online"}, 34)
    tid = r["tid"]
    rep = await _p(cli, "rep", 32)
    assert rep["ok"] and rep["items"] == []                                 # onlayn hali ochilmagan — hisobotda yo'q
    assert not (await _p(cli, "rep", 34))["ok"]                             # ustoz hisobotni ko'ra olmaydi
    assert (await TO.open_online(cli.bot, 34, tid, 30, datetime.now() + timedelta(hours=3)))["ok"]
    assert (await _p(cli, "rep", 32))["items"] == []                        # ochiq — joriy, hisobotda emas
    lst = await _p(cli, "list", 32)
    assert [x["done"] for x in lst["tests"] if x["id"] == tid] == [False]
    await TO.close_now(cli.bot, 34, tid)
    rep = await _p(cli, "rep", 32)
    assert [x["id"] for x in rep["items"]] == [tid] and rep["items"][0]["total"] == 2 and rep["items"][0]["mode"] == "online"
    assert (await _p(cli, "list", 32))["tests"][0]["done"] is True
    one = await _p(cli, "repone", 32, tid=tid)
    assert one["ok"] and len(one["rows"]) == 2
    assert (await _p(cli, "rep", 32, mode="qogoz"))["items"] == []
    x = await _p(cli, "repx", 32)
    assert x["ok"] and x["n"] == 1 and any(tg == 32 and w == "doc" for tg, w in cli.bot.sent)


async def test_paper_card_and_question_stats(cli):
    """Oflayn test: o'quvchining har savoldagi javobi (to'g'ri/xato) va savollar tahlili."""
    r = await _p(cli, "request", 34, gid=cli.gid, topic="Kasrlar", n=10)
    tid = r["tid"]
    assert (await _p(cli, "upload", 32, tid=tid, text=build()))["ok"]
    assert (await _p(cli, "approve", 34, tid=tid))["ok"]
    p1, p2 = (await _p(cli, "papers", 34, tid=tid))["items"]
    async with cli.sess() as s:
        key = (await s.get(TestPaper, p1["pid"])).key
    wrong = ("A" if key[0] != "A" else "B") + key[1:]                   # 1-savol xato, qolgani to'g'ri
    assert (await _p(cli, "ans", 34, pid=p1["pid"], text=wrong))["ok"]
    async with cli.sess() as s:
        key2 = (await s.get(TestPaper, p2["pid"])).key
    assert (await _p(cli, "ans", 34, pid=p2["pid"], text=key2))["ok"]
    c = await _p(cli, "pcard", 34, pid=p1["pid"])
    n = len(key)
    assert c["ok"] and c["entered"] and c["n"] == n and c["correct"] == n - 1 and c["wrong"] == 1 and c["blank"] == 0
    assert c["pct"] == float(round(100 * (n - 1) / n, 1))
    states = [x["state"] for x in c["items"]]
    assert states[0] == "wrong" and set(states[1:]) == {"ok"} and len(c["items"]) == n
    first = c["items"][0]
    assert first["mine"] == wrong[0] and first["key"] == key[0] and first["q"] and first["key_text"] and first["mine_text"]
    assert first["mine_text"] != first["key_text"] and "[[" not in first["q"]
    assert sum(x["n"] for x in c["topics"]) == n
    assert not (await _p(cli, "pcard", 35, pid=p1["pid"]))["ok"]          # boshqa ustoz ko'ra olmaydi
    assert (await _p(cli, "pcard", 32, pid=p2["pid"]))["ok"]              # rahbar ko'ra oladi
    q = await _p(cli, "qstat", 34, tid=tid)
    assert q["ok"] and q["students"] == 2
    assert sum(x["n"] for x in q["items"]) == 2 * n                       # har ikki o'quvchining hamma javobi hisobda
    hardest = q["items"][0]
    assert hardest["pct"] == 0.0 and hardest["ok"] == 0 and hardest["top_wrong"] and hardest["top_wrong_n"] == 1
    assert [x["pct"] for x in q["items"]] == sorted(x["pct"] for x in q["items"])      # qiyinidan boshlab
    assert q["avg"] == float(round(100 * (2 * n - 1) / (2 * n), 1))
    assert not (await _p(cli, "qstat", 35, tid=tid))["ok"]
    await _p(cli, "absent", 34, pid=p2["pid"])
    ab = await _p(cli, "pcard", 34, pid=p2["pid"])
    assert ab["ok"] and ab["absent"] and not ab["entered"]


async def test_cancel_approved_exam(cli):
    """Xato ketgan (tasdiqlangan, chop etilgan) nazoratni bekor qilish: varaqlar o'chadi, nazorat qaytadan test so'rashga ochiladi."""
    async with cli.sess() as s:
        ex = Exam(group_id=cli.gid, date=date(2026, 12, 3), week=date(2026, 11, 30), status="reja")
        s.add(ex); await s.commit(); eid = ex.id
    tid = (await _p(cli, "request", 34, gid=cli.gid, eid=eid, topic="Kasrlar", n=10))["tid"]
    assert (await _p(cli, "upload", 32, tid=tid, text=build()))["ok"]
    assert (await _p(cli, "approve", 34, tid=tid))["ok"]
    t = (await _p(cli, "list", 34))["tests"][0]
    assert t["can_drop"] and not t["can_cancel"]
    assert not (await _p(cli, "list", 35))["tests"]
    assert not (await _p(cli, "cancel", 35, tid=tid))["ok"]                             # begona o'qituvchi
    pp = (await _p(cli, "papers", 34, tid=tid))["items"]
    async with cli.sess() as s:
        key = (await s.get(TestPaper, pp[0]["pid"])).key
    assert (await _p(cli, "ans", 34, pid=pp[0]["pid"], text=key))["ok"]
    cli.bot.sent.clear()
    assert (await _p(cli, "cancel", 34, tid=tid))["ok"]
    async with cli.sess() as s:
        t = await s.get(Test, tid)
        ex = await s.get(Exam, eid)
        assert t.status == "bekor" and t.exam_id is None and t.meta["cancelled"]["papers"] == 2
        assert ex.status == "reja" and ex.test_id is None
        assert not (await s.execute(select(TestPaper).where(TestPaper.test_id == tid))).first()
    assert any(c == 32 and "bekor qilindi" in (x or "") for c, x in cli.bot.sent)        # rahbar xabardor
    assert not (await _p(cli, "cancel", 34, tid=tid))["ok"]                              # ikkinchi marta yo'q
    assert (await _p(cli, "ans", 34, pid=pp[1]["pid"], text=key)).get("ok") is not True  # varaq endi yo'q
    # o'sha nazoratga qaytadan test so'rash mumkin
    assert (await _p(cli, "request", 34, gid=cli.gid, eid=eid, topic="Oddiy kasrlar", n=10))["ok"]


async def test_cannot_cancel_finished_exam(cli):
    async with cli.sess() as s:
        ex = Exam(group_id=cli.gid, date=date(2026, 12, 3), week=date(2026, 11, 30), status="reja")
        s.add(ex); await s.commit(); eid = ex.id
    tid = (await _p(cli, "request", 34, gid=cli.gid, eid=eid, topic="Kasrlar", n=10))["tid"]
    assert (await _p(cli, "upload", 32, tid=tid, text=build()))["ok"]
    assert (await _p(cli, "approve", 34, tid=tid))["ok"]
    async with cli.sess() as s:
        (await s.get(Exam, eid)).status = "otdi"; await s.commit()
    assert not (await _p(cli, "list", 34))["tests"][0]["can_drop"]
    r = await _p(cli, "cancel", 32, tid=tid)
    assert not r["ok"] and "e'lon" in r["error"]
