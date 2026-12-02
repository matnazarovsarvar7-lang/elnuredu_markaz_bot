"""Ketgan o'quvchi faqat kelgan darslari uchun to'laydi; natija (sertifikat) belgilash."""
from datetime import date, time

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import selectinload
from sqlalchemy.pool import StaticPool

from app import services as S
from app.db.models import Achievement, Attendance, Base, Enrollment, Group, Lesson, Staff, Student
from app.logic.calendar import lesson_dates


@pytest.fixture
async def sess():
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    return async_sessionmaker(eng, expire_on_commit=False)


async def _mk(sess, left, attended, absent=0):
    async with sess() as s:
        tea = Staff(full_name="U", tg_id=3, roles="oqituvchi", current_role="oqituvchi")
        g = Group(name="G", days="toq", start_time=time(16, 0), teacher=tea)
        st = Student(full_name="Ali")
        e = Enrollment(student=st, group=g, join_date=date(2026, 12, 1), registered_at=date(2026, 12, 1), tier=1,
                       left_date=left, active=False)
        s.add_all([tea, g, st, e]); await s.flush()
        days = [d for d in lesson_dates(2026, 12, g.days, from_day=1) if d <= left]
        for i, d in enumerate(days):
            l = Lesson(group_id=g.id, date=d); s.add(l); await s.flush()
            if i < attended + absent:
                s.add(Attendance(lesson_id=l.id, enrollment_id=e.id, mark="k" if i < attended else "y"))
        await s.commit()
        return e.id, len(days)


async def test_leaver_pays_only_attended(sess):
    eid, held = await _mk(sess, date(2026, 12, 12), attended=3, absent=2)
    async with sess() as s:
        e = await s.get(Enrollment, eid, options=[selectinload(Enrollment.group), selectinload(Enrollment.student)])
        st = await S.month_status(s, e, 2026, 12)
        _, total = S._frozen_share(e, 2026, 12, [])
        full = await S.enrollment_fee(s, e, 2026, 12)
        assert 0 < st.payable < full
        assert st.payable == S.round_to(full * 3 / total)


async def test_set_outcome_creates_achievement(sess):
    eid, _ = await _mk(sess, date(2026, 12, 12), attended=3)
    async with sess() as s:
        boss = Staff(full_name="R", tg_id=1, roles="rahbar", current_role="rahbar")
        tea = (await s.execute(select(Staff).where(Staff.tg_id == 3))).scalar_one()
        s.add(boss); await s.flush()
        e = await s.get(Enrollment, eid, options=[selectinload(Enrollment.group), selectinload(Enrollment.student)])
        e.outcome = "kutilmoqda"
        assert len(await S.pending_outcomes(s)) == 1 and len(await S.pending_outcomes(s, tea)) == 1
        ach = await S.set_outcome(s, e, "bitirdi", tea, "FILE", "B+")
        assert ach.status == "kutilmoqda" and e.outcome == "bitirdi" and e.outcome_file == "FILE"
        assert not await S.pending_outcomes(s)
        e2 = await S.set_outcome(s, e, "bitirdi", boss, "F2", "A")
        assert e2.status == "tasdiq" and e2.approved_by == boss.id
        assert (await s.execute(select(Achievement))).scalars().all().__len__() == 2


def test_debt_open_monthly_rule():
    from app import services as S
    assert not S.debt_open(2026, 12, date(2026, 12, 4))
    assert S.debt_open(2026, 12, date(2026, 12, 5))
    assert not S.debt_open(2027, 1, date(2027, 1, 3))      # yangi oy 5-sanagacha qarz emas
    assert S.debt_open(2026, 12, date(2027, 1, 3))         # o'tgan oy qarzi doim ko'rinadi
    assert S.debt_open(2027, 1, date(2027, 1, 5))
    assert not S.debt_open(2026, 11, date(2027, 1, 9))     # eski (o'chirilgan) oylar


async def test_wall_wins_and_card(sess):
    from app.logic import achv_card as C
    eid, _ = await _mk(sess, date(2026, 12, 12), attended=3)
    async with sess() as s:
        e = await s.get(Enrollment, eid)
        for kind, lv, det, st in (("sertifikat", "A+", "Matematika", "tasdiq"), ("otm", "grant", "TATU", "tasdiq"),
                                  ("maktab", "-", "Prezident maktabi", "tasdiq"), ("litsey", "-", "Akademik", "tasdiq"),
                                  ("olimpiada", "respublika", "Fizika", "tasdiq"), ("sertifikat", "B", "x", "kutilmoqda")):
            s.add(Achievement(student_id=e.student_id, group_id=e.group_id, kind=kind, level=lv, detail=det,
                              year="2026-2027", status=st))
        await s.commit()
        wins = await S.achievement_wins(s, "2026-2027")
        assert len(wins) == 5                                   # tasdiqlanmagani chiqmaydi
        assert {w["word"] for w in wins} == {"A+", "Grant", "Prezident", "Litsey", "Respublika"}
        assert await S.achievement_wins(s, "2025-2026") == []
    png = C.render("2026–2027", "02.12.2026", [C.Win(w["name"], w["group"], w["kind"], w["word"]) for w in wins])
    assert png[:4] == b"\x89PNG"
