"""O'quvchi kartasi: admin/moliya/rahbar; pul ma'lumoti faqat ruxsat bilan; telefon chiqmaydi."""
from datetime import date, time

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import family_api as F
from app import online_api as API
from app.db.models import Base, Enrollment, Group, Setting, Staff, Student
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
        s.add_all([Staff(full_name="Admin", tg_id=41, roles="admin", current_role="admin", phone="+998900000041"),
                   Staff(full_name="Rahbar", tg_id=42, roles="rahbar", current_role="rahbar", phone="+998900000042"),
                   Staff(full_name="Moliya", tg_id=43, roles="moliya", current_role="moliya", phone="+998900000043"),
                   Staff(full_name="Ustoz", tg_id=44, roles="oqituvchi", current_role="oqituvchi", phone="+998900000044")])
        g = Group(name="9-sinf", days="har", start_time=time(16, 0))
        a = Student(full_name="Ali Valiyev", phone="+998901234567")
        s.add_all([g, a]); await s.flush()
        s.add(Enrollment(student_id=a.id, group_id=g.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1)))
        await s.commit()
        sid = a.id
    app = web.Application()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess, c.sid = sess, sid
        yield c
    await eng.dispose()


async def _p(cli, path, tg, **kw):
    return await (await cli.post(path, json={"init": _init(tg), **kw})).json()


async def test_roles_and_money(cli):
    for tg in (44, 999):
        assert not (await _p(cli, "/o/api/off/find", tg, q="Ali"))["ok"]
        assert not (await _p(cli, "/o/api/off/stu", tg, sid=cli.sid))["ok"]
    f = await _p(cli, "/o/api/off/find", 41, q="Ali")
    assert f["ok"] and f["items"][0]["name"] == "Ali Valiyev"
    a = await _p(cli, "/o/api/off/stu", 41, sid=cli.sid)                     # ruxsatsiz admin
    assert a["ok"] and a["money"] is False and "debt" not in a and "payable" not in a["groups"][0]
    for tg in (42, 43):
        r = await _p(cli, "/o/api/off/stu", tg, sid=cli.sid)
        assert r["money"] is True and "debt" in r and "payable" in r["groups"][0]
    async with cli.sess() as s:
        s.add(Setting(key="admin_sees_debts", value={"on": True})); await s.commit()
    assert (await _p(cli, "/o/api/off/stu", 41, sid=cli.sid))["money"] is False


async def test_no_phone_and_unknown(cli):
    r = await _p(cli, "/o/api/off/stu", 42, sid=cli.sid)
    assert "+998901234567" not in str(r) and "phone" not in r
    assert not (await _p(cli, "/o/api/off/stu", 42, sid=99999))["ok"]
    assert not (await _p(cli, "/o/api/off/stu", 42, sid="x"))["ok"]
