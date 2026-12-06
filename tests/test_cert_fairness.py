"""Sertifikat adolati: onlayn testga kirmagan o'quvchi (0 ball) boshqa varag'i hisobiga sertifikat olmaydi."""
from datetime import date, time

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot import certs as C
from app.db.models import (Base, Certificate, Enrollment, Exam, ExamResult, Group, Staff, Student, Test, TestPaper)


@pytest.fixture
async def sess(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sm = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(C, "Session", sm)
    async def fake_deliver(*a, **k): return 0
    monkeypatch.setattr(C, "deliver", fake_deliver)
    yield sm
    await eng.dispose()


async def test_no_show_gets_no_certificate(sess):
    async with sess() as s:
        s.add(Staff(full_name="Rahbar", tg_id=1, roles="rahbar", current_role="rahbar", phone="+998900000001"))
        g = Group(name="9-sinf", days="har", start_time=time(16, 0))
        s.add(g); await s.flush()
        ex = Exam(group_id=g.id, date=date(2026, 12, 5), week=date(2026, 11, 30), status="otdi", kind="test")
        s.add(ex); await s.flush()
        t1 = Test(group_id=g.id, topic="Qog'oz", n_questions=2, status="tasdiq", exam_id=ex.id)
        t2 = Test(group_id=g.id, topic="Onlayn", n_questions=2, status="tasdiq", exam_id=ex.id)
        s.add_all([t1, t2]); await s.flush()
        enr = {}
        for k in "ABC":
            st = Student(full_name=f"Talaba {k}"); s.add(st); await s.flush()
            e = Enrollment(student_id=st.id, group_id=g.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1))
            s.add(e); await s.flush(); enr[k] = e.id
        def paper(t, k, ans, via=None, correct=0):
            return TestPaper(test_id=t.id, enrollment_id=enr[k], code=f"{t.id}{k}", variant="A", qids=[1, 2], perms=[[0, 1, 2, 3]] * 2,
                             key="AA", answers=ans, correct=correct, via=via)
        s.add_all([paper(t1, "A", "AA", correct=2), paper(t2, "A", "AA", "online", 2),     # A: ikkalasini ham yechdi → 100%
                   paper(t1, "B", "AA", correct=2), paper(t2, "B", "--", "missed", 0),     # B: onlayn testga kirmadi
                   paper(t1, "C", "AB", correct=1), paper(t2, "C", "AB", "online", 1)])    # C: 50% (60% dan past)
        for k, pc in (("A", 100.0), ("B", 100.0), ("C", 50.0)):
            s.add(ExamResult(exam_id=ex.id, enrollment_id=enr[k], percent=pc, score=pc))
        await s.commit()
        eid = ex.id
    made = await C.exam_certs(None, eid)
    async with sess() as s:
        names = {c.name for c in (await s.execute(select(Certificate))).scalars()}
    assert len(made) == 2 and names == {"Talaba A"}            # faqat A: guruh o'rni + 100%; B (kirmagan) olmaydi
