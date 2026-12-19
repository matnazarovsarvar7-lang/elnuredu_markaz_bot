"""Dam olish kunlari (nazoratlar bekor, ball yozilmaydi, to'lov o'zgarmaydi) va rahbar tanlagan oylik sanasi."""
from datetime import date, datetime, time

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import payroll as PR
from app import services as S
from app.bot import holidays as HB
from app.db.models import Base, Enrollment, Exam, Group, Staff, Student


class Bot:
    def __init__(self): self.sent = []
    async def send_message(self, chat_id, text, **kw): self.sent.append((chat_id, text))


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
    monkeypatch.setattr(S, "_HOL", [])
    monkeypatch.setattr(PR, "_PAYDAY", [])
    async with sess() as s:
        boss = Staff(full_name="Rahbar", tg_id=32, roles="rahbar", current_role="rahbar", phone="+998900000032")
        tea = Staff(full_name="Ustoz", tg_id=34, roles="oqituvchi", current_role="oqituvchi", phone="+998900000034")
        s.add_all([boss, tea]); await s.flush()
        g = Group(name="9-sinf", days="har", start_time=time(16, 0), teacher_id=tea.id)
        s.add(g); await s.flush()
        st = Student(full_name="Ali Valiyev"); s.add(st); await s.flush()
        e = Enrollment(student_id=st.id, group_id=g.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1))
        s.add(e)
        s.add_all([Exam(group_id=g.id, date=date(2026, 12, 31), week=date(2026, 12, 28), status="reja", conductor_id=tea.id),
                   Exam(group_id=g.id, date=date(2027, 1, 5), week=date(2027, 1, 4), status="reja", conductor_id=tea.id)])
        await s.commit()
        ids = {"g": g.id, "e": e.id, "tea": tea.id}
    yield sess, ids
    await eng.dispose()


def test_parse_range():
    t = date(2026, 12, 19)
    assert HB.parse_range("31.12", t) == (date(2026, 12, 31), date(2026, 12, 31), "")
    assert HB.parse_range("30.12-02.01 Yangi yil", t) == (date(2026, 12, 30), date(2027, 1, 2), "Yangi yil")
    assert HB.parse_range("08.03", t)[0] == date(2027, 3, 8)                        # o'tgan oy — keyingi yil
    assert isinstance(HB.parse_range("salom", t), str)
    assert isinstance(HB.parse_range("01.12-31.01", t), str)                         # 31 kundan ko'p
    assert isinstance(HB.parse_range("31.02", t), str)


async def test_holiday_cancels_exams_and_blocks_points(env, monkeypatch):
    sess, ids = env
    bot = Bot()
    from sqlalchemy.orm import selectinload

    async def enr(s):
        return (await s.execute(select(Enrollment).where(Enrollment.id == ids["e"])
                                .options(selectinload(Enrollment.group), selectinload(Enrollment.student)))).scalar_one()
    async with sess() as s:
        before = await S.month_status(s, await enr(s), 2026, 12)
    assert (await HB.add_holiday(bot, 34, date(2026, 12, 30), date(2027, 1, 2), "Yangi yil")).get("err")   # faqat rahbar
    r = await HB.add_holiday(bot, 32, date(2026, 12, 30), date(2027, 1, 2), "Yangi yil")
    assert r["cancelled"] and len(r["cancelled"]) == 1
    async with sess() as s:
        exs = {x.date: x for x in (await s.execute(select(Exam))).scalars()}
        assert exs[date(2026, 12, 31)].status == "bekor" and exs[date(2027, 1, 5)].status == "reja"
        assert await S.group_paused(s, ids["g"], date(2027, 1, 1))
        assert not await S.group_paused(s, ids["g"], date(2027, 1, 3))
        g = await s.get(Group, ids["g"])
        assert S.todays_groups([g], date(2026, 12, 31)) == [] and S.todays_groups([g], date(2027, 1, 4)) == [g]
        after = await S.month_status(s, await enr(s), 2026, 12)
    assert after.payable == before.payable                                          # to'lov o'zgarmaydi
    assert PR.penalty_row(ids["tea"], -2, "oqituvchi", date(2026, 12, 31), "x") is None
    assert PR.penalty_row(ids["tea"], 3, "oqituvchi", date(2026, 12, 31), "x") is None   # bonus ham yo'q
    assert PR.penalty_row(ids["tea"], -2, "oqituvchi", date(2027, 1, 4), "x") is not None
    assert any(c == 34 and "Dam olish kuni" in t for c, t in bot.sent)               # o'qituvchiga xabar
    assert any(c == 34 and "nazorat bekor" in t for c, t in bot.sent)
    assert (await HB.add_holiday(bot, 32, date(2027, 1, 1), date(2027, 1, 1), "")).get("err")   # ustma-ust
    assert (await HB.remove_holiday(32, 0))["ok"]
    async with sess() as s:
        assert not await S.group_paused(s, ids["g"], date(2027, 1, 1))


