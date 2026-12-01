"""1-dekabr ma'lumot ishlari: fizika toq→juft, o'quvchini chiqarish, o'tgan oy qarzlari, Reklama hisoblari."""
from datetime import date, datetime, time

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import services as S
from app.bot import reklama as RK
from app.db.models import Base, Enrollment, Group, Lead, Parent, Payment, Student, Setting
from app.ops import dec1


@pytest.fixture
async def sess():
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    mk = async_sessionmaker(eng, expire_on_commit=False)
    async with mk() as s:
        toq = Group(name="Fizika toq", subject="Fizika", days="toq", start_time=time(16))
        juft = Group(name="Fizika juft", subject="Fizika", days="juft", start_time=time(16))
        s.add_all([toq, juft])
        await s.flush()
        for n, tier in (("Haydarov Momojon", 2), ("Bahromova Sabina", 2), ("Yorbayev Kamron", 2)):
            st = Student(full_name=n, tier=tier)
            s.add(st); await s.flush()
            s.add(Enrollment(student_id=st.id, group_id=toq.id, join_date=date(2026, 9, 1), registered_at=date(2026, 9, 1), tier=tier))
        s.add(Parent(phone="+998900000001", full_name="Ota", tg_id=111))
        await s.commit()
    yield mk
    await eng.dispose()


async def test_fizika_move_keeps_students_and_archives(sess):
    async with sess() as s:
        dry = await dec1.fizika(s, None, None, False)
        assert any("Haydarov Momojon" in x for x in dry)
        assert (await s.execute(select(Group).where(Group.name == "Fizika toq"))).scalar_one().active
    async with sess() as s:
        await dec1.fizika(s, None, None, True)
    async with sess() as s:
        juft = (await s.execute(select(Group).where(Group.name == "Fizika juft"))).scalar_one()
        enrs = (await s.execute(select(Enrollment).where(Enrollment.active))).scalars().all()
        assert len(enrs) == 3 and all(e.group_id == juft.id and e.tier == 2 for e in enrs)
        assert not (await s.execute(select(Group).where(Group.name == "Fizika toq (arxiv)"))).scalar_one().active


async def test_chiqar_keeps_record(sess):
    async with sess() as s:
        assert "❌" in (await dec1.chiqar(s, "Nomalum Odam", True))[0]
        await dec1.chiqar(s, "Yorbayev Kamron", True)
    async with sess() as s:
        st = (await s.execute(select(Student).where(Student.full_name == "Yorbayev Kamron"))).scalar_one()
        assert st.status == "ketgan"
        assert not (await s.execute(select(Enrollment).where(Enrollment.student_id == st.id, Enrollment.active))).first()


async def test_qarz_matches_and_reports_missing(sess):
    items = [("Haydarov Momojon", 250_000), ("Bahromova Sabina", 300_000), ("Yoq Odam", 100_000), ("Sultonov Behruz", 50_000)]
    async with sess() as s:
        log = await dec1.qarz(s, items, "2026-11", False)
        assert (await s.execute(select(Payment))).first() is None          # ko'rish — yozilmaydi
        assert any("Yoq Odam" in x for x in log) and any("Sultonov Behruz" in x for x in log)
    async with sess() as s:
        await dec1.qarz(s, items, "2026-11", True)
        await dec1.qarz(s, items, "2026-11", True)                           # ikkinchi marta — takror yozilmaydi
    async with sess() as s:
        st = (await s.execute(select(Student).where(Student.full_name == "Bahromova Sabina"))).scalar_one()
        e = (await s.execute(select(Enrollment).where(Enrollment.student_id == st.id))).scalar_one()
        await s.refresh(e, ["group", "student"])
        ms = await S.month_status(s, e, 2026, 11)
        assert ms.debt == 300_000 and ms.payable == 300_000
        h = (await s.execute(select(Student).where(Student.full_name == "Haydarov Momojon"))).scalar_one()
        eh = (await s.execute(select(Enrollment).where(Enrollment.student_id == h.id))).scalar_one()
        await s.refresh(eh, ["group", "student"])
        assert (await S.month_status(s, eh, 2026, 11)).debt == 250_000
        pays = (await s.execute(select(Payment))).scalars().all()
        assert len(pays) == 1 and pays[0].created_at.year == 2026 and pays[0].created_at.month == 10


