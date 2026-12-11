"""Muzlatilgan o'quvchi qaytganda: davomatda ko'rinadi, «keldi» belgilansa muzlatish avtomatik tugaydi,
to'lov qarorini FAQAT moliya/rahbar chiqaradi; o'qituvchi o'z guruhida kartadan ham ochadi."""
from datetime import date, time

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import services as S
from app.bot import edit as ED
from app.bot import handlers as H
from app.bot import status as ST
from app.db.models import Attendance, Base, Enrollment, Freeze, Group, Parent, Staff, Student, StudentParent

DAY = date(2026, 12, 11)


class Bot:
    def __init__(self): self.sent = []
    async def send_message(self, chat_id, text, **kw): self.sent.append((chat_id, text, kw.get("reply_markup")))


class Msg:
    html_text = "x"
    def __init__(self): self.out = []
    async def edit_text(self, text, **kw): self.out.append(text)
    async def answer(self, text, **kw): self.out.append(text)


class CB:
    def __init__(self, data, tg):
        self.data, self.from_user, self.message, self.alerts = data, type("U", (), {"id": tg})(), Msg(), []
    async def answer(self, text=None, show_alert=False, **kw): self.alerts.append(text)


@pytest.fixture
async def env(monkeypatch):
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
    monkeypatch.setattr(S, "today", lambda: DAY)
    monkeypatch.setattr(ST, "today", lambda: DAY)
    async with sess() as s:
        boss = Staff(full_name="Rahbar", tg_id=1, roles="rahbar", current_role="rahbar", phone="+998900000001")
        fin = Staff(full_name="Moliya", tg_id=4, roles="moliya", current_role="moliya", phone="+998900000004")
        tea = Staff(full_name="Ustoz", tg_id=3, roles="oqituvchi", current_role="oqituvchi", phone="+998900000003")
        oth = Staff(full_name="Boshqa", tg_id=5, roles="oqituvchi", current_role="oqituvchi", phone="+998900000005")
        g = Group(name="9-sinf", days="har", start_time=time(16, 0), teacher=tea)
        a, b = Student(full_name="Ali", tier=3, status="muzlatilgan"), Student(full_name="Bobur", tier=3)
        par = Parent(full_name="Ota", phone="+998901112233", tg_id=9)
        s.add_all([boss, fin, tea, oth, g, par, a, b]); await s.flush()
        s.add(StudentParent(student_id=a.id, parent_id=par.id))
        ea = Enrollment(student=a, group=g, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1), price_override=350_000)
        eb = Enrollment(student=b, group=g, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1), price_override=350_000)
        s.add_all([ea, eb]); await s.flush()
        fz = Freeze(enrollment_id=ea.id, start=date(2026, 12, 3), end=date(2026, 12, 3).replace(month=12, day=31),
                    reason="3 dars ketma-ket kelmadi (avtomatik)", recalc="kutilmoqda")
        s.add(fz); await s.commit()
        les = await S.get_or_create_lesson(s, g.id, DAY)
        await s.commit()
        ids = {"a": ea.id, "b": eb.id, "sa": a.id, "g": g.id, "lid": les.id, "fz": fz.id}
    yield sess, Bot(), ids


async def test_roster_shows_frozen_but_group_roster_does_not(env):
    sess, bot, ids = env
    async with sess() as s:
        rows, frozen = await S.attendance_roster(s, ids["g"], DAY)
        plain = await S.group_roster(s, ids["g"], DAY)
    assert {e.id for e in rows} == {ids["a"], ids["b"]} and frozen == {ids["a"]}
    assert [e.id for e in plain] == [ids["b"]]


async def test_marking_frozen_present_ends_freeze_and_asks_finance(env):
    sess, bot, ids = env
    r = await H.submit_attendance(bot, 3, ids["lid"], {ids["a"]: "k", ids["b"]: "k"})
    assert r["ok"] and r["counts"]["k"] == 2 and r["returned"] == ["Ali"]
    async with sess() as s:
        f = await s.get(Freeze, ids["fz"])
        assert f.end == date(2026, 12, 10) and f.recalc == "kutilmoqda"          # kechagacha; to'lov qarori kutilmoqda
        assert (await s.get(Student, ids["sa"])).status == "faol"
        att = (await s.execute(select(Attendance).where(Attendance.enrollment_id == ids["a"]))).scalar_one()
        assert att.mark == "k"
    to_fin = [m for m in bot.sent if m[2] is not None and "Qayta hisob" in m[1]]
    assert {m[0] for m in to_fin} == {1, 4}                                      # rahbar va moliya hal qiladi
    assert 9 in {m[0] for m in bot.sent}                                         # ota-onaga xabar


