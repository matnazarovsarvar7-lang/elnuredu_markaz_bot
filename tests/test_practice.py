"""Kabinet 3-bosqich: mashq arxivi (haqiqiy sharoit / o'rganish rejimi)."""
from datetime import timedelta

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import online_api as API
from app.bot import online as O
from app.db.models import Base, Moc, MocSeat, Setting
from app.logic import moc as M
from app.logic import practice as PR
from tests.test_goal import _cfg, _init

SPEC = M.PRESETS["ms"][1]
SP = M.parse_spec(SPEC)
KEY = "".join("A" if k == "t" else "-" for k, _ in SP.bubbles())          # barcha test javoblari A


def _ans(right: int, wrong: int = 0) -> str:
    out, r, w = [], right, wrong
    for k, _ in SP.bubbles():
        if k != "t":
            out.append("-")
        elif r > 0:
            out.append("A"); r -= 1
        elif w > 0:
            out.append("B"); w -= 1
        else:
            out.append("-")
    return "".join(out)


# ---------------- sof hisob-kitoblar ----------------
def test_clean_keeps_only_test_letters():
    a = PR.clean(SP, "a" * 50)
    assert len(a) == SP.n_questions and a[:35] == "A" * 35 and set(a[35:]) == {"-"}
    assert PR.clean(SP, "Z" + "A" * 5)[0] == "-"


def test_score_counts_only_test_questions():
    r = PR.score(SP, KEY, _ans(20, 5))
    assert (r["ok"], r["n"], r["pct"]) == (20, 35, 57)
    assert sum(1 for x in r["items"] if x["st"] == "bad") == 5
    assert sum(1 for x in r["items"] if x["st"] == "blank") == 10


def test_virtual_place_and_min_crowd():
    assert PR.virtual_place(10, [5, 6]) is None
    assert PR.virtual_place(10, [12, 10, 3]) == {"place": 2, "of": 4}


def test_difficulty():
    assert PR.difficulty(None) == 2 and PR.difficulty(70) == 1 and PR.difficulty(45) == 2 and PR.difficulty(20) == 3


def test_token_is_per_user_and_exam():
    t = PR.token(1, 2)
    assert PR.token_ok(1, 2, t) and not PR.token_ok(1, 3, t) and not PR.token_ok(2, 2, t) and not PR.token_ok(1, 2, "")


# ---------------- API ----------------
@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    now = O.now()
    bk = {"A": {"pages": 3, "file_id": "f"}}
    res = {"total": 47.8, "level": "C"}
    async with sess() as s:
        free = Moc(kind="moc", title="Online MOC №3", spec=SPEC, date=(now - timedelta(days=7)).date(), status="yakun",
                   meta=_cfg(now - timedelta(days=7, hours=3)), keys={"A": KEY}, booklets=bk, price=0)
        paid = Moc(kind="moc", title="Pullik MOC", spec=SPEC, date=(now - timedelta(days=9)).date(), status="yakun",
                   meta=_cfg(now - timedelta(days=9, hours=3)), keys={"A": KEY}, booklets=bk, price=50000)
        nokey = Moc(kind="moc", title="Kalitsiz", spec=SPEC, date=(now - timedelta(days=11)).date(), status="yakun",
                    meta=_cfg(now - timedelta(days=11, hours=3)), keys={}, booklets=bk, price=0)
        open_ = Moc(kind="moc", title="Hali bo'lmagan", spec=SPEC, date=(now + timedelta(days=2)).date(), status="tayyor",
                    meta=_cfg(now + timedelta(days=2, hours=2)), keys={"A": KEY}, booklets=bk, price=0)
        s.add_all([free, paid, nokey, open_])
        await s.flush()
        s.add_all([MocSeat(moc_id=free.id, name="Madina", tg_id=501, code="a", token="t", result=res, answers=_ans(20, 5)),
                   MocSeat(moc_id=nokey.id, name="Madina", tg_id=501, code="b", token="t", result=res),
                   MocSeat(moc_id=open_.id, name="Madina", tg_id=501, code="c", token="t")])
        for i, ok in enumerate([30, 10, 5]):                            # boshqa qatnashchilar
            s.add(MocSeat(moc_id=free.id, name=f"X{i}", tg_id=600 + i, code=f"x{i}", token="t", result=res, answers=_ans(ok)))
        await s.commit()
        ids = {"free": free.id, "paid": paid.id, "nokey": nokey.id, "open": open_.id}
    app = web.Application()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess, c.ids = sess, ids
        yield c
    await eng.dispose()


