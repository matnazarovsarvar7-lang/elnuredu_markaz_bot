import asyncio
from datetime import date, time

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base, Enrollment, Group, Parent, Staff, Student
from app import services as S


def test_phone():
    assert S.norm_phone("90 123 45 67") == "+998901234567"
    assert S.norm_phone("+998 (90) 123-45-67") == "+998901234567"
    assert S.norm_phone("123") is None


@pytest.mark.asyncio
async def test_flow():
    eng = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    s = async_sessionmaker(eng, expire_on_commit=False)()
    t = Staff(full_name="Ustoz", phone="+998900000001", roles="oqituvchi")
    g = Group(name="Ingliz A1", days="toq", start_time=time(14), teacher=t)
    stu = Student(full_name="Aziza", tier=2)
    par = Parent(phone="+998900000002", children=[stu])
    s.add_all([t, g, stu, par]); await s.flush()
    enr = Enrollment(student=stu, group=g, join_date=date(2026, 11, 16), registered_at=date(2026, 11, 16))
    s.add(enr); await s.flush()

    who = await S.link_by_phone(s, 555, "+998900000002")
    assert who.parent and who.parent.children[0].full_name == "Aziza"
    who = await S.link_by_phone(s, 556, "+998900000001")
    assert who.staff and who.staff.current_role == "oqituvchi"

    st = await S.month_status(s, enr, 2026, 11)
    assert (st.gross, st.debt) == (162_000, 162_000)

    les = await S.get_or_create_lesson(s, g.id, date(2026, 11, 18))
    await S.save_attendance(s, les, {enr.id: "y"}, t)
    assert stu.coins == -1
    await S.save_attendance(s, les, {enr.id: "k"}, t)   # tuzatildi: -1 -> +1
    assert stu.coins == 1
    await S.save_homework(s, les, {enr.id: "done"}, t)
    assert stu.coins == 3

    await S.record_payment(s, enr, 162_000, "naqd", date(2026, 11, 20), "2026-11", t)
    assert stu.coins == 3 + 8          # 162 000 // 20 000 = 8, 5-sanadan keyin — bonus yo'q
    st = await S.month_status(s, enr, 2026, 11)
    assert st.debt == 0

    await S.record_payment(s, enr, 300_000, "naqd", date(2026, 12, 3), "2026-12", t)
    assert stu.coins == 11 + 15 + 5    # dekabr: 15 + 5-sanagacha bonus

    await s.close(); await eng.dispose()


async def test_card_payment_and_debtors():
    eng = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    s = async_sessionmaker(eng, expire_on_commit=False)()
    boss = Staff(full_name="Rahbar", phone="+998900000009", roles="rahbar,oqituvchi")
    g = Group(name="G", days="juft", teacher=boss)
    a, b = Student(full_name="Ali", tier=1), Student(full_name="Vali", tier=3)
    s.add_all([boss, g, a, b]); await s.flush()
    ea = Enrollment(student=a, group=g, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 8), price_override=200_000)
    eb = Enrollment(student=b, group=g, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 8), price_override=350_000)
    s.add_all([ea, eb]); await s.flush()
    assert len(await S.debtors(s, 2026, 12)) == 2
    pay = await S.record_payment(s, ea, 200_000, "karta", date(2026, 12, 4), "2026-12", None,
                                 status="kutilmoqda", receipt_hash="abc")
    assert a.coins == 0 and len(await S.pending_payments(s)) == 1
    assert await S.duplicate_receipt(s, "abc")
    await S.confirm_payment(s, pay, boss)
    assert a.coins == 10 + 5          # 200 000 / 20 000 = 10, 4-dekabr -> bonus
    left = await S.debtors(s, 2026, 12)
    assert [x.enrollment.student.full_name for x in left] == ["Vali"]
    found = await S.search_students(s, "ali")
    assert {x.full_name for x in found} == {"Ali", "Vali"}
    await s.close(); await eng.dispose()


