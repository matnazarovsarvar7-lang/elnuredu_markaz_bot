"""Qatnashchi kabineti, 2-bosqich: maqsad, Maqsad yo'li, bosh sahifa API."""
import hashlib
import hmac
import json
import time
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import online_api as API
from app.bot import online as O
from app.config import settings
from app.db.models import Base, Moc, MocSeat, Setting
from app.logic import goal as G
from app.logic import moc as M


# ---------------- sof hisob-kitoblar ----------------
def test_levels_come_from_moc_table():
    assert G.levels() == [(46, "C"), (50, "C+"), (55, "B"), (60, "B+"), (65, "A"), (70, "A+")]
    assert G.need_for("A") == 65 and G.need_for("Z") is None


def test_path_matches_design_example():
    p = G.path(47.8, "A")
    assert p["current"] == "C" and p["left"] == 17.2 and not p["reached"]
    assert p["fill"][0] == 1.0 and p["fill"][1] == 0.45 and p["fill"][2:] == [0.0] * 4


def test_path_without_result_and_reached():
    p = G.path(None, "B")
    assert p["total"] is None and p["current"] is None and p["fill"] == [0.0] * 6 and not p["reached"]
    r = G.path(66, "A")
    assert r["reached"] and r["left"] == 0 and r["current"] == "A" and r["fill"][4] == 1.0


def test_month_delta():
    d = date(2026, 11, 29)
    assert G.month_delta([(d, 50.0)]) is None
    assert G.month_delta([(d - timedelta(days=60), 40.0), (d, 50.0)]) is None       # 30 kundan oldingisi hisobga olinmaydi
    assert G.month_delta([(d - timedelta(days=7), 41.7), (d, 47.8)]) == 6.1


def test_countdown():
    n = datetime(2026, 11, 28, 11, 0)
    c = G.countdown(datetime(2026, 11, 30, 9, 41), n)
    assert (c["days"], c["hours"], c["minutes"], c["started"]) == (1, 22, 41, False)
    assert G.countdown(n, n)["started"] is True


def test_subject_detection():
    assert G.subject_of("Online MOC №4 Matematika", {}) == "Matematika"
    assert G.subject_of("IELTS mock", {}) == "Ingliz tili"
    assert G.subject_of("Imtihon", {"fan": "Fizika"}) == "Fizika"
    assert G.subject_of("Umumiy sinov", {}) is None


def test_active_subjects_default_and_filter():
    assert G.active_subjects(None) == ["Matematika"]
    assert G.active_subjects({"list": ["Fizika", "Yo'q fan", "Matematika"]}) == ["Matematika", "Fizika"]
    assert G.active_subjects({"list": []}) == []


def test_clean_goal_rules():
    act = ["Matematika"]
    assert G.clean_goal({"exam": "milliy", "fan": "Matematika", "level": "A"}, act, False) == {
        "exam": "milliy", "fan": "Matematika", "level": "A", "margin_declined": False}
    assert G.clean_goal({"exam": "milliy", "fan": "Fizika", "level": "A"}, act, False) is None     # faol emas
    assert G.clean_goal({"exam": "milliy", "fan": "Matematika", "level": "Z"}, act, False) is None
    assert G.clean_goal({"exam": "attest", "level": "oliy"}, act, False) is None                  # attestatsiya o'rni yo'q
    assert G.clean_goal({"exam": "attest", "level": "oliy"}, act, True)["level"] == "oliy"
    assert G.clean_goal("x", act, True) is None


def test_margin_tip_only_for_low_levels():
    assert G.margin_tip("C") == "C+" and G.margin_tip("C+") == "B"
    assert G.margin_tip("B") is None and G.margin_tip("A+") is None


# ---------------- API ----------------
def _init(uid: int, age: int = 0) -> str:
    d = {"auth_date": str(int(time.time()) - age), "user": json.dumps({"id": uid})}
    chk = "\n".join(f"{k}={v}" for k, v in sorted(d.items()))
    sec = hmac.new(b"WebAppData", settings.bot_token.encode(), hashlib.sha256).digest()
    d["hash"] = hmac.new(sec, chk.encode(), hashlib.sha256).hexdigest()
    return urlencode(d)


