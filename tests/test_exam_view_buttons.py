"""Nazorat natijalari xabari: o'quvchilar javoblari va savollar tahlili tugmalari bor."""
from datetime import date, time

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot import exams as EX
from app.db.models import Base, Enrollment, Exam, ExamResult, Group, Staff, Student, Test


class Msg:
    def __init__(self):
        self.out = []

    async def answer(self, text, reply_markup=None, **kw):
        self.out.append((text, reply_markup))


class CB:
    def __init__(self, data):
        self.data, self.message, self.from_user = data, Msg(), type("U", (), {"id": 1})()

    async def answer(self, *a, **kw):
        pass


async def test_results_message_has_answers_and_question_buttons(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(EX, "Session", sess)
    import app.bot.tests_flow as TF
    monkeypatch.setattr(TF, "Session", sess)
    async with sess() as s:
        tea = Staff(full_name="Ustoz", tg_id=3, roles="oqituvchi", current_role="oqituvchi")
        s.add(tea); await s.flush()
        g = Group(name="9-sinf", days="har", start_time=time(16, 0), teacher_id=tea.id)
        st = Student(full_name="Ali Valiyev")
        s.add_all([g, st]); await s.flush()
        e = Enrollment(student_id=st.id, group_id=g.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1))
        ex = Exam(group_id=g.id, date=date(2026, 12, 3), week=date(2026, 11, 30), status="otdi", kind="test", max_score=30)
        s.add_all([e, ex]); await s.flush()
        s.add(ExamResult(exam_id=ex.id, enrollment_id=e.id, score=17, percent=56.7))
        s.add(Test(group_id=g.id, exam_id=ex.id, topic="Kasrlar", n_questions=30, status="tasdiq"))
        await s.commit()
        eid = ex.id
    cb = CB(f"exv:{eid}")
    await EX.exam_view(cb)
    text, kb = cb.message.out[0]
    data = [b.callback_data for row in kb.inline_keyboard for b in row]
    assert "Ali Valiyev: 17/30" in text
    assert f"exa:{eid}" in data and f"exq:{eid}" in data and f"anx:{eid}" in data
    await eng.dispose()
