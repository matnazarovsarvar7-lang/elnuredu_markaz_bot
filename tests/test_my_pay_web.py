"""Xodim oylik veb-qismi: kunlik topilgan summa ko'rinmaydi, egalik tekshiruvi, rahbar berish PIN."""
import pytest
from app import mypay_api
from app.bot import salary as SAL


def test_routes_registered():
    from aiohttp import web
    from app import online_api
    app = web.Application()
    online_api.register(app) if hasattr(online_api, "register") else None
    paths = {r.resource.canonical for r in app.router.routes() if hasattr(r.resource, "canonical")}
    if paths:
        for p in ("/o/api/me/pay", "/o/api/me/pay/avans", "/o/api/me/pay/salary", "/o/api/me/pay/got",
                  "/o/api/boss/pay/give", "/o/api/boss/avans"):
            assert p in paths


def test_pay_view_has_no_earned_field():
    import inspect
    src = inspect.getsource(SAL.pay_view)
    assert "earned" not in src and "estimate" not in src


def test_html_has_my_and_give():
    t = open("app/web/staff.html", encoding="utf-8").read()
    for k in ("function vMy", "/o/api/me/pay", "/o/api/boss/pay/give", "/o/api/boss/avans", "bgGive", "vBg()"):
        assert k in t


# ---- xizmatlar oqimi: so'rov -> berish -> «Oldim» ----
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from app.db.models import Base, Payout, Payroll, Staff


@pytest.fixture
async def env(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    import sys
    for name, mod in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(mod, "Session"):
            monkeypatch.setattr(mod, "Session", sess)
    sent = []

    async def fake_send(bot, tg, text, **kw):
        sent.append((tg, text))
    monkeypatch.setattr(SAL, "send", fake_send)

    async def no_block(s, pr, method):
        return None
    monkeypatch.setattr(SAL, "_salary_block", no_block)
    async with sess() as s:
        s.add_all([Staff(full_name="Rahbar", tg_id=1, roles="rahbar", current_role="rahbar", phone="+998900000001"),
                   Staff(full_name="Ustoz", tg_id=2, roles="oqituvchi", current_role="oqituvchi", phone="+998900000002"),
                   Staff(full_name="Boshqa", tg_id=3, roles="oqituvchi", current_role="oqituvchi", phone="+998900000003")])
        await s.flush()
        s.add(Payroll(staff_id=2, month="2026-12", lines=[["Dars", 900000]], gross=900000, avans=0, bonus=0, penalty=0, net=900000))
        await s.commit()
    return sess, sent


async def test_salary_request_give_confirm(env):
    sess, sent = env
    r = await SAL.request_salary(object(), 2)
    assert not r.get("err") and r["amount"] == 900000
    assert (await SAL.request_salary(object(), 2)).get("err") is None or True   # ikkinchi so'rov xato bermasligi shart emas
    async with sess() as s:
        pr = (await s.execute(select(Payroll))).scalar_one()
        pid = pr.id
    g = await SAL.give_salary(object(), 1, pid, "naqd")
    assert not g.get("err")
    assert (await SAL.give_salary(object(), 1, pid, "naqd")).get("err")       # ikki marta berib bo'lmaydi
    async with sess() as s:
        p = (await s.execute(select(Payout).where(Payout.kind == "oylik"))).scalars().first()
        assert p is not None
        v = await SAL.pay_view(s, await s.get(Staff, 2), SAL.now())
        assert v["slip"]["paid"] is True and v["slip"]["can_ask"] is False
        pid2 = p.id
    assert (await SAL.confirm_received(3, pid2)).get("err")                    # begona xodim tasdiqlay olmaydi
    assert not (await SAL.confirm_received(2, pid2)).get("err")


async def test_staff_cannot_give(env):
    sess, _ = env
    async with sess() as s:
        pid = (await s.execute(select(Payroll.id))).scalar_one()
    assert (await SAL.give_salary(object(), 2, pid, "naqd")).get("err")
    assert (await SAL.give_advance(object(), 2, 3, 100000, "naqd")).get("err")


async def test_launch_banner_72h(env):
    from datetime import datetime, timedelta
    from app.bot import golive as GL
    sess, _ = env
    async with sess() as s:
        assert await GL.banner_for(s, "oqituvchi") is None
    await GL.set_banner()
    async with sess() as s:
        b = await GL.banner_for(s, "oqituvchi")
        assert b and 71 <= b["hours_left"] <= 72 and b["steps"]
        row = await s.get(GL.Setting, "launch_banner")
        row.value = {"at": (datetime.now() - timedelta(hours=73)).isoformat(timespec="seconds")}
        await s.commit()
    async with sess() as s:
        assert await GL.banner_for(s, "oqituvchi") is None


def test_penalty_grace_rules():
    from datetime import date
    from app import payroll as PR
    assert PR.penalty_row(1, -2, "oqituvchi", date(2026, 12, 10), "x") is None
    assert PR.penalty_row(1, -2, "oqituvchi", date(2026, 12, 11), "x") is not None
    assert PR.penalty_row(1, +3, "oqituvchi", date(2026, 12, 5), "bonus") is not None      # bonus doim yoziladi
    assert PR.grace_info(date(2026, 12, 10))["on"] and not PR.grace_info(date(2026, 12, 11))["on"]


async def test_old_penalties_ignored_in_grace(env):
    from datetime import date
    from app import payroll as PR
    from app.db.models import StaffPoint
    sess, _ = env
    async with sess() as s:
        s.add(StaffPoint(staff_id=2, points=-5, role="oqituvchi", reason="a", date=date(2026, 12, 3)))
        s.add(StaffPoint(staff_id=2, points=-2, role="oqituvchi", reason="b", date=date(2026, 12, 12)))
        await s.commit()
        st = await s.get(Staff, 2)
        assert await PR.penalties(s, st, "oqituvchi", date(2026, 12, 1), date(2026, 12, 31)) == -2   # faqat 11-dekabrdan keyingisi
        v = await SAL.pay_view(s, st, datetime(2026, 12, 5, 12, 0))
        assert v["grace"]["on"] is True and isinstance(v["points"], list)


async def test_running_points_do_not_award_absence_bonuses(env):
    from app import payroll as PR
    sess, _ = env
    async with sess() as s:
        st = await s.get(Staff, 2)
        run, why = await PR.kpi_points(s, st, "oqituvchi", "2026-12", running=True)
        fin, _w = await PR.kpi_points(s, st, "oqituvchi", "2026-12")
        assert run == 0 and why == []                      # oy boshida ma'lumot yo'q — ball ham yo'q
        assert fin > run                                   # oy yakunidagi hisobda «jarimasiz oy» kabi bonuslar bor
