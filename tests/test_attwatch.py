"""Davomat nazorati: olinmagan darslar, adminga kelmaganlar ro'yxati, yangi o'quvchi, oldindan to'lagan."""
from datetime import date, datetime, time

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import services as S
from app.bot import attwatch as AW
from app.db.models import Attendance, Base, Enrollment, Group, Lesson, Parent, Staff, Student, StudentParent


class Bot:
    def __init__(self): self.sent = []
    async def send_message(self, chat_id, text, **kw): self.sent.append((chat_id, text, kw.get("reply_markup")))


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
    box = {"day": date(2026, 12, 2)}
    monkeypatch.setattr(AW, "now", lambda: datetime.combine(box["day"], time(21, 0), AW.TZ))
    monkeypatch.setattr(S, "today", lambda: box["day"])
    async with sess() as s:
        boss = Staff(full_name="Rahbar", tg_id=1, roles="rahbar", current_role="rahbar", phone="+998900000001")
        adm = Staff(full_name="Admin", tg_id=2, roles="admin", current_role="admin", phone="+998900000002")
        tea = Staff(full_name="Ustoz", tg_id=3, roles="oqituvchi", current_role="oqituvchi", phone="+998900000003")
        g = Group(name="9-sinf", days="har", start_time=time(16, 0), teacher=tea)
        names = ["Ali", "Bobur", "Vali", "Gani"]
        studs = [Student(full_name=n, tier=3) for n in names]
        par = Parent(full_name="Ota", phone="+998901112233", tg_id=9)
        s.add_all([boss, adm, tea, g, par, *studs]); await s.flush()
        s.add(StudentParent(student_id=studs[0].id, parent_id=par.id))
        enrs = [Enrollment(student=x, group=g, join_date=date(2026, 12, 1), registered_at=date(2026, 12, 1), price_override=350_000)
                for x in studs]
        s.add_all(enrs); await s.commit()
        ids = [e.id for e in enrs]
        gid = g.id
    yield sess, Bot(), box, ids, gid


async def _lesson(sess, gid, day, marks: dict[int, str], confirmed=True, reason=None):
    async with sess() as s:
        les = Lesson(group_id=gid, date=day, confirmed_at=datetime.combine(day, time(18, 0)) if confirmed else None)
        s.add(les); await s.flush()
        for eid, m in marks.items():
            s.add(Attendance(lesson_id=les.id, enrollment_id=eid, mark=m, absence_reason=reason if m == "y" else None))
        await s.commit()


async def test_missing_and_escalation(env):
    sess, bot, box, ids, gid = env
    async with sess() as s:
        assert [g.name for g, _ in await AW.missing_on(s, date(2026, 12, 2))] == ["9-sinf"]
        assert await AW.missing_on(s, date(2026, 11, 30)) == []                  # 1-dekabrdan oldin hisobga olinmaydi
    await AW.evening_missing(bot)
    assert [t for t, *_ in bot.sent] == [1] and "9-sinf" in bot.sent[0][1]
    await AW.evening_missing(bot)                                               # bir marta
    assert len(bot.sent) == 1
    box["day"] = date(2026, 12, 3)
    bot.sent.clear()
    await AW.morning_missing(bot)
    assert {t for t, *_ in bot.sent} == {1, 3}                                  # rahbar va o'qituvchi
    await _lesson(sess, gid, date(2026, 12, 2), {i: "k" for i in ids})
    async with sess() as s:
        assert await AW.missing_on(s, date(2026, 12, 2)) == []


async def test_month_end_gaps(env):
    sess, bot, box, ids, gid = env
    box["day"] = date(2026, 12, 30)
    await _lesson(sess, gid, date(2026, 12, 1), {i: "k" for i in ids})
    async with sess() as s:
        gaps = await AW.month_gaps(s, date(2026, 12, 4))
    assert [d.day for d in gaps["9-sinf"]] == [2, 3, 4]
    await AW.month_end_gaps(bot)
    assert bot.sent and bot.sent[0][0] == 1 and "9-sinf" in bot.sent[0][1]
    box["day"] = date(2026, 12, 10)
    n = len(bot.sent)
    await AW.month_end_gaps(bot)                                                # oy oxiri emas
    assert len(bot.sent) == n


