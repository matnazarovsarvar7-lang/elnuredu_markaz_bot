"""Rahbar hisoboti: faqat rahbar, davrlar, jami raqamlar."""
from datetime import date, datetime, time

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import family_api as F
from app import online_api as API
from app.db.models import Attendance, Base, Enrollment, Group, Lesson, Staff, Student
from app.report_api import bounds
from tests.test_goal import _init


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    monkeypatch.setattr(F, "_today", lambda: date(2026, 12, 1))
    async with sess() as s:
        s.add_all([Staff(full_name="Rahbar", tg_id=42, roles="rahbar", current_role="rahbar", phone="+998900000042"),
                   Staff(full_name="Admin", tg_id=41, roles="admin", current_role="admin", phone="+998900000041")])
        g = Group(name="9-sinf", days="har", start_time=time(16, 0))
        a, b = Student(full_name="Ali"), Student(full_name="Bobur")
        s.add_all([g, a, b]); await s.flush()
        ea = Enrollment(student_id=a.id, group_id=g.id, join_date=date(2026, 12, 1), registered_at=date(2026, 12, 1))
        eb = Enrollment(student_id=b.id, group_id=g.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1))
        l = Lesson(group_id=g.id, date=date(2026, 12, 1), confirmed_at=datetime(2026, 12, 1, 16, 5))
        s.add_all([ea, eb, l]); await s.flush()
        s.add_all([Attendance(lesson_id=l.id, enrollment_id=ea.id, mark="k"),
                   Attendance(lesson_id=l.id, enrollment_id=eb.id, mark="y")])
        await s.commit()
    app = web.Application()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        yield c
    await eng.dispose()


async def _p(cli, tg, **kw):
    return await (await cli.post("/o/api/boss/report", json={"init": _init(tg), **kw})).json()


def test_bounds():
    t = date(2026, 12, 1)
    assert bounds("bugun", t) == (t, t)
    assert bounds("hafta", t) == (date(2026, 11, 25), t)
    assert bounds("oy", t) == (date(2026, 12, 1), t)
    assert bounds("otgan", t) == (date(2026, 11, 1), date(2026, 11, 30))


async def test_only_boss_and_numbers(cli):
    assert not (await _p(cli, 41))["ok"] and not (await _p(cli, 999))["ok"]
    assert not (await _p(cli, 42, p="yil"))["ok"]
    r = await _p(cli, 42, p="bugun")
    assert r["ok"] and r["att"] == {"pct": 50, "marks": 2, "absent": 1}
    assert r["lessons"] == {"held": 1, "cancelled": 0} and r["new"] == 1
    assert r["money"]["tushum"] == 0
    r2 = await _p(cli, 42, p="otgan")
    assert r2["att"]["pct"] is None and r2["new"] == 1


async def test_org_view(cli):
    r = await (await cli.post("/o/api/boss/org", json={"init": _init(41)})).json()
    assert not r["ok"]
    r = await (await cli.post("/o/api/boss/org", json={"init": _init(42)})).json()
    assert r["ok"] and {x["name"] for x in r["staff"]} == {"Rahbar", "Admin"}
    g = r["groups"][0]
    assert g["name"] == "9-sinf" and g["n"] == 2
    assert "+998" not in str(r) and "oklad" not in str(r)