async def _p(c, path, uid=501, **kw):
    r = await c.post(path, json={"init": _init(uid), **kw})
    return r.status, await r.json()


async def test_arxiv_lists_only_eligible(cli):
    st, d = await _p(cli, "/o/api/arxiv")
    assert st == 200 and [x["m"] for x in d["items"]] == [cli.ids["free"]]       # pullik, kalitsiz, tugamagan chiqmaydi
    x = d["items"][0]
    assert x["n_test"] == 35 and x["crowd"] == 4 and x["place_ok"] and x["real"] is None
    assert x["mine"]["level"] == "C" and 1 <= x["diff"] <= 3


async def test_arxiv_closed_to_outsiders(cli):
    st, d = await _p(cli, "/o/api/arxiv", uid=999)
    assert st == 403 and not d["ok"]
    r = await cli.post("/o/api/arxiv", json={"init": "hash=0&auth_date=1"})
    assert r.status == 403


async def test_paid_exam_closed_without_own_seat(cli):
    st, _ = await _p(cli, "/o/api/prac/start", m=cli.ids["paid"], mode="learn")
    assert st == 404
    st, _ = await _p(cli, "/o/api/prac/start", m=cli.ids["open"], mode="learn")   # hali yakunlanmagan
    assert st == 404
    st, _ = await _p(cli, "/o/api/prac/start", m=cli.ids["free"], mode="zzz")
    assert st == 400


async def test_start_never_leaks_key(cli):
    st, d = await _p(cli, "/o/api/prac/start", m=cli.ids["free"], mode="learn")
    assert st == 200 and d["n"] == 45 and d["answers"] == "-" * 45 and d["remain"] is None
    assert "key" not in d and "keys" not in d and len(d["sections"]) >= 1
    st, d = await _p(cli, "/o/api/prac/start", m=cli.ids["free"], mode="real")
    assert d["remain"] > 0 and "key" not in d and "res" not in d


async def test_learn_check_locks_answer_and_returns_only_that_key(cli):
    m = cli.ids["free"]
    await _p(cli, "/o/api/prac/start", m=m, mode="learn")
    st, d = await _p(cli, "/o/api/prac/check", m=m, q=1, v="b")
    assert d == {"ok": True, "a": "B", "key": "A", "right": False}
    st, d = await _p(cli, "/o/api/prac/check", m=m, q=1, v="A")                   # qulflangan: o'zgarmaydi
    assert d["a"] == "B" and not d["right"]
    st, d = await _p(cli, "/o/api/prac/check", m=m, q=2, v="A")
    assert d["right"] is True
    st, _ = await _p(cli, "/o/api/prac/check", m=m, q=40, v="A")                  # yozma savol
    assert st == 400
    st, _ = await _p(cli, "/o/api/prac/check", m=m, q=3, v="Q")
    assert st == 400
    st, d = await _p(cli, "/o/api/prac/start", m=m, mode="learn")                 # qayta ochilganda javoblar saqlanadi
    assert d["answers"][:2] == "BA"


async def test_check_requires_started_learn(cli):
    st, _ = await _p(cli, "/o/api/prac/check", m=cli.ids["free"], q=1, v="A")
    assert st == 409