def _cfg(start: datetime, hours: int = 3) -> dict:
    return {"online": {"start": start.isoformat(), "end": (start + timedelta(hours=hours)).isoformat(),
                       "minutes": 150, "mode": "fix"}}


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    spec = M.PRESETS["ms"][1]
    now = O.now()
    res = {"total": 47.8, "total_max": 75, "level": "C", "rank": 5,
           "sections": [{"name": "Yopiq savollar", "raw": 20, "raw_max": 35}],
           "topics": {"Algebra": [3, 5], "Geometriya": [1, 5]}}
    async with sess() as s:
        old = Moc(kind="moc", title="Online MOC №3 Matematika", spec=spec, date=(now - timedelta(days=7)).date(),
                  status="yakun", meta=_cfg(now - timedelta(days=7, hours=3)), keys={}, price=0)
        new = Moc(kind="moc", title="Online MOC №4 Matematika", spec=spec, date=(now + timedelta(days=2)).date(),
                  status="tayyor", meta=_cfg(now + timedelta(days=2, hours=2)), keys={}, price=0)
        s.add_all([old, new])
        await s.flush()
        s.add_all([
            MocSeat(moc_id=old.id, name="Madina Yusupova", tg_id=501, code="a", token="t", result=res),
            MocSeat(moc_id=new.id, name="Madina Yusupova", tg_id=501, code="b", token="t"),
            MocSeat(moc_id=old.id, name="Boshqa Odam", tg_id=502, code="c", token="t", result={**res, "total": 60}),
            MocSeat(moc_id=old.id, name="Seat Yoq", tg_id=None, code="d", token="t", result=res)])
        await s.commit()
    app = web.Application()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess = sess
        yield c
    await eng.dispose()


async def _post(c, path, uid=501, **kw):
    r = await c.post(path, json={"init": _init(uid), **kw})
    return r.status, await r.json()


async def test_forged_or_missing_init_rejected(cli):
    r = await cli.post("/o/api/home", json={"init": "hash=0&auth_date=1"})
    assert r.status == 403
    r = await cli.post("/o/api/goal", json={})
    assert r.status == 403


async def test_user_without_seat_rejected(cli):
    st, d = await _post(cli, "/o/api/home", uid=999)
    assert st == 403 and not d["ok"]
    st, _ = await _post(cli, "/o/api/goal", uid=999, goal={"exam": "milliy", "fan": "Matematika", "level": "A"})
    assert st == 403


async def test_home_before_goal_has_no_path(cli):
    st, d = await _post(cli, "/o/api/home")
    assert st == 200 and d["goal"] is None and d["path"] is None
    assert d["name"] == "Madina Yusupova" and d["ini"] == "MY"
    assert d["meta"]["subjects"] == ["Matematika"] and not d["meta"]["can_attest"]
    assert [x["name"] for x in d["meta"]["levels"]] == ["C", "C+", "B", "B+", "A", "A+"]


async def test_goal_save_then_home_path(cli):
    st, d = await _post(cli, "/o/api/goal", goal={"exam": "milliy", "fan": "Matematika", "level": "A"})
    assert st == 200 and d["goal"]["level"] == "A"
    st, d = await _post(cli, "/o/api/home")
    assert d["goal"]["level"] == "A" and d["goal"]["tip"] is None             # A uchun marja tavsiyasi yo'q
    assert d["path"]["total"] == 47.8 and d["path"]["left"] == 17.2 and d["path"]["current"] == "C"
    assert d["last"]["rank"] == 5 and d["last"]["n"] == 3 and d["last"]["weak"]["name"] == "Geometriya"
    assert d["next"]["title"].endswith("№4 Matematika") and d["next"]["cd"]["days"] >= 1 and not d["next"]["pay"]
    assert len(d["exams"]) == 2 and {e["state"] for e in d["exams"]} == {"done", "soon"}
    assert len(d["history"]) == 1


async def test_margin_tip_then_declined(cli):
    await _post(cli, "/o/api/goal", goal={"exam": "milliy", "fan": "Matematika", "level": "C+"})
    _, d = await _post(cli, "/o/api/home")
    assert d["goal"]["tip"] == "B"
    await _post(cli, "/o/api/goal", goal={"exam": "milliy", "fan": "Matematika", "level": "C+", "margin_declined": True})
    _, d = await _post(cli, "/o/api/home")
    assert d["goal"]["tip"] is None


async def test_invalid_goals_rejected(cli):
    for g in ({"exam": "milliy", "fan": "Fizika", "level": "A"},            # fan faol emas
              {"exam": "milliy", "fan": "Matematika", "level": "Z"},
              {"exam": "attest", "level": "oliy"},                          # attestatsiya o'rni yo'q
              {}):
        st, d = await _post(cli, "/o/api/goal", goal=g)
        assert st == 400 and not d["ok"]
    async with cli.sess() as s:
        assert await s.get(Setting, "goal:501") is None


async def test_only_own_data_visible(cli):
    st, d = await _post(cli, "/o/api/home", uid=502)
    assert st == 200 and d["name"] == "Boshqa Odam"
    assert [h["total"] for h in d["history"]] == [60]
    assert len(d["exams"]) == 1 and d["next"] is None                     # boshqaning kelgusi imtihoni ko'rinmaydi


async def test_activating_subject_shows_it(cli):
    async with cli.sess() as s:
        s.add(Setting(key="subjects_active", value={"list": ["Matematika", "Fizika"]}))
        await s.commit()
    _, d = await _post(cli, "/o/api/home")
    assert d["meta"]["subjects"] == ["Matematika", "Fizika"]
    st, _ = await _post(cli, "/o/api/goal", goal={"exam": "milliy", "fan": "Fizika", "level": "B"})
    assert st == 200
