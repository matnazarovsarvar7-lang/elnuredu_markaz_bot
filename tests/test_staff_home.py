"""Xodim Mini App: o'qituvchi faqat o'z guruhlarini, admin sonlarni ko'radi; qarz soni ruxsatga bog'liq."""
from datetime import date, time

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import family_api as F
from app import online_api as API
from app.db.models import Base, Enrollment, Group, Lead, Setting, Staff, Student
from tests.test_goal import _init
from tests.test_story import FakeBot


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
    monkeypatch.setattr(F, "_today", lambda: date(2026, 12, 1))          # seshanba
    async with sess() as s:
        t1 = Staff(full_name="Ustoz Bir", tg_id=11, roles="oqituvchi", current_role="oqituvchi", phone="+998900000011")
        t2 = Staff(full_name="Ustoz Ikki", tg_id=12, roles="oqituvchi", current_role="oqituvchi", phone="+998900000012")
        ad = Staff(full_name="Admin Bir", tg_id=13, roles="admin", current_role="admin", phone="+998900000013")
        mo = Staff(full_name="Moliya Bir", tg_id=14, roles="moliya", current_role="moliya", phone="+998900000014")
        s.add_all([t1, t2, ad, mo]); await s.flush()
        g1 = Group(name="Mening guruhim", days="har", start_time=time(16, 0), teacher_id=t1.id)
        g2 = Group(name="Boshqaning guruhi", days="har", start_time=time(17, 0), teacher_id=t2.id)
        st = Student(full_name="Bola Bir"); s.add_all([g1, g2, st]); await s.flush()
        s.add(Enrollment(student_id=st.id, group_id=g1.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1)))
        s.add_all([Lead(child_name="A", status="yangi"), Lead(child_name="B", status="yangi"), Lead(child_name="C", status="oquvchi")])
        await s.commit()
    app = web.Application()
    app["bot"] = FakeBot()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess = sess
        yield c
    await eng.dispose()


async def _home(cli, tg):
    return await (await cli.post("/o/api/staff/home", json={"init": _init(tg)})).json()


async def test_teacher_sees_only_own_groups(cli):
    r = await _home(cli, 11)
    assert r["ok"] and r["role"] == "oqituvchi" and [x["name"] for x in r["lessons"]] == ["Mening guruhim"]
    assert r["lessons"][0]["n"] == 1 and "Boshqaning guruhi" not in str(r) and "+99890" not in str(r)
    r2 = await _home(cli, 12)
    assert [x["name"] for x in r2["lessons"]] == ["Boshqaning guruhi"] and r2["lessons"][0]["n"] == 0


async def test_admin_counts_and_debt_permission(cli):
    r = await _home(cli, 13)
    assert r["ok"] and r["role"] == "admin" and r["leads"] == 2 and r["pays"] == 0 and r["debts"] is None
    async with cli.sess() as s:
        s.add(Setting(key="admin_sees_debts", value={"on": True})); await s.commit()
    assert (await _home(cli, 13))["debts"] is None                       # eski sozlama ham admin'ga qarzni ochmaydi


async def test_finance_and_boss(cli):
    from app.db.models import Payment
    async with cli.sess() as s:
        s.add(Staff(full_name="Rahbar Bir", tg_id=15, roles="rahbar", current_role="rahbar", phone="+998900000015"))
        s.add(Payment(enrollment_id=1, month="2026-12", amount=300000, method="naqd", status="tasdiq", paid_date=date(2026, 12, 1)))
        s.add(Payment(enrollment_id=1, month="2026-12", amount=999, method="naqd", status="kutilmoqda", paid_date=date(2026, 12, 1)))
        await s.commit()
    f = await _home(cli, 14)
    assert f["ok"] and f["role"] == "moliya" and f["income"] == 300000 and f["pays"] == 1 and f["total"] == 1
    b = await _home(cli, 15)
    assert b["ok"] and b["role"] == "rahbar" and b["students"] == 1 and b["lessons_today"] == 2 and b["income"] == 300000
    assert set(b["funnel"]) == {"start", "go", "consent", "name", "phone", "done"} and "+99890" not in str(b)
    assert "income" not in await _home(cli, 13) and "income" not in await _home(cli, 11)   # boshqa rol summani ko'rmaydi


async def test_strangers_blocked(cli):
    assert not (await _home(cli, 999))["ok"]           # xodim emas
    assert (await cli.get("/o/s")).status == 200
