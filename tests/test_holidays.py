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


async def test_survey_toggle_and_reply(env, monkeypatch):
    sess, ids = env
    from types import SimpleNamespace as NS
    from app.bot import extra as X
    from app.db.models import Parent, StudentParent, SurveyAnswer, Setting
    async with sess() as s:
        e = await s.get(Enrollment, ids["e"])
        par = Parent(full_name="Ota", phone="+998900001111", tg_id=77)
        s.add(par); await s.flush()
        s.add(StudentParent(student_id=e.student_id, parent_id=par.id))
        row = SurveyAnswer(month="2026-12", student_id=e.student_id, group_id=ids["g"], teacher_id=ids["tea"], score=2,
                           comment="Insof")
        s.add(row); await s.commit(); rid = row.id
        assert await X.survey_enabled(s)
        s.add(Setting(key=X.SURVEY_KEY, value={"on": False})); await s.commit()
        assert not await X.survey_enabled(s)
    bot = Bot()
    await X.survey_job(bot)
    assert not bot.sent                                                              # o'chirilgan — yuborilmaydi

    class St:
        def __init__(self): self.d, self.st = {}, None
        async def set_state(self, x): self.st = x
        async def update_data(self, **kw): self.d.update(kw)
        async def get_data(self): return self.d
        async def clear(self): self.st = None

    class Msg:
        def __init__(self, tg, text=""): self.from_user, self.text, self.out = NS(id=tg), text, []
        async def answer(self, t, **kw): self.out.append(t)

    class CB:
        def __init__(self, data, tg): self.data, self.from_user, self.message, self.alerts = data, NS(id=tg), Msg(tg), []
        async def answer(self, t=None, **kw): self.alerts.append(t)

    st = St()
    c = CB(f"svr:{rid}", 34)
    await X.survey_reply_start(c, st)
    assert c.alerts == ["Faqat rahbar."] and st.st is None                           # o'qituvchi javob yozolmaydi
    await X.survey_reply_start(CB(f"svr:{rid}", 32), st)
    m = Msg(32, "Assalomu alaykum, ustoz bilan gaplashdim.")
    await X.survey_reply_send(m, st, bot)
    assert any(t == 77 and "ustoz bilan gaplashdim" in x for t, x in bot.sent) and "yuborildi" in m.out[0]
    bot.sent.clear()
    st2 = St()
    await X.survey_parent_start(CB(f"svp:{rid}", 999), st2)
    assert st2.st is None                                                            # begona javob yozolmaydi
    await X.survey_parent_start(CB(f"svp:{rid}", 77), st2)
    await X.survey_parent_send(Msg(77, "Rahmat"), st2, bot)
    assert any(t == 32 and "Rahmat" in x for t, x in bot.sent)


async def test_full_attendance_month(env):
    sess, ids = env
    from app.bot.att_full import full_attendance, render
    from app.db.models import Attendance, Lesson
    async with sess() as s:
        e1 = await s.get(Enrollment, ids["e"])
        st2 = Student(full_name="Bobur Karimov"); s.add(st2); await s.flush()
        e2 = Enrollment(student_id=st2.id, group_id=ids["g"], join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1))
        s.add(e2); await s.flush()
        for i, d in enumerate((date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3))):
            les = Lesson(group_id=ids["g"], date=d); s.add(les); await s.flush()
            s.add(Attendance(lesson_id=les.id, enrollment_id=e1.id, mark="l" if i == 0 else "k"))
            s.add(Attendance(lesson_id=les.id, enrollment_id=e2.id, mark="y" if i == 1 else "k"))
        await s.commit()
        d = await full_attendance(s, 2026, 12)
        assert d["total"] == 1 and d["checked"] == 2 and d["strict"] == 0
        (g, rows), = d["groups"]
        assert rows == [{"name": "Ali Valiyev", "n": 3, "late": 1}]
        assert "Ali Valiyev" in render(d, 2026, 12) and "Bobur" not in render(d, 2026, 12)
        assert (await full_attendance(s, 2026, 11))["total"] == 0


async def test_points_window_with_payday(monkeypatch):
    monkeypatch.setattr(PR, "_PAYDAY", [("2026-12", 28)])
    assert PR.points_cut("2026-12") == date(2026, 12, 26)
    assert PR.points_window("2026-12") == (date(2026, 12, 1), date(2026, 12, 25))     # noyabr — eski tartib
    assert PR.points_window("2027-01") == (date(2026, 12, 26), date(2027, 1, 25))     # 26-dekabrdan — yanvarga
    monkeypatch.setattr(PR, "_PAYDAY", [])
    assert PR.points_window("2026-12") == (date(2026, 12, 1), date(2026, 12, 31))