async def test_real_save_submit_result_and_one_attempt(cli):
    m = cli.ids["free"]
    await _p(cli, "/o/api/prac/start", m=m, mode="real")
    st, d = await _p(cli, "/o/api/prac/save", m=m, mode="real", a=_ans(15, 5), f=[3, 3, 99, 4])
    assert st == 200 and not d["done"]
    st, d = await _p(cli, "/o/api/prac/start", m=m, mode="real")                  # davom: javoblar va belgilar tiklanadi
    assert d["answers"] == _ans(15, 5) and d["flags"] == [3, 4]
    st, d = await _p(cli, "/o/api/prac/submit", m=m, mode="real")
    r = d["result"]
    assert (r["ok"], r["n"]) == (15, 35) and r["place"] == {"place": 2, "of": 4}   # o'z rasmiy o'rni hisobga olinmaydi: 30 > 15 > 10, 5
    assert len(r["items"]) == 35 and r["items"][0]["k"] == "A"                    # kalit endi ochiladi
    st, d = await _p(cli, "/o/api/prac/start", m=m, mode="real")                  # ikkinchi urinish yo'q
    assert d["done"] and d["result"]["ok"] == 15
    st, d = await _p(cli, "/o/api/prac/save", m=m, mode="real", a=_ans(35))
    assert d["done"]
    st, d = await _p(cli, "/o/api/prac/start", m=m, mode="real")
    assert d["result"]["ok"] == 15


async def test_real_time_over_autofinishes(cli):
    m = cli.ids["free"]
    await _p(cli, "/o/api/prac/start", m=m, mode="real")
    async with cli.sess() as s:
        row = await s.get(Setting, PR.state_key(501, m))
        v = dict(row.value)
        v["real"] = {**v["real"], "a": _ans(7), "started": (O.now() - timedelta(minutes=400)).isoformat()}
        row.value = v
        await s.commit()
    st, d = await _p(cli, "/o/api/prac/save", m=m, mode="real", a=_ans(35))       # kech kelgan javob qabul qilinmaydi
    assert d["done"]
    st, d = await _p(cli, "/o/api/prac/start", m=m, mode="real")
    assert d["done"] and d["result"]["ok"] == 7


async def test_learn_reset_allowed_real_not(cli):
    m = cli.ids["free"]
    await _p(cli, "/o/api/prac/start", m=m, mode="learn")
    await _p(cli, "/o/api/prac/check", m=m, q=1, v="A")
    await _p(cli, "/o/api/prac/submit", m=m, mode="learn")
    await _p(cli, "/o/api/prac/start", m=m, mode="real")
    await _p(cli, "/o/api/prac/submit", m=m, mode="real")
    await _p(cli, "/o/api/prac/reset", m=m)
    st, d = await _p(cli, "/o/api/prac/start", m=m, mode="learn")
    assert not d.get("done") and d["answers"] == "-" * 45
    st, d = await _p(cli, "/o/api/prac/start", m=m, mode="real")
    assert d["done"]


async def test_practice_does_not_touch_official_result(cli):
    m = cli.ids["free"]
    await _p(cli, "/o/api/prac/start", m=m, mode="real")
    await _p(cli, "/o/api/prac/submit", m=m, mode="real", a=_ans(35))
    async with cli.sess() as s:
        z = (await s.execute(__import__("sqlalchemy").select(MocSeat).where(MocSeat.moc_id == m, MocSeat.tg_id == 501))).scalars().one()
        assert z.result == {"total": 47.8, "level": "C"} and z.answers == _ans(20, 5)


async def test_other_users_state_is_separate(cli):
    m = cli.ids["free"]
    await _p(cli, "/o/api/prac/start", m=m, mode="learn")
    await _p(cli, "/o/api/prac/check", m=m, q=1, v="A")
    st, d = await _p(cli, "/o/api/prac/start", uid=600, m=m, mode="learn")
    assert st == 200 and d["answers"] == "-" * 45


async def test_page_token_checks(cli):
    m = cli.ids["free"]
    r = await cli.get(f"/o/api/ppage?m={m}&u=501&t=bad&p=1")
    assert r.status == 403
    r = await cli.get(f"/o/api/ppage?m={m}&u=501&t={PR.token(501, m)}&p=99")
    assert r.status == 404
    r = await cli.get(f"/o/api/ppage?m={cli.ids['paid']}&u=501&t={PR.token(501, cli.ids['paid'])}&p=1")
    assert r.status == 403
    r = await cli.get(f"/o/api/psol?m={m}&u=501&t={PR.token(501, m)}&p=1")        # yechim yuklanmagan
    assert r.status == 404