async def test_student_level_payment_split():
    eng = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    s = async_sessionmaker(eng, expire_on_commit=False)()
    boss = Staff(full_name="Rahbar", phone="+998900000009", roles="rahbar")
    g1, g2 = Group(name="Fizika", days="juft", teacher=boss), Group(name="Milliy", days="toq", teacher=boss)
    k = Student(full_name="Kamron", tier=3)
    s.add_all([boss, g1, g2, k]); await s.flush()
    for g in (g1, g2):
        s.add(Enrollment(student=k, group=g, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 8),
                         price_override=350_000))
    await s.flush()
    res = await S.record_student_payment(s, k.id, 400_000, "naqd", date(2026, 11, 8), "2026-11", boss)
    assert sorted(p.amount for _, p in res) == [200_000, 200_000]
    sd = await S.student_debt(s, k.id, 2026, 11)
    assert sd.debt == 300_000 and len({p.batch for _, p in res}) == 1
    res = await S.record_student_payment(s, k.id, 300_000, "karta", date(2026, 11, 9), "2026-11", boss,
                                         status="kutilmoqda")
    assert k.coins == 20 and len(await S.batch_payments(s, res[0][1])) == 2
    for p in await S.batch_payments(s, res[0][1]):
        await S.confirm_payment(s, p, boss)
    assert (await S.student_debt(s, k.id, 2026, 11)).debt == 0
    assert k.coins == 35                 # jami 700 000 / 20 000 = 35 (8-noyabr — bonus yo'q)
    assert len(await S.student_debtors(s, 2026, 11)) == 0
    await s.close(); await eng.dispose()


async def test_bonus_once_per_student():
    eng = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    s = async_sessionmaker(eng, expire_on_commit=False)()
    boss = Staff(full_name="Rahbar", phone="+998900000009", roles="rahbar")
    g1, g2 = Group(name="A", days="juft", teacher=boss), Group(name="B", days="toq", teacher=boss)
    k = Student(full_name="K", tier=3)
    s.add_all([boss, g1, g2, k]); await s.flush()
    for g in (g1, g2):
        s.add(Enrollment(student=k, group=g, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1),
                         price_override=350_000))
    await s.flush()
    await S.record_student_payment(s, k.id, 350_000, "naqd", date(2026, 12, 2), "2026-12", boss)
    assert k.coins == 17                       # hali to'liq emas — bonus yo'q
    await S.record_student_payment(s, k.id, 350_000, "naqd", date(2026, 12, 4), "2026-12", boss)
    assert k.coins == 17 + 18 + 5               # 700k jami: 35 coin, +5 bitta marta
    await s.close(); await eng.dispose()


@pytest.mark.asyncio
async def test_relink_staff_added_after_self_registration():
    from app.db.models import Setting
    eng = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    s = async_sessionmaker(eng, expire_on_commit=False)()
    s.add(Setting(key="prof:777", value={"name": "Dilora Xudarganova", "phone": "+998900000009"}))
    s.add(Setting(key="prof:778", value={"name": "Boshqa Odam", "phone": "+998900000099"}))
    st = Staff(full_name="Dilora", phone="+998900000009", roles="oqituvchi,yordamchi")
    s.add(st); await s.flush()
    assert await S.relink_staff(s, 778) is None                    # raqami xodimlarda yo'q
    got = await S.relink_staff(s, 777)
    assert got and got.tg_id == 777 and got.current_role == "oqituvchi"
    assert (await S.who_by_tg(s, 777)).staff.id == st.id
    assert await S.relink_staff(s, 777) is None                    # allaqachon bog'langan
    st.tg_id = 999
    assert await S.relink_staff(s, 778) is None                    # boshqa akkauntga bog'langan xodimni olib qo'ymaydi