async def test_frozen_decisions_and_points_confirm(env, monkeypatch):
    sess, ids = env
    from types import SimpleNamespace as NS
    from sqlalchemy.orm import selectinload
    from app.bot import prepay as PP
    from app.db.models import Freeze, Setting
    async with sess() as s:
        s.add(Freeze(enrollment_id=ids["e"], start=date(2026, 12, 19), end=date(2026, 12, 21), reason="3 dars kelmadi",
                     recalc="kutilmoqda"))
        await s.commit()
        items = await PP.frozen_in_month(s, 2026, 12)
        assert [e.id for e, _ in items] == [ids["e"]]
        assert not await PP.frozen_in_month(s, 2026, 11)

    async def status():
        async with sess() as s:
            e = (await s.execute(select(Enrollment).where(Enrollment.id == ids["e"]).options(
                selectinload(Enrollment.group), selectinload(Enrollment.student)))).scalar_one()
            return await S.month_status(s, e, 2026, 12)
    base = await status()

    class Msg:
        def __init__(self): self.html_text, self.edited = "", None
        async def edit_text(self, t, **kw): self.edited = t
        async def answer(self, t, **kw): pass

    class CB:
        def __init__(self, data, tg): self.data, self.from_user, self.message, self.alerts = data, NS(id=tg), Msg(), []
        async def answer(self, t=None, **kw): self.alerts.append(t)

    c = CB(f"fzd:{ids['e']}:2026-12:z", 34)
    await PP.decide(c)
    assert c.alerts == ["Faqat moliya va rahbar."]
    await PP.decide(CB(f"fzd:{ids['e']}:2026-12:z", 32))
    z = await status()
    assert z.payable == 0 and z.forgiven and z.state[0] == "free"
    await PP.decide(CB(f"fzd:{ids['e']}:2026-12:f", 32))
    f = await status()
    assert f.payable >= base.payable and not f.forgiven
    await PP.decide(CB(f"fzd:{ids['e']}:2026-12:a", 32))
    a = await status()
    assert a.by_att is not None
    await PP.decide(CB(f"fzd:{ids['e']}:2026-12:u", 32))
    assert (await status()).payable == base.payable
    # xodim ballari: faqat o'zi tasdiqlaydi
    c = CB(f"pok:{ids['tea']}:2026-12", 32)
    await PP.points_ok(c)
    assert c.alerts == ["Bu sizning ballaringiz emas."]
    await PP.points_ok(CB(f"pok:{ids['tea']}:2026-12", 34))
    async with sess() as s:
        assert await s.get(Setting, f"ptsok_{ids['tea']}_2026-12")
        assert await PP.confirmed_count(s, "2026-12") == (1, 1)
    bot = Bot()
    monkeypatch.setattr(PR, "_PAYDAY", [("2026-12", 28)])
    assert await PP.send_points(bot, "2026-12") == 1
    assert any(t == 34 and "ballaringiz" in x and "26.12" in x for t, x in bot.sent)


async def test_absent_note_goes_to_right_student(env):
    sess, ids = env
    from types import SimpleNamespace as NS
    from app.bot import handlers as HD
    from app.db.models import Attendance, Lesson
    async with sess() as s:
        st2 = Student(full_name="Bobur Karimov"); s.add(st2); await s.flush()
        e2 = Enrollment(student_id=st2.id, group_id=ids["g"], join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1))
        s.add(e2); await s.flush()
        les = Lesson(group_id=ids["g"], date=date(2026, 12, 21)); s.add(les); await s.flush()
        a1 = Attendance(lesson_id=les.id, enrollment_id=ids["e"], mark="y")
        a2 = Attendance(lesson_id=les.id, enrollment_id=e2.id, mark="y")
        s.add_all([a1, a2]); await s.commit()
        aid1, aid2 = a1.id, a2.id

    class St:
        def __init__(self): self.d, self.st = {}, None
        async def set_state(self, x): self.st = x
        async def update_data(self, **kw): self.d.update(kw)
        async def get_data(self): return dict(self.d)
        async def clear(self): self.d, self.st = {}, None

    mid = iter(range(100, 200))

    class Msg:
        def __init__(self, tg=32, text="", reply=None, message_id=None):
            self.from_user, self.text, self.reply_to_message, self.out = NS(id=tg), text, reply, []
            self.message_id = message_id or next(mid)
        async def answer(self, t, **kw):
            self.out.append(t)
            return NS(message_id=next(mid), text=t)

    class CB:
        def __init__(self, data, card): self.data, self.message, self.from_user = data, card, NS(id=32)
        async def answer(self, *a, **kw): pass

    st = St()
    card1, card2 = Msg(message_id=1), Msg(message_id=2)
    await HD.absent_note_ask(CB(f"abn:{aid1}", card1), st)
    p1 = st.d["ab_links"]
    prompt1 = next(int(k) for k, v in p1.items() if v == aid1 and int(k) != 1)
    await HD.absent_note_ask(CB(f"abn:{aid2}", card2), st)          # ikkinchi karta ham ochildi
    assert "Ali Valiyev" in card1.out[0] and "Bobur" in card2.out[0]
    m = Msg(text="Telefon o'chirilgan", reply=NS(message_id=prompt1))  # birinchisiga «javob» qilib yozildi
    await HD.absent_note_save(m, st)
    async with sess() as s:
        assert (await s.get(Attendance, aid1)).absence_note == "Telefon o'chirilgan"
        assert (await s.get(Attendance, aid2)).absence_note is None
    assert "Ali Valiyev" in m.out[0]
    m2 = Msg(text="Kasal")                                            # reply'siz — qolgan ochiq so'rov (Bobur)
    await HD.absent_note_save(m2, st)
    async with sess() as s:
        assert (await s.get(Attendance, aid2)).absence_note == "Kasal"


