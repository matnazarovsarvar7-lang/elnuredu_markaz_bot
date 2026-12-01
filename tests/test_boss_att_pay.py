"""Rahbar: davomat tarixi/tahriri (to'liq qayta hisob) va «Oylik berish» hisoblari."""
from datetime import date, datetime, time

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import services as S
from app.bot import att_history as AH
from app.bot import boss_pay as BP
from app.bot import fixes as FX
from app.db.models import Attendance, Base, Enrollment, Group, Payroll, Payout, Setting, Staff, Student


class FakeBot:
    pass


@pytest.fixture
async def env(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    for mod in (AH, FX, BP):
        monkeypatch.setattr(mod, "Session", sess)
    sent = []

    async def fake_send(bot, tg, text, **kw):
        sent.append((tg, text))
    monkeypatch.setattr(AH, "send", fake_send)
    monkeypatch.setattr(FX, "send", fake_send)
    monkeypatch.setattr(AH, "today", lambda: date(2026, 12, 1))
    monkeypatch.setattr(FX, "today", lambda: date(2026, 12, 1))
    async with sess() as s:
        boss = Staff(full_name="Rahbar", tg_id=1, roles="rahbar", current_role="rahbar", phone="+998900000001")
        t = Staff(full_name="Ustoz", tg_id=2, roles="oqituvchi", current_role="oqituvchi", phone="+998900000002", oklad=1_000_000)
        g = Group(name="9-sinf", days="har", start_time=time(16, 0), teacher=t)
        stu = Student(full_name="Ali Valiyev", tier=2)
        s.add_all([boss, t, g, stu]); await s.flush()
        enr = Enrollment(student_id=stu.id, group_id=g.id, join_date=date(2026, 11, 16), registered_at=date(2026, 11, 16))
        s.add(enr); await s.flush()
        l1 = await S.get_or_create_lesson(s, g.id, date(2026, 11, 18))
        l2 = await S.get_or_create_lesson(s, g.id, date(2026, 12, 1))
        await S.save_attendance(s, l1, {enr.id: "y"}, t)
        await s.commit()
        ids = dict(eid=enr.id, l1=l1.id, l2=l2.id, sid=stu.id, tid=t.id)
    yield sess, ids, sent
    await eng.dispose()


async def _coins(sess, sid):
    async with sess() as s:
        return (await s.get(Student, sid)).coins


async def test_history_edit_recalculates(env):
    sess, ids, sent = env
    eid, l1 = ids["eid"], ids["l1"]
    c0 = await _coins(sess, ids["sid"])
    r = await AH.apply_change(FakeBot(), 1, eid, l1, mark="k")          # kelmadi -> keldi
    assert r.get("ok") and r["notes"]
    c1 = await _coins(sess, ids["sid"])
    assert c1 > c0
    r = await AH.apply_change(FakeBot(), 1, eid, l1, hw="done")
    assert r.get("ok")
    c2 = await _coins(sess, ids["sid"])
    assert c2 > c1
    r = await AH.apply_change(FakeBot(), 1, eid, l1, mark="y")          # qayta kelmadi: vazifa coini ham qaytadi
    assert r.get("ok")
    assert await _coins(sess, ids["sid"]) == c0
    async with sess() as s:
        a = (await s.execute(select(Attendance).where(Attendance.lesson_id == l1))).scalar_one()
        assert a.mark == "y" and a.homework is None
    r = await AH.apply_change(FakeBot(), 1, eid, l1, hw="done")        # kelmaganga vazifa — rad
    assert r.get("err")


async def test_missing_row_created_and_roles(env):
    sess, ids, _ = env
    r = await AH.apply_change(FakeBot(), 1, ids["eid"], ids["l2"], mark="l")     # 1-dekabr darsi yozuvi yo'q edi
    assert r.get("ok")
    async with sess() as s:
        a = (await s.execute(select(Attendance).where(Attendance.lesson_id == ids["l2"]))).scalar_one()
        assert a.mark == "l"
    assert (await AH.apply_change(FakeBot(), 2, ids["eid"], ids["l2"], mark="k")).get("err")   # o'qituvchi — mumkin emas


async def test_closed_month_locked_and_view(env):
    sess, ids, _ = env
    async with sess() as s:
        s.add(Setting(key="closed_2026-11", value={"at": "x"}))
        await s.commit()
    assert (await AH.apply_change(FakeBot(), 1, ids["eid"], ids["l1"], mark="k")).get("err")
    text, kb = await AH.view_month(1, ids["eid"], "2026-11")
    assert "oy yopilgan" in text and "Butun tarix" in text
    assert not any(b.callback_data.startswith("ahe:") for row in kb.inline_keyboard for b in row)
    assert isinstance(await AH.view_month(2, ids["eid"]), str)


async def test_payroll_screen(env):
    sess, ids, _ = env
    async with sess() as s:
        s.add(Setting(key="closed_2026-11", value={"at": "x"}))
        s.add(Payroll(staff_id=ids["tid"], month="2026-11", lines=[["Oklad", 1_000_000]], gross=1_000_000,
                      avans=200_000, bonus=0, penalty=0, net=800_000))
        s.add(Payout(staff_id=ids["tid"], month="2026-11", kind="oylik", amount=300_000, status="berildi"))
        await s.commit()
        d = await BP.month_rows(s, "2026-11")
    assert d["closed"] and len(d["rows"]) == 1
    r = d["rows"][0]
    assert (r["net"], r["paid"], r["left"]) == (800_000, 300_000, 500_000)
    assert "Oklad" in BP.row_text(r, "2026-11") and "500" in BP.summary_text(d)
    r = await BP.render(1, "2026-11")
    assert r[0].startswith("💸") and len(r[1].inline_keyboard) == 2
    assert await BP.render(2, "2026-11") is None