async def test_reklama_segments_and_optout(sess):
    async with sess() as s:
        stud = (await s.execute(select(Student).where(Student.full_name == "Haydarov Momojon"))).scalar_one()
        par = (await s.execute(select(Parent))).scalar_one()
        from app.db.models import StudentParent
        s.add(StudentParent(student_id=stud.id, parent_id=par.id))
        s.add(Lead(child_name="Yangi", tg_id=222, status="yangi"))
        await s.commit()
        assert sorted(await RK.recipients(s, "faol")) == [111]
        assert sorted(await RK.recipients(s, "all")) == [111, 222]
        s.add(Setting(key="adv_off_111", value={"on": True}))
        await s.commit()
        assert await RK.recipients(s, "faol") == []
        c = await RK.counts(s)
        assert c["faol"]["total"] == 3 and c["lead"]["reach"] == 1
        rows = await RK.base_rows(s)
        assert len(rows) == 3


async def test_sinov_removes_only_test_data(sess):
    from app.db.models import Attendance, Lesson
    async with sess() as s:
        g = Group(name="Sinov guruh", subject="Test", days="toq", start_time=time(10))
        s.add(g); await s.flush()
        stu = Student(full_name="Sinov Bola", tier=2)
        s.add(stu); await s.flush()
        e = Enrollment(student_id=stu.id, group_id=g.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1), tier=2)
        s.add(e); await s.flush()
        les = Lesson(group_id=g.id, date=date(2026, 11, 3))
        s.add(les); await s.flush()
        s.add(Attendance(lesson_id=les.id, enrollment_id=e.id, mark="k"))
        s.add(Payment(enrollment_id=e.id, month="2026-11", amount=100000, method="naqd", status="tasdiq", paid_date=date(2026, 11, 2)))
        await s.commit()
    async with sess() as s:
        dry = await dec1.sinov(s, [], [], False)
        assert any("Sinov Bola" in x for x in dry) and not any("Haydarov" in x for x in dry)
        assert (await s.execute(select(Student).where(Student.full_name == "Sinov Bola"))).scalar_one()
    async with sess() as s:
        await dec1.sinov(s, [], [], True)
    async with sess() as s:
        names = {x.full_name for x in (await s.execute(select(Student))).scalars()}
        assert "Sinov Bola" not in names and "Haydarov Momojon" in names and len(names) == 3
        assert not (await s.execute(select(Group).where(Group.name == "Sinov guruh"))).first()
        assert (await s.execute(select(Group).where(Group.name == "Fizika toq"))).scalar_one()
        assert not (await s.execute(select(Payment))).first() and not (await s.execute(select(Attendance))).first()
        assert len((await s.execute(select(Enrollment))).scalars().all()) == 3


def test_exams_hub_is_simple():
    from app.bot.exams import hub_keyboard
    for role in ("rahbar", "oqituvchi"):
        kb = hub_keyboard(role, 2, 3)
        assert len(kb) == 5 and all(len(r) == 1 for r in kb)
        assert all(b.callback_data != "noop" for r in kb for b in r)