# ---------------- 28-dekabr 13:00 va yangi yil ta'tili ----------------
def test_close_at_hour(monkeypatch):
    monkeypatch.setattr(PR, "_PAYDAY", [("2026-12", 28, 13), ("2027-01", 0, None)])
    assert PR.close_moment(2026, 12) == datetime(2026, 12, 28, 13)
    assert PR.close_label(2026, 12) == "28.12 soat 13:00 da"
    assert PR.current_month(datetime(2026, 12, 28, 13, 0)) == "2026-12"
    assert PR.current_month(datetime(2026, 12, 28, 13, 0, 1)) == "2027-01"
    assert PR.close_moment(2027, 1) == datetime(2027, 1, 30, 14)                     # yanvar — oldingi tartib (31 — yakshanba)
    assert PR.points_cut("2026-12") == date(2026, 12, 26)
    assert HB.parse_day_hour("28 13:00") == (28, 13) and HB.parse_day_hour("25") == (25, None)
    assert HB.parse_day_hour("28 13:30") is None and HB.parse_day_hour("5") is None


async def test_payroll_job_closes_right_after_13(env, monkeypatch):
    from app.bot import golive, salary as SAL
    monkeypatch.setattr(HB, "now_local", lambda: datetime(2026, 12, 24, 12))
    await HB.set_payday(32, 28, 13)
    done = []

    async def fake(bot, month): done.append(month)
    async def no(s): return False
    monkeypatch.setattr(SAL, "close_and_report", fake)
    monkeypatch.setattr(golive, "is_test", no)
    monkeypatch.setattr(SAL, "now", lambda: datetime(2026, 12, 28, 12, 1))
    await SAL.payroll_job(None)
    assert done == []
    monkeypatch.setattr(SAL, "now", lambda: datetime(2026, 12, 28, 13, 1))
    await SAL.payroll_job(None)
    assert done == ["2026-12"]


@pytest.mark.parametrize("before,jan", [([], datetime(2027, 1, 30, 14)),
                                        ([{"from": "2026-12", "day": 28}], datetime(2027, 1, 28, 23, 59, 59))])
async def test_apply_dec28_once(env, monkeypatch, before, jan):
    sess, ids = env
    from types import SimpleNamespace as NS
    from app.db.models import Setting
    monkeypatch.setattr(HB, "now_local", lambda: datetime(2026, 12, 24, 12))
    monkeypatch.setattr(HB, "today", lambda: date(2026, 12, 24))
    if before:
        async with sess() as s:
            s.add(Setting(key=PR.PAYDAY_KEY, value={"items": before})); await s.commit()
    bot = Bot()
    assert await HB.apply_dec28(bot)
    assert PR.close_moment(2026, 12) == datetime(2026, 12, 28, 13) and PR.close_moment(2027, 1) == jan
    assert [c for c, _ in bot.sent] == [32] and "1 ta nazorat" in bot.sent[0][1]
    assert not await HB.apply_dec28(bot) and len(bot.sent) == 1                      # faqat bir marta
    async with sess() as s:
        assert not await S.load_holidays(s)                                          # tugma bosilmaguncha tatil yo'q

    class Msg:
        async def edit_text(self, t, **kw): self.t = t
        async def answer(self, t, **kw): self.t = t

    class CB:
        def __init__(self): self.from_user, self.message = NS(id=32), Msg()
        async def answer(self, t=None, **kw): pass
    await HB.hol_ny(CB(), bot)
    async with sess() as s:
        assert await S.group_paused(s, ids["g"], date(2026, 12, 28)) and await S.group_paused(s, ids["g"], date(2027, 1, 3))
        assert not await S.group_paused(s, ids["g"], date(2027, 1, 4))


