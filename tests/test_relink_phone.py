"""Raqam ota-ona kartasidan o'quvchiga ko'chirilgach ham bot odamni taniydi (oldin ro'yxatdan o'tgan)."""
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import services as S
from app.db.models import Base, Parent, Setting, Student


@pytest.fixture
async def sess():
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(eng, expire_on_commit=False)
    await eng.dispose()


async def _scene(sess, stu_tg=None):
    async with sess() as s:
        st = Student(full_name="Elnurbek Rajabov", phone=None, tg_id=stu_tg)
        s.add(st)
        await s.flush()
        s.add(Setting(key="prof:555", value={"name": "Elnurbek Rajabov", "phone": "+998901112233"}))
        await s.commit()
        return st.id


async def test_heal_student_after_phone_moved(sess):
    sid = await _scene(sess)
    async with sess() as s:                                     # admin raqamni o'quvchiga qo'ydi
        (await s.get(Student, sid)).phone = "+998901112233"
        await s.commit()
    async with sess() as s:
        who = await S.who_by_tg(s, 555)
        assert who.student and who.student.id == sid
    async with sess() as s:
        assert (await s.get(Student, sid)).tg_id == 555         # saqlangan


async def test_adopt_on_phone_edit_from_orphan_parent(sess):
    sid = await _scene(sess)
    async with sess() as s:                                     # eski ota-ona yozuvi: tg bor, bolasi yo'q
        s.add(Parent(phone="+998901112233", tg_id=777))
        stu = await s.get(Student, sid)
        stu.phone = "+998901112233"
        assert await S.adopt_phone(s, stu) == 777
        await s.commit()
    async with sess() as s:
        assert (await S.who_by_tg(s, 777)).student.id == sid


async def test_no_steal_and_unknown_stay_guest(sess):
    sid = await _scene(sess, stu_tg=999)                        # o'quvchi allaqachon boshqa akkauntga ulangan
    async with sess() as s:
        (await s.get(Student, sid)).phone = "+998901112233"
        await s.commit()
    async with sess() as s:
        who = await S.who_by_tg(s, 555)
        assert not (who.student or who.parent or who.staff)     # begonaga ulanmaydi
        assert (await s.get(Student, sid)).tg_id == 999
