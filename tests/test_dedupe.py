"""Bir o'quvchi bir guruhda ikki marta bo'lmaydi; takrorlar ma'lumot yo'qotmasdan birlashadi."""
from datetime import date

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import dedupe as D
from app.db.models import Base, Enrollment, Group, Parent, Payment, Student, StudentParent


@pytest.fixture
async def sess():
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(eng, expire_on_commit=False)
    await eng.dispose()


async def _seed(s):
    g = Group(name="PM matematika", days="dushanba")
    st = Student(full_name="Quvondiqov Amirbek", grade=4)
    s.add_all([g, st])
    await s.flush()
    return g, st


async def test_merge_duplicate_enrollments_keeps_payments(sess):
    async with sess() as s:
        g, st = await _seed(s)
        a = Enrollment(student_id=st.id, group_id=g.id, join_date=date(2026, 12, 1), registered_at=date(2026, 12, 1))
        b = Enrollment(student_id=st.id, group_id=g.id, join_date=date(2026, 12, 3), registered_at=date(2026, 12, 3))
        s.add_all([a, b])
        await s.flush()
        s.add_all([Payment(enrollment_id=a.id, month="2026-12", amount=100, method="naqd", paid_date=date(2026, 12, 1)),
                   Payment(enrollment_id=b.id, month="2026-12", amount=200, method="naqd", paid_date=date(2026, 12, 3))])
        await s.commit()
    async with sess() as s:
        assert await D.merge_enrollments(s) == 1
        await s.commit()
        rows = (await s.execute(select(Enrollment))).scalars().all()
        assert len(rows) == 1 and rows[0].join_date == date(2026, 12, 1)
        assert sum(p.amount for p in (await s.execute(select(Payment))).scalars()) == 300     # to'lov yo'qolmadi
        assert await D.merge_enrollments(s) == 0


async def test_unique_index_blocks_second_active(sess):
    async with sess() as s:
        g, st = await _seed(s)
        gid, sid = g.id, st.id
        s.add(Enrollment(student_id=sid, group_id=gid, join_date=date(2026, 12, 1), registered_at=date(2026, 12, 1)))
        await s.commit()
        await s.execute(text("CREATE UNIQUE INDEX ux_enr_active ON enrollments (student_id, group_id) WHERE active"))
        s.add(Enrollment(student_id=sid, group_id=gid, join_date=date(2026, 12, 5), registered_at=date(2026, 12, 5)))
        with pytest.raises(IntegrityError):
            await s.commit()
        await s.rollback()
        # ketgan (faol emas) yozuv bo'lsa — qayta qo'shish mumkin
        e = (await s.execute(select(Enrollment))).scalars().first()
        e.active = False
        await s.commit()
        s.add(Enrollment(student_id=sid, group_id=gid, join_date=date(2026, 12, 9), registered_at=date(2026, 12, 9)))
        await s.commit()


async def test_merge_duplicate_students(sess):
    async with sess() as s:
        g = Group(name="PM", days="dushanba")
        par = Parent(phone="+998901116090")
        a = Student(full_name="Quvondiqov Amirbek", grade=4, parents=[par], coins=5)
        b = Student(full_name="Amirbek Quvondiqov", grade=4, parents=[par], coins=2)
        s.add_all([g, a, b])
        await s.flush()
        ea = Enrollment(student_id=a.id, group_id=g.id, join_date=date(2026, 12, 1), registered_at=date(2026, 12, 1))
        eb = Enrollment(student_id=b.id, group_id=g.id, join_date=date(2026, 12, 1), registered_at=date(2026, 12, 1))
        s.add_all([ea, eb])
        await s.flush()
        s.add(Payment(enrollment_id=eb.id, month="2026-12", amount=300, method="naqd", paid_date=date(2026, 12, 1)))
        await s.commit()
        aid, bid = a.id, b.id
    async with sess() as s:
        groups = await D.find_dup_students(s)
        assert len(groups) == 1 and {x.id for x in groups[0]} == {aid, bid}
        assert (await D.merge_students(s, aid, bid))["moved"] == 1
        await s.commit()
    async with sess() as s:
        assert [x.id for x in (await s.execute(select(Student))).scalars()] == [aid]
        st = await s.get(Student, aid)
        assert st.coins == 7
        assert len((await s.execute(select(Enrollment))).scalars().all()) == 1
        assert (await s.execute(select(Payment.amount))).scalar() == 300
        assert len((await s.execute(select(StudentParent))).scalars().all()) == 1


async def test_pay_for_waived_group_goes_to_that_group(sess, monkeypatch):
    """Ikkala fan uchun to'lov: «hisoblanmagan» guruh ham to'lovni oladi (ortiqcha boshqasiga ketmaydi)."""
    from app import services as S
    from app.db.models import Payment
    async with sess() as s:
        g1, g2 = Group(name="Fizika juft", days="seshanba"), Group(name="Matematika toq", days="dushanba")
        st = Student(full_name="Matqurbon Yarashev", grade=9)
        s.add_all([g1, g2, st])
        await s.flush()
        e1 = Enrollment(student_id=st.id, group_id=g1.id, join_date=date(2026, 12, 1), registered_at=date(2026, 12, 1))
        e2 = Enrollment(student_id=st.id, group_id=g2.id, join_date=date(2026, 12, 1), registered_at=date(2026, 12, 1))
        s.add_all([e1, e2])
        await s.commit()
        sid, id1, id2 = st.id, e1.id, e2.id

    async def fake(s2, enr, y, m):
        paid = await S.paid_for_month(s2, enr.id, "2026-12")
        if enr.id == id1:          # Fizika: qoida bo'yicha hisoblanmagan, to'lov tushsa — tiklanadi
            return S.MonthStatus(enr, 300_000, 300_000 if paid else 0, paid, waived=not paid, wn=(1, 2), base=300_000)
        return S.MonthStatus(enr, 350_000, 350_000, paid, base=350_000)
    monkeypatch.setattr(S, "month_status", fake)
    async with sess() as s:
        sd = await S.student_debt(s, sid, 2026, 12)
        assert sd.debt == 350_000 and [p.base for p in sd.parts if p.waived] == [300_000]
        res = await S.record_student_payment(s, sid, 650_000, "naqd", date(2026, 12, 7), "2026-12", None, include_waived=True)
        await s.commit()
        assert sorted((e.id, p.amount) for e, p in res) == sorted([(id1, 300_000), (id2, 350_000)])
    async with sess() as s:
        sd = await S.student_debt(s, sid, 2026, 12)
        assert sd.debt == 0 and all(p.state[0] == "paid" for p in sd.parts)      # endi ikkalasi «to'langan»