async def test_holiday_replaces_inner_range(env):
    sess, _ = env
    await HB.add_holiday(None, 32, date(2026, 12, 31), date(2027, 1, 1), "")
    assert not (await HB.add_holiday(None, 32, date(2026, 12, 28), date(2027, 1, 3), "")).get("err")
    async with sess() as s:
        assert len(await S.load_holidays(s)) == 1


async def test_online_test_and_family_notice_in_holiday(env, monkeypatch):
    sess, ids = env
    from app.bot import tests_flow as TF
    from app.db.models import Parent, StudentParent, Test
    async with sess() as s:
        e = await s.get(Enrollment, ids["e"])
        p = Parent(full_name="Ota", phone="+998900001111", tg_id=77); s.add(p); await s.flush()
        s.add(StudentParent(student_id=e.student_id, parent_id=p.id)); await s.commit()
    bot = Bot()
    await HB.add_holiday(bot, 32, date(2026, 12, 28), date(2027, 1, 3), "")
    assert any(c == 77 and "nazorat bekor" in t for c, t in bot.sent)                # ota-onaga ham boradi
    monkeypatch.setattr(TF, "now", lambda: datetime(2026, 12, 29, 10))
    monkeypatch.setattr(TF, "_bg", lambda coro: coro.close())
    r = await TF.request_test(bot, 34, ids["g"], None, None, "Takrorlash mavzusi", 20, [], None, "online")
    assert r.get("tid"), r
    async with sess() as s:
        assert [e.id for e in await TF._paper_roster(s, r["tid"])] == [ids["e"]]
        assert await S.group_roster(s, ids["g"], date(2026, 12, 29)) == []            # davomat so'ralmaydi


async def test_att_pay_skips_holiday_lessons(env, monkeypatch):
    sess, ids = env
    from sqlalchemy.orm import selectinload
    from app.db.models import Attendance, Lesson

    async def st():
        async with sess() as s:
            e = (await s.execute(select(Enrollment).where(Enrollment.id == ids["e"]).options(
                selectinload(Enrollment.group), selectinload(Enrollment.student)))).scalar_one()
            return await S.month_status(s, e, 2026, 12)
    async with sess() as s:
        for d in range(21, 27):
            les = Lesson(group_id=ids["g"], date=date(2026, 12, d)); s.add(les); await s.flush()
            s.add(Attendance(lesson_id=les.id, enrollment_id=ids["e"], mark="k"))
        await S.set_att_pay(s, None, await s.get(Enrollment, ids["e"]), 2026, 12, True)
        await s.commit()
    monkeypatch.setattr(S, "today", lambda: date(2026, 12, 27))
    before = await st()
    await HB.add_holiday(None, 32, date(2026, 12, 28), date(2027, 1, 3), "")
    for d in (date(2026, 12, 27), date(2026, 12, 30), date(2027, 1, 4)):
        monkeypatch.setattr(S, "today", lambda d=d: d)
        assert (await st()).payable == before.payable > 0                             # summa o'zi o'zgarmaydi
    async with sess() as s:
        await S.set_att_pay(s, None, await s.get(Enrollment, ids["e"]), 2026, 12, True); await s.commit()
    x = await st()
    assert x.hol_days == 4 and x.by_att == (6, 23, 0)                                 # qayta bosilsa — tatil darslarisiz


async def test_payment_confirmed_after_close_goes_next_month(env):
    sess, ids = env
    from app.db.models import Payment, Setting
    async with sess() as s:
        s.add(Setting(key=PR.PAYDAY_KEY, value={"items": [{"from": "2026-12", "day": 28, "hour": 13}]}))
        await PR.load_payday(s)
        p = Payment(enrollment_id=ids["e"], month="2026-12", amount=1000, method="karta", status="kutilmoqda",
                    paid_date=date(2026, 12, 28), created_at=datetime(2026, 12, 28, 7, 50))
        s.add(p); await s.flush()
        await S._shift_late_confirm(s, p)
        assert p.created_at == datetime(2026, 12, 28, 7, 50)                          # oy hali yopilmagan
        s.add(Setting(key="closed_2026-12", value={})); await s.flush()
        await S._shift_late_confirm(s, p)
        assert p.created_at != datetime(2026, 12, 28, 7, 50) and p.month == "2026-12"