async def test_not_marked_or_absent_keeps_freeze(env):
    sess, bot, ids = env
    r = await H.submit_attendance(bot, 3, ids["lid"], {ids["b"]: "k", ids["a"]: "y"})      # muzlatilganga «kelmadi» yozilmaydi
    assert r["ok"] and r["returned"] == [] and r["counts"] == {"k": 1, "l": 0, "y": 0}
    async with sess() as s:
        assert (await s.get(Freeze, ids["fz"])).end == date(2026, 12, 31)
        assert (await s.execute(select(Attendance).where(Attendance.enrollment_id == ids["a"]))).first() is None
        assert (await s.get(Student, ids["sa"])).status == "muzlatilgan"


async def _payable(s, eid):
    from sqlalchemy.orm import selectinload
    e = (await s.execute(select(Enrollment).where(Enrollment.id == eid).options(selectinload(Enrollment.group)))).scalar_one()
    return (await S.month_status(s, e, 2026, 12)).payable


async def test_only_finance_or_boss_decide_payment(env):
    sess, bot, ids = env
    async with sess() as s:
        before = await _payable(s, ids["a"])
    await H.submit_attendance(bot, 3, ids["lid"], {ids["a"]: "k", ids["b"]: "k"})
    async with sess() as s:
        assert await _payable(s, ids["a"]) == before   # qaror chiqquncha o'zgarmaydi
    c = CB(f"fzok:{ids['fz']}", 3)                                               # o'qituvchi hal qila olmaydi
    await ST.fz_decide(c)
    assert c.alerts == ["Ruxsat yo'q."]
    async with sess() as s:
        assert (await s.get(Freeze, ids["fz"])).recalc == "kutilmoqda"
    await ST.fz_decide(CB(f"fzok:{ids['fz']}", 4))                              # moliya hal qiladi
    async with sess() as s:
        assert (await s.get(Freeze, ids["fz"])).recalc == "tasdiq"
        assert await _payable(s, ids["a"]) < before


async def test_card_button_and_group_permission(env):
    sess, bot, ids = env
    text, kb = await ED._student_card(ids["sa"], "oqituvchi")
    data = [b.callback_data for row in kb.inline_keyboard for b in row]
    assert f"fzr:{ids['fz']}" in data and "muzlatilgan: 03.12" in text
    other = CB(f"fzr:{ids['fz']}", 5)                                            # boshqa guruh o'qituvchisi
    await ST.fz_return(other, bot)
    assert other.alerts and "o'z o'qituvchisi" in other.alerts[0]
    async with sess() as s:
        assert (await s.get(Freeze, ids["fz"])).end == date(2026, 12, 31)
    mine = CB(f"fzr:{ids['fz']}", 3)                                             # o'z o'qituvchisi
    await ST.fz_return(mine, bot)
    async with sess() as s:
        f = await s.get(Freeze, ids["fz"])
        assert f.end == date(2026, 12, 10) and f.recalc == "kutilmoqda"
        assert (await s.get(Student, ids["sa"])).status == "faol"
    assert {m[0] for m in bot.sent if m[2] is not None and "Qayta hisob" in m[1]} == {1, 4}
    again = CB(f"fzr:{ids['fz']}", 3)                                            # ikki marta bosish — xavfsiz
    await ST.fz_return(again, bot)
    assert again.alerts and "Allaqachon" in again.alerts[0]


async def test_leave_refunds_prepaid_future_month(env):
    from app.db.models import Payment
    sess, bot, ids = env
    async with sess() as s:
        s.add_all([Payment(enrollment_id=ids["a"], month="2026-12", amount=200_000, method="naqd", paid_date=DAY),
                   Payment(enrollment_id=ids["a"], month="2027-01", amount=200_000, method="naqd", paid_date=DAY)])
        await s.commit()
    async with sess() as s:
        assert await S.prepaid_after(s, ids["a"], "2026-12") == {"2027-01": 200_000}
    c = CB(f"lvr:{ids['a']}:x", 1)
    from app.bot.status import LEAVE_REASONS
    code = next(iter(LEAVE_REASONS))
    c.data = f"lvr:{ids['a']}:{code}"
    await ST.leave_confirm(c)
    txt = c.message.out[-1]
    assert "Oldindan to'langan" in txt and "2027-01" in txt and "Qaytariladigan pul" in txt