async def test_absent_list_for_admin(env):
    sess, bot, box, ids, gid = env
    await _lesson(sess, gid, date(2026, 12, 1), {ids[0]: "y", ids[1]: "k", ids[2]: "k", ids[3]: "k"})
    await _lesson(sess, gid, date(2026, 12, 2), {ids[0]: "y", ids[1]: "y", ids[2]: "k", ids[3]: "k"})
    async with sess() as s:
        from sqlalchemy import update
        await s.execute(update(Attendance).where(Attendance.enrollment_id == ids[1], Attendance.mark == "y").values(absence_reason="kasal"))
        await S.record_payment(s, (await s.get(Enrollment, ids[1])), 350_000, "naqd", date(2026, 12, 2), "2026-12", None)
        await s.commit()
    await AW.absent_list(bot)
    admin_msgs = [m for m in bot.sent if m[0] == 2]
    assert len(admin_msgs) == 1
    txt = admin_msgs[0][1]
    assert "Ali" in txt and "Bobur" not in txt and "+998901112233" in txt            # Bobur sababi aniqlangan — qayta so'ralmaydi
    assert "to'lov hisoblanmaydi" in txt                                        # Ali: 0 keldi, 2 kelmadi, to'lamagan
    assert any(c.callback_data == f"en:{ids[0]}" for row in admin_msgs[0][2].inline_keyboard for c in row)
    boss = [m for m in bot.sent if m[0] == 1]
    assert not boss                                                             # Bobur 1 kelgan edi? yo'q — 1/2: oldindan to'lagan, lekin 1 ta kelmagan
    await AW.absent_list(bot)                                                   # kuniga bir marta
    assert len([m for m in bot.sent if m[0] == 2]) == 1


async def test_prepaid_stop_goes_to_boss(env):
    sess, bot, box, ids, gid = env
    await _lesson(sess, gid, date(2026, 12, 1), {ids[1]: "k", ids[0]: "k", ids[2]: "k", ids[3]: "k"})
    await _lesson(sess, gid, date(2026, 12, 2), {ids[1]: "y", ids[0]: "k", ids[2]: "k", ids[3]: "k"})
    await _lesson(sess, gid, date(2026, 12, 3), {ids[1]: "y", ids[0]: "k", ids[2]: "k", ids[3]: "k"})
    async with sess() as s:
        await S.record_payment(s, (await s.get(Enrollment, ids[1])), 350_000, "naqd", date(2026, 12, 1), "2026-12", None)
        await s.commit()
    box["day"] = date(2026, 12, 3)
    await AW.absent_list(bot)
    boss = [m for m in bot.sent if m[0] == 1]
    assert len(boss) == 1 and "Oldindan to'lagan" in boss[0][1] and "Bobur" in boss[0][1]


async def test_new_student_question_and_answer(env):
    sess, bot, box, ids, gid = env
    await _lesson(sess, gid, date(2026, 12, 2), {ids[0]: "k", ids[1]: "y", ids[2]: "k", ids[3]: "k"})
    await _lesson(sess, gid, date(2026, 12, 1), {ids[2]: "k", ids[3]: "k"})
    await AW.new_student_check(bot)
    to_tea = [m for m in bot.sent if m[0] == 3]
    assert len(to_tea) == 1 and "Ali" in to_tea[0][1]                           # faqat 1 ta darsga kelgan Ali
    await AW.new_student_check(bot)
    assert len([m for m in bot.sent if m[0] == 3]) == 1                         # bir marta

    class Msg:
        def __init__(self): self.t = None
        async def edit_text(self, t, **kw): self.t = t

    class CB:
        def __init__(self, data, uid):
            self.data, self.message, self.from_user = data, Msg(), type("U", (), {"id": uid})()
        async def answer(self, *a, **kw): pass

    bot.sent.clear()
    c = CB(f"nsd:{ids[0]}:n", 3)
    await AW.new_student_answer(c, bot)
    assert "ketdi" in c.message.t and {m[0] for m in bot.sent} == {1, 2}
    bad = CB(f"nsd:{ids[0]}:y", 999)
    await AW.new_student_answer(bad, bot)
    assert bad.message.t is None                                                # begona odam javob bera olmaydi
