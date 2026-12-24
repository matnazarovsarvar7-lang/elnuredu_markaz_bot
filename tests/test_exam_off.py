"""2026-12-21 haftasi: offline nazoratlar bekor, jarima yo'q, onlayn qoladi, xabar faqat rahbar tugmasi bilan."""
from datetime import date, datetime
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import select

from app import payroll as PR
from app.bot import coach as CO, exam_off as XO, exams as EX
from app.db.models import Enrollment, Exam, Group, Staff, StaffPoint, Student, Test
from tests.test_holidays import Bot, env  # noqa: F401

MON = date(2026, 12, 21)


@pytest.fixture
async def week(env, monkeypatch):  # noqa: F811
    sess, ids = env
    clock = {"t": datetime(2026, 12, 24, 13)}
    monkeypatch.setattr(EX, "now", lambda: clock["t"])
    async with sess() as s:
        stu = await s.get(Student, (await s.get(Enrollment, ids["e"])).student_id)
        stu.tg_id = 77
        mk = lambda d, st="reja": Exam(group_id=ids["g"], date=date(2026, 12, d), week=MON, status=st, conductor_id=ids["tea"])
        ex = {"past": mk(22), "done": mk(23, "otdi"), "fri": mk(25), "onl": mk(26), "missed": mk(21, "otkazilmadi")}
        s.add_all(ex.values()); await s.flush()
        s.add(Test(group_id=ids["g"], exam_id=ex["onl"].id, topic="x", status="tasdiq", meta={"mode": "online"}))
        s.add(Test(group_id=ids["g"], exam_id=ex["fri"].id, topic="x", status="tasdiq", meta={"mode": "qogoz", "want": "online"}))
        s.add_all([StaffPoint(staff_id=ids["tea"], points=-2, role="oqituvchi", date=date(2026, 12, d), reason=r) for d, r in
                   [(26, "Nazorat o'tkazilmadi: 9-sinf 21.12"), (19, "Nazorat o'tkazilmadi: 9-sinf 15.12"),
                    (22, "Davomat o'z vaqtida olinmadi: 9-sinf")]])
        await s.commit()
        e = {k: v.id for k, v in ex.items()}
    return sess, ids, e, clock


async def _st(sess, e):
    async with sess() as s:
        return {k: (await s.get(Exam, i)).status for k, i in e.items()}


class CB:
    def __init__(self, tg):
        self.from_user, self.alerts, self.message = NS(id=tg), [], NS(answer=self._m)
    async def _m(self, t, **kw): self.done = t
    async def answer(self, t=None, **kw): self.alerts.append(t)


async def test_week_cancelled_once_and_notify_by_button(week):
    sess, ids, e, clock = week
    bot = Bot()
    assert await XO.apply_exam_off(bot)
    assert await _st(sess, e) == {"past": "bekor", "done": "otdi", "fri": "bekor", "onl": "reja", "missed": "bekor"}
    async with sess() as s:
        left = {(p.date.day) for p in (await s.execute(select(StaffPoint))).scalars()}
        other = (await s.execute(select(Exam).where(Exam.week != MON))).scalars().all()
    assert left == {19, 22}                                            # boshqa jarimalarga tegilmaydi
    assert all(x.status == "reja" for x in other)
    assert [c for c, _ in bot.sent] == [32]                            # faqat rahbarga
    assert not await XO.apply_exam_off(bot) and len(bot.sent) == 1
    c = CB(34); await XO.exo_send(c, bot); assert len(bot.sent) == 1   # ustoz bosa olmaydi
    await XO.exo_send(CB(32), bot)
    got = bot.sent[1:]
    assert {x for x, _ in got} == {77, 34} and all("25.12" in t for _, t in got)      # o'tib ketgan kun haqida xabar yo'q
    n = len(bot.sent)
    await XO.exo_send(CB(32), bot); assert len(bot.sent) == n          # ikkinchi marta yubormaydi


async def test_no_penalty_on_saturday_and_coach(week):
    sess, ids, e, clock = week
    await XO.apply_exam_off(None)
    clock["t"] = datetime(2026, 12, 26, 20, 30)
    async with sess() as s:
        before = len((await s.execute(select(StaffPoint))).scalars().all())
    bot = Bot()
    await EX.missed_job(bot)
    assert bot.sent == [] and (await _st(sess, e))["onl"] == "bekor"
    async with sess() as s:
        assert len((await s.execute(select(StaffPoint))).scalars().all()) == before
        gs = list((await s.execute(select(Group))).scalars())
        tea = await s.get(Staff, ids["tea"])
        c = await CO.load(s, date(2026, 12, 25), gs)
        assert c.exams and "exam" not in {i.key for i in CO.items_for(tea, c)}
        assert not any("nazorat" in x for x in CO.report_for(tea, c)[2])
    _, kb = await EX.exam_card(e["past"])                              # aslida o'tkazilgan bo'lsa natija kiritiladi
    assert any(b.callback_data == f"exr:{e['past']}" for r in kb.inline_keyboard for b in r)


async def test_other_week_still_penalized_and_no_replan(week):
    sess, ids, e, clock = week
    assert await EX.plan_week(MON) == 0
    clock["t"] = datetime(2027, 1, 9, 20, 30)
    await EX.missed_job(Bot())
    async with sess() as s:
        assert any(p.date == date(2027, 1, 9) and p.points == -2 for p in (await s.execute(select(StaffPoint))).scalars())
        assert PR.penalty_row(ids["tea"], -1, "oqituvchi", date(2026, 12, 25), "x") is not None     # boshqa jarimalar ishlaydi
