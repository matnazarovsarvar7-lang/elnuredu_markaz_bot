"""Kabinet 5-bosqich: attestatsiya yo'li, yashirinlik."""
from datetime import timedelta

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import online_api as API
from app.bot import online as O
from app.db.models import Base, Moc, MocSeat
from app.logic import goal as G
from app.logic import moc as M
from app.logic import attest as A
from tests.test_goal import _cfg, _init
from tests.test_practice import KEY, _ans

SPEC = A.SPEC.format(title="Attestatsiya")


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    now = O.now()
    sp = M.parse_spec(SPEC)
    key = "".join("A" if k == "t" else "-" for k, _ in sp.bubbles())
    res = {"total": 62.0, "total_max": 80, "level": "", "rank": 1,
           "sections": [{"name": "Mutaxassislik fani", "raw": 50, "raw_max": 70}]}
    async with sess() as s:
        at = Moc(kind="moc", title="Attestatsiya tayyorlov", spec=SPEC, date=(now - timedelta(days=3)).date(),
                 status="yakun", meta={**_cfg(now - timedelta(days=3, hours=3)), "attest": True}, keys={"A": key},
                 booklets={"A": {"pages": 2, "file_id": "f"}}, price=0)
        s.add(at)
        await s.flush()
        s.add_all([MocSeat(moc_id=at.id, name="Ustoz", tg_id=701, code="a", token="t", result=res,
                           answers="A" * 45, online={"toifa": "birinchi"}),
                   MocSeat(moc_id=at.id, name="Boshqa", tg_id=702, code="b", token="t", result={**res, "total": 70, "rank": 2})])
        await s.commit()
        cli_ids = {"at": at.id, "z": (await s.get(MocSeat, 1)).id}
    app = web.Application()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess, c.ids = sess, cli_ids
        yield c
    await eng.dispose()


async def _p(c, path, uid=701, **kw):
    r = await c.post(path, json={"init": _init(uid), **kw})
    return r.status, await r.json()


def test_clean_goal_kind():
    assert G.clean_goal({"exam": "attest", "level": "birinchi", "kind": "tashqari"}, ["Matematika"], True)["kind"] == "tashqari"
    assert G.clean_goal({"exam": "attest", "level": "birinchi", "kind": "zzz"}, ["Matematika"], True)["kind"] == "majburiy"


async def test_registration_category_is_offered(cli):
    _, d = await _p(cli, "/o/api/home")
    assert d["meta"]["my_cat"] == "birinchi" and "tashqari" in d["meta"]["kinds"]


async def test_stage_plan_after_goal(cli):
    st, d = await _p(cli, "/o/api/goal", goal={"exam": "attest", "level": "birinchi", "kind": "tashqari"})
    assert st == 200 and d["goal"]["kind"] == "tashqari"
    _, d = await _p(cli, "/o/api/home")
    s = d["stage"]
    assert s["t80"] == 62.0 and s["fall"] == A.KEEP_OUT and s["kind"] == "tashqari"
    assert [(o["need"], o["ask"]) for o in s["opts"]] == [(80, 18), (70, 8)]
    assert d["last"]["rank"] is None and d["last"]["n"] == 0 and d["last"]["private"]


async def test_stage_without_result_shows_plan(cli):
    async with cli.sess() as s:
        z = await s.get(MocSeat, 1)
        z.result = None
        await s.commit()
    await _p(cli, "/o/api/goal", goal={"exam": "attest", "level": "ikkinchi"})
    _, d = await _p(cli, "/o/api/home")
    assert d["stage"]["t80"] is None and d["stage"]["opts"][0]["state"] == "plan" and d["stage"]["kind"] == "majburiy"


async def test_result_page_hides_rating(cli):
    st, d = await _p(cli, "/o/api/result", z=cli.ids["z"])
    assert st == 200
    r = d.get("result") or d
    assert r["private"] and r["rank"] is None and r["n"] == 0 and not r["hist"]["bars"]


async def test_practice_archive_hides_crowd(cli):
    st, d = await _p(cli, "/o/api/arxiv")
    x = d["items"][0]
    assert x["private"] and x["crowd"] == 0 and x["avg"] is None and not x["place_ok"]
    m = cli.ids["at"]
    await _p(cli, "/o/api/prac/start", m=m, mode="real")
    st, d = await _p(cli, "/o/api/prac/submit", m=m, mode="real", a=_ans(0))
    assert d["result"]["place"] is None


async def test_goal_kind_reaches_bot_message(cli):
    await _p(cli, "/o/api/goal", goal={"exam": "attest", "level": "birinchi", "kind": "tashqari"})
    async with cli.sess() as s:
        z = await s.get(MocSeat, cli.ids["z"])
        assert z.online["kind"] == "tashqari" and z.online["toifa"] == "birinchi"      # ro'yxatdagi toifa o'chib ketmaydi


async def test_att_section_without_goal(cli):
    """Maqsad tanlanmagan bo'lsa ham attestatsiya bo'limi ro'yxatdan o'tishdagi toifa bilan ishlaydi."""
    _, d = await _p(cli, "/o/api/home")
    a = d["att"]
    assert a["cat"] == "birinchi" and a["kind"] == "majburiy" and a["max"] == 80
    assert a["t80"] == round(62.0 / 80 * 80, 1)
    assert a["last"]["z"] == cli.ids["z"] and a["last"]["sections"][0]["pct"] == 71
    assert [o["need"] for o in a["opts"]] == [80, 70]
    assert a["guide"]["s1"] == 80 and a["guide"]["struct"][0]["n"] == 35 and len(a["guide"]["cats"]) == 4
    assert any(e["att"] and e["t80"] == a["t80"] for e in d["exams"])


async def test_att_section_is_private_and_uses_goal(cli):
    await _p(cli, "/o/api/goal", goal={"exam": "attest", "level": "ikkinchi", "kind": "tashqari"})
    _, d = await _p(cli, "/o/api/home")
    assert d["att"]["cat"] == "ikkinchi" and d["att"]["kind"] == "tashqari" and "fall" in d["att"]
    # boshqa qatnashchining natijasi (702) bu odamning ma'lumotida yo'q
    assert all(e["z"] != 2 for e in d["exams"]) and d["att"]["last"]["z"] == cli.ids["z"]
    assert "rank" not in d["att"]["last"] and "n" not in d["att"]["last"]


async def test_att_absent_for_non_teacher(cli):
    from tests.test_goal import _init
    r = await cli.post("/o/api/home", json={"init": _init(999)})
    d = await r.json()
    assert d.get("ok") is False or d.get("att") is None


async def test_staff_teacher_sees_att_section_without_seat(cli, monkeypatch):
    from app.logic import onboard as OB
    async def _has(s, tg): return True
    monkeypatch.setattr(OB, "has", _has)
    from app.db.models import Staff
    async with cli.sess() as s:
        s.add(Staff(full_name="Ustoz Test", tg_id=950, roles="oqituvchi", active=True))
        s.add(Staff(full_name="Kassir Test", tg_id=951, roles="moliya", active=True))
        await s.commit()
    _, d = await _p(cli, "/o/api/home", uid=950)
    assert d["ok"] and d["att"] and d["att"]["cat"] == "" and d["att"]["last"] is None and d["meta"]["can_attest"]
    _, d2 = await _p(cli, "/o/api/home", uid=951)
    assert d2["ok"] and d2["att"] is None