def test_noshow_rule():
    w = S.noshow_waived
    assert w(0, 0, True) is False and w(0, 0, False) is False          # davomat umuman belgilanmagan — hisoblanadi
    assert w(0, 5, True) and w(1, 4, True) and not w(2, 3, True)       # oy tugagan: 2 dan kam kelgan — hisoblanmaydi
    assert w(1, 2, False) and w(0, 2, False)                           # joriy oy: 1 tagacha kelib, 2 ta dars kelmagan
    assert not w(0, 1, False) and not w(1, 1, False)                   # yangi o'quvchi hali o'qiyapti — to'lov bor
    assert not w(2, 9, True)


async def test_noshow_month_status(monkeypatch):
    from app.db.models import Attendance, Lesson
    eng = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    s = async_sessionmaker(eng, expire_on_commit=False)()
    boss = Staff(full_name="Rahbar", phone="+998900000009", roles="rahbar")
    g = Group(name="G", days="har", teacher=boss)
    names = ["Hech", "Bitta", "Ikki", "Toladi"]
    studs = [Student(full_name=n, tier=3) for n in names]
    s.add_all([boss, g, *studs]); await s.flush()
    enrs = [Enrollment(student=x, group=g, join_date=date(2026, 12, 1), registered_at=date(2026, 12, 1), price_override=350_000) for x in studs]
    s.add_all(enrs); await s.flush()
    marks = {0: "yyyy", 1: "kyyy", 2: "kkyy", 3: "yyyy"}
    for i in range(4):
        les = Lesson(group_id=g.id, date=date(2026, 12, 1 + i)); s.add(les); await s.flush()
        for k, e in enumerate(enrs):
            s.add(Attendance(lesson_id=les.id, enrollment_id=e.id, mark=marks[k][i]))
    await s.flush()
    await S.record_payment(s, enrs[3], 350_000, "naqd", date(2026, 12, 2), "2026-12", None)   # oldindan to'lagan — hisoblanadi
    monkeypatch.setattr(S, "today", lambda: date(2026, 12, 5))
    got = {names[i]: await S.month_status(s, e, 2026, 12) for i, e in enumerate(enrs)}
    assert got["Hech"].payable == 0 and got["Hech"].waived and got["Hech"].debt == 0
    assert got["Bitta"].payable == 0 and got["Bitta"].waived
    assert got["Ikki"].payable > 0 and not got["Ikki"].waived and got["Ikki"].debt > 0
    assert got["Toladi"].payable > 0 and not got["Toladi"].waived                          # pul olingan — bekor qilinmaydi
    assert {x.enrollment.student.full_name for x in await S.debtors(s, 2026, 12)} == {"Ikki"}
    # oldingi oy (noyabr) qoidadan tashqari — eski tarix/qarz qo'lda kiritilgan
    assert (await S.month_status(s, enrs[0], 2026, 11)).waived is False
    await s.close(); await eng.dispose()


def test_noshow_left_student():
    w = S.noshow_waived
    assert w(0, 0, False, left=True) and w(1, 0, False, left=True)      # chiqib ketgan: 2 darsga yetmagan
    assert not w(2, 0, False, left=True)


async def test_debts_start_on_dec5_and_old_months_erased(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    s = async_sessionmaker(eng, expire_on_commit=False)()
    boss = Staff(full_name="Rahbar", phone="+998900000009", roles="rahbar")
    g = Group(name="G", days="juft", teacher=boss)
    a = Student(full_name="Ali", tier=3)
    s.add_all([boss, g, a]); await s.flush()
    e = Enrollment(student=a, group=g, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1), price_override=300_000)
    s.add(e); await s.flush()
    monkeypatch.setattr(S, "today", lambda: date(2026, 12, 4))
    assert await S.debtors(s, 2026, 12) == [] and await S.student_debtors(s, 2026, 12) == []     # 5-dekabrgacha hech kim qarzdor emas
    monkeypatch.setattr(S, "today", lambda: date(2026, 12, 5))
    assert len(await S.debtors(s, 2026, 12)) == 1
    assert await S.billing_floor(s) == (2026, 12)                                                  # noyabr va oldingi qarzlar yo'q
    await s.close(); await eng.dispose()