async def test_tarix_wipes_history_keeps_people(sess, monkeypatch):
    from app.bot import exams as EX
    monkeypatch.setattr(EX, "Session", sess)
    from app.db.models import Attendance, Exam, ExamResult, Lesson, Murojaat, Test
    async with sess() as s:
        g = (await s.execute(select(Group).where(Group.name == "Fizika juft"))).scalar_one()
        e = (await s.execute(select(Enrollment))).scalars().first()
        stu = await s.get(Student, e.student_id)
        stu.coins = 40
        old = Lesson(group_id=g.id, date=date(2026, 11, 20)); new = Lesson(group_id=g.id, date=date(2026, 12, 1))
        ex = Exam(group_id=g.id, date=date(2026, 11, 22), week=date(2026, 11, 16), status="otdi")
        s.add_all([old, new, ex, Murojaat(category="savol", text="x", created_at=datetime(2026, 11, 5))]); await s.flush()
        s.add_all([Attendance(lesson_id=old.id, enrollment_id=e.id, mark="k"), Attendance(lesson_id=new.id, enrollment_id=e.id, mark="k"),
                   ExamResult(exam_id=ex.id, enrollment_id=e.id, score=5, percent=50),
                   Test(group_id=g.id, exam_id=ex.id, topic="Eski")])
        await s.commit()
    async with sess() as s:
        dry = await dec1.tarix(s, date(2026, 12, 1), False)
        assert any("lessons" in x for x in dry)
        assert len((await s.execute(select(Lesson))).scalars().all()) == 2
    async with sess() as s:
        await dec1.tarix(s, date(2026, 12, 1), True)
    async with sess() as s:
        assert [l.date for l in (await s.execute(select(Lesson))).scalars()] == [date(2026, 12, 1)]
        assert len((await s.execute(select(Attendance))).scalars().all()) == 1
        for m in (Exam, ExamResult, Test, Murojaat):
            assert not (await s.execute(select(m))).first()
        assert len((await s.execute(select(Student))).scalars().all()) == 3 and len((await s.execute(select(Group))).scalars().all()) == 2
        assert all(x.coins == 0 for x in (await s.execute(select(Student))).scalars())
        assert (await s.get(Setting, "billing_start")).value == {"month": "2026-11"}
        assert await S.billing_floor(s) == (2026, 11) and S.floor_month((2026, 11), 2026, 9) == (2026, 11)


async def test_full_clean_is_one_step_and_safe_to_rerun(sess, monkeypatch):
    from app.bot import exams as EX
    from app.db.models import CoinTx, Lesson, Murojaat
    monkeypatch.setattr(EX, "Session", sess)
    async with sess() as s:
        real = (await s.execute(select(Group).where(Group.name == "Fizika juft"))).scalar_one()
        test_g = Group(name="Sinov guruhi", subject="Sinov", days="toq", start_time=time(10))
        s.add(test_g); await s.flush()
        ts = Student(full_name="Sinov Bola"); s.add(ts); await s.flush()
        s.add(Enrollment(student_id=ts.id, group_id=test_g.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1)))
        e = (await s.execute(select(Enrollment).where(Enrollment.group_id != test_g.id))).scalars().first()
        stu = await s.get(Student, e.student_id)
        s.add_all([Lesson(group_id=real.id, date=date(2026, 11, 20)), Lesson(group_id=real.id, date=date(2026, 12, 3)),
                   Murojaat(category="savol", text="x", created_at=datetime(2026, 11, 5)),
                   CoinTx(student_id=stu.id, amount=10, kind="bonus", reason="eski", created_at=datetime(2026, 11, 10)),
                   CoinTx(student_id=stu.id, amount=7, kind="bonus", reason="yangi", created_at=datetime(2026, 12, 2))])
        stu.coins = 17
        await s.commit()
        sid = stu.id
    async with sess() as s:
        dry = await dec1.full_clean(s, False)                     # ko'rib chiqish — hech narsa o'chmaydi
        assert any("Sinov Bola" in x for x in dry)
        assert (await s.execute(select(Student).where(Student.full_name == "Sinov Bola"))).first()
    async with sess() as s:
        await dec1.full_clean(s, True)
    async with sess() as s:
        assert not (await s.execute(select(Student).where(Student.full_name == "Sinov Bola"))).first()
        assert not (await s.execute(select(Group).where(Group.name == "Sinov guruhi"))).first()
        assert [l.date for l in (await s.execute(select(Lesson))).scalars()] == [date(2026, 12, 3)]   # 1-dekabrdan keyingisi qoladi
        assert not (await s.execute(select(Murojaat))).first()
        assert len((await s.execute(select(Student))).scalars().all()) == 3                           # haqiqiy o'quvchilar qoladi
        assert (await s.get(Student, sid)).coins == 7                                                  # faqat yangi coin
        gs = {g.name: g for g in (await s.execute(select(Group))).scalars()}
        toq = [g for n, g in gs.items() if g.subject != "Sinov" and "fizika" in n.lower() and g.days == "toq"]
        assert all(not g.active for g in toq)                                                          # Fizika toq yopilgan
    async with sess() as s:
        await dec1.full_clean(s, True)                             # qayta ishga tushirish — hech narsani buzmaydi
    async with sess() as s:
        assert (await s.get(Student, sid)).coins == 7
        assert len((await s.execute(select(Lesson))).scalars().all()) == 1
