"""Ota-ona / o'quvchi Mini App: faqat o'z ma'lumoti, boshqa odamniki ko'rinmaydi."""
from datetime import date, time

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import family_api as F
from app import online_api as API
from app.db.models import Attendance, Base, Enrollment, Group, Lesson, Parent, Student, StudentParent
from tests.test_goal import _init
from tests.test_story import FakeBot


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    monkeypatch.setattr(F, "_today", lambda: date(2026, 12, 1))     # seshanba — dars kuni
    t = F._today()
    async with sess() as s:
        g = Group(name="9-sinf", days="har", start_time=time(16, 0), room="2")
        a = Student(full_name="Aliyev Vali", phone="+998900000001", tg_id=3001, coins=7)
        b = Student(full_name="Boshqa Bola", phone="+998900000002", coins=1)
        p = Parent(full_name="Ota Aliyev", phone="+998900000009", tg_id=2001)
        s.add_all([g, a, b, p]); await s.flush()
        s.add(StudentParent(student_id=a.id, parent_id=p.id))
        ea = Enrollment(student_id=a.id, group_id=g.id, join_date=date(t.year, t.month, 1), registered_at=date(t.year, t.month, 1))
        eb = Enrollment(student_id=b.id, group_id=g.id, join_date=date(t.year, t.month, 1), registered_at=date(t.year, t.month, 1))
        s.add_all([ea, eb]); await s.flush()
        les = Lesson(group_id=g.id, date=t); s.add(les); await s.flush()
        s.add_all([Attendance(lesson_id=les.id, enrollment_id=ea.id, mark="k", grade="alo"),
                   Attendance(lesson_id=les.id, enrollment_id=eb.id, mark="y")])
        await s.commit()
    app = web.Application()
    app["bot"] = FakeBot()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        yield c
    await eng.dispose()


async def test_parent_sees_only_own_child(cli):
    r = await (await cli.post("/o/api/fam/home", json={"init": _init(2001)})).json()
    assert r["ok"] and r["role"] == "parent" and [k["name"] for k in r["kids"]] == ["Aliyev Vali"]
    k = r["kids"][0]
    assert k["coins"] == 7 and k["att_pct"] == 100 and k["grades"][0]["g"] == "A'lo"
    assert k["today"] and k["today"][0]["mark"] == "k"
    blob = str(r)
    assert "Boshqa Bola" not in blob and "+99890" not in blob           # boshqa bola va telefonlar yo'q


async def test_student_sees_only_self_and_strangers_blocked(cli):
    r = await (await cli.post("/o/api/fam/home", json={"init": _init(3001)})).json()
    assert r["ok"] and r["role"] == "student" and len(r["kids"]) == 1 and r["kids"][0]["name"] == "Aliyev Vali"
    assert not (await (await cli.post("/o/api/fam/home", json={"init": _init(9999)})).json())["ok"]
    assert not (await (await cli.post("/o/api/fam/home", json={})).json())["ok"]
    assert (await cli.get("/o/f")).status == 200