def test_close_moment_with_payday(monkeypatch):
    monkeypatch.setattr(PR, "_PAYDAY", [])
    assert PR.close_moment(2026, 12) == datetime(2026, 12, 31, 14)                  # eski tartib
    monkeypatch.setattr(PR, "_PAYDAY", [("2026-12", 25)])
    assert PR.close_moment(2026, 11) == datetime(2026, 11, 30, 14)                  # oldingi oylar o'zgarmaydi
    assert PR.close_moment(2026, 12) == datetime(2026, 12, 25, 23, 59, 59)
    assert PR.close_moment(2027, 2) == datetime(2027, 2, 25, 23, 59, 59)
    assert PR.current_month(datetime(2026, 12, 25, 20)) == "2026-12"
    assert PR.current_month(datetime(2026, 12, 26, 9)) == "2027-01"                 # 26-dan — keyingi oy
    a, b = PR.period("2027-01")
    assert a + PR.UTC_SHIFT == datetime(2026, 12, 25, 23, 59, 59)
    monkeypatch.setattr(PR, "_PAYDAY", [("2026-12", 31)])
    assert PR.close_moment(2027, 2) == datetime(2027, 2, 28, 23, 59, 59)            # qisqa oy — oxirgi kun
    monkeypatch.setattr(PR, "_PAYDAY", [("2026-12", 25), ("2027-03", 0)])
    assert PR.close_moment(2027, 3) == datetime(2027, 3, 31, 14)                    # 0 — eski tartibga qaytish


async def test_set_payday_from_current_or_next(env, monkeypatch):
    monkeypatch.setattr(HB, "now_local", lambda: datetime(2026, 12, 19, 10))
    assert (await HB.set_payday(34, 25)).get("err")                                  # faqat rahbar
    r = await HB.set_payday(32, 25)
    assert r["from"] == "2026-12" and PR.close_moment(2026, 12) == datetime(2026, 12, 25, 23, 59, 59)
    r = await HB.set_payday(32, 15)                                                  # 15-dekabr o'tdi — yanvardan
    assert r["from"] == "2027-01"
    assert PR.close_moment(2026, 12) == datetime(2026, 12, 25, 23, 59, 59) and PR.close_moment(2027, 1).day == 15
    assert (await HB.set_payday(32, 5)).get("err")


async def test_payroll_excel_report(env):
    sess, _ = env
    from app.bot.boss_pay import report_xlsx
    async with sess() as s:
        data = await report_xlsx(s, "2026-12")
    from openpyxl import load_workbook
    import io
    wb = load_workbook(io.BytesIO(data))
    assert wb.sheetnames == ["Xulosa", "Xodimlar", "Tafsilot"]
    assert any("Ustoz" == (r[0].value) for r in wb["Xodimlar"].iter_rows(min_row=2))
