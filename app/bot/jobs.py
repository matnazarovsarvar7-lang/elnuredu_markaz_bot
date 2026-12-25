"""Avtomatik vazifalar: qarz eslatmalari, davomat eslatmasi, rahbarga kechki hisobot."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.bot.style import xabar, fam_kb
from app.bot.notify import send
from app.config import settings
from app.db.models import Attendance, Group, Lesson, Payment, Staff
from app.db.session import Session
from app.logic.calendar import is_lesson_day
from app.logic.money import reminder_day
from app import services as S
from app import payroll as PR

TZ = ZoneInfo(settings.timezone)


def now() -> datetime:
    return datetime.now(TZ)


async def debt_reminders(bot: Bot) -> None:
    """Bitta o'quvchiga bitta eslatma — barcha guruhlari bo'yicha umumiy qarz bilan."""
    t = now().date()
    if not reminder_day(t.day):
        return
    from app.bot.golive import is_test
    async with Session() as s:
        if await is_test(s):        # sinov to'lovlari haqiqiy emas — ota-onalarga qarz eslatmasi ketmasin
            return
    async with Session() as s:
        jobs = []
        for sd in await S.student_debtors(s, t.year, t.month):
            parts = [p for p in sd.parts if p.enrollment.discount_kind not in ("ijtimoiy", "qarindosh")]
            if not parts:
                continue
            lines = "\n".join(f"• {p.enrollment.group.name}: {S.fmt_som(p.debt)}" for p in parts)
            total = sum(p.debt for p in parts)
            for tg in await S.parent_tg_ids(s, sd.student.id):
                jobs.append((tg, xabar("🔔", f"To'lov eslatmasi · {t:%m.%Y}", sd.student.full_name, f"To'lanmagan: {S.fmt_som(total)}", [lines],
                                      "To'lov qilgan bo'lsangiz, chekni botga yuboring.")))
    for tg, text in jobs:
        await send(bot, tg, text, reply_markup=fam_kb("pay", "💳 Kabinetda ko'rish"))


async def attendance_watch(bot: Bot) -> None:
    """Dars tugaganidan 1 soat o'tib davomat olinmagan bo'lsa — mas'ulga eslatma (bir marta)."""
    n = now()
    t = n.date()
    async with Session() as s:
        groups = (await s.execute(select(Group).where(Group.active, Group.end_time.is_not(None))
                                  .options(selectinload(Group.teacher)))).scalars().all()
        todo = []
        for g in groups:
            if not is_lesson_day(t, g.days):
                continue
            end = datetime.combine(t, g.end_time, TZ)
            if not (end + timedelta(hours=1) <= n < end + timedelta(hours=1, minutes=10)):
                continue
            les = (await s.execute(select(Lesson).where(Lesson.group_id == g.id, Lesson.date == t))).scalar_one_or_none()
            if les and (les.confirmed_at or les.cancelled):
                continue
            resp_id = g.assistant_id if (g.delegated or {}).get("attendance") and g.assistant_id else g.teacher_id
            if await S.group_paused(s, g.id, t):
                continue
            resp = await s.get(Staff, resp_id) if resp_id else None
            from app.bot.exams import on_leave
            if resp and await on_leave(s, resp.id, t):
                continue
            if resp and resp.tg_id:
                todo.append((resp.tg_id, g.name))
    for tg, name in todo:
        await send(bot, tg, f"⏰ «{name}» darsi tugaganiga 1 soat bo'ldi, davomat hali olinmagan. "
                            "«📋 Bugungi darslar» orqali hoziroq kiriting.")


async def evening_report(bot: Bot) -> None:
    t = now().date()
    async with Session() as s:
        cash = (await s.execute(select(func.coalesce(func.sum(Payment.amount), 0)).where(
            Payment.paid_date == t, Payment.status == "tasdiq", Payment.method == "naqd"))).scalar()
        card = (await s.execute(select(func.coalesce(func.sum(Payment.amount), 0)).where(
            Payment.paid_date == t, Payment.status == "tasdiq", Payment.method == "karta"))).scalar()
        pending = len(await S.pending_payments(s))
        les = (await s.execute(select(Lesson).where(Lesson.date == t))).scalars().all()
        absent = (await s.execute(select(func.count(Attendance.id)).join(Lesson).where(
            Lesson.date == t, Attendance.mark == "y"))).scalar()
        groups_today = S.todays_groups(list((await s.execute(select(Group).where(Group.active))).scalars()), t)
        missing = len(groups_today) - sum(1 for l in les if l.confirmed_at)
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
        from app.bot.homework import missing_today
        no_hw = await missing_today(s, t)
        from app.bot.cash import early_lessons, expected_cash
        from app.db.models import CashClose
        early = await early_lessons(s, t)
        from app.bot.cash import auto_close
        await auto_close(s, t)
        cl = (await s.execute(select(CashClose).where(CashClose.date == t).order_by(CashClose.id.desc()))).scalars().first()
        exp_cash = await expected_cash(s)
        from app.bot.vault import boss_balance, card_balance, petty_balance
        bb, pb, cbal = await boss_balance(s), await petty_balance(s), await card_balance(s)
        from app.db.models import Expense
        day0 = datetime.combine(t, datetime.min.time()) - timedelta(hours=5)
        spent_today = int((await s.execute(select(func.coalesce(func.sum(Expense.amount), 0)).where(
            Expense.source == "kichik", Expense.status == "tasdiq", Expense.created_at >= day0))).scalar() or 0)
        from app.db.models import CashHandover
        pend = (await s.execute(select(CashHandover).where(CashHandover.status == "kutilmoqda",
                                                           CashHandover.to_kind == "rahbar"))).scalars().all()
        from app.bot.golive import is_test
        test = await is_test(s)
        from app.bot.reports import payers_block
        payers = await payers_block(s, t, limit=80)
    text = (f"🌙 <b>Kunlik hisobot · {t:%d.%m.%Y}</b>\n"
            f"Tushum: naqd {S.fmt_som(cash)}, karta {S.fmt_som(card)}\n"
            f"Tasdiq kutayotgan to'lovlar: {pending}\n"
            f"Darslar: {len(groups_today)}, davomat olinmagan: {max(0, missing)}\n"
            f"Darsga kelmaganlar: {absent}\n"
            f"Uy vazifasi berilmagan: {len(no_hw)}" + (f" ({', '.join(no_hw)})" if no_hw else " ✅")
            + (f"\nErta tugagan darslar: {'; '.join(early)}" if early else "")
            )
    # pul holati — har bir pul o'z qatorida, aralashmaydi
    close_txt = ("✅ hammasi topshirildi" if cl and cl.decision == "avto" else
                 {"mos": "✅ yopildi, mos", "farq": "⚠️ yopildi, farq bor", "boshlang": "▫️ boshlandi"}
                 .get(cl.status, "") if cl else "❌ hali yopilmadi")
    text += ("\n\n💼 <b>Pul holati</b>"
             f"\n📥 <b>Moliyada — o'quvchilar puli:</b> {S.fmt_som(exp_cash or 0)}"
             + ("  <i>(sizga topshiriladi)</i>" if exp_cash else "")
             + f"\n      kassa: {close_txt}"
             + (f"\n💳 <b>Moliyada — xarajat puli:</b> {S.fmt_som(pb)}  <i>(alohida konvert)</i>"
                + (f"\n      bugun xarajat: {S.fmt_som(spent_today)}" if spent_today else "") if pb is not None else "")
             + (f"\n👤 <b>Qo'lingizda (naqd):</b> {S.fmt_som(bb)}" if bb is not None else "")
             + (f"\n🏦 <b>Kartada:</b> {S.fmt_som(cbal)}" if cbal is not None else ""))
    if test:
        text = "🧪 <i>Sinov rejimi — summalar haqiqiy emas</i>\n" + text
    text += "\n\n" + payers
    parts = []
    while len(text) > 3900:
        cut = text.rfind("\n", 0, 3900)
        parts.append(text[:cut])
        text = text[cut:].lstrip("\n")
    parts.append(text)
    kb = None
    if pend:                    # topshirilgan pulni shu yerning o'zida qabul qilish
        from aiogram.types import InlineKeyboardButton as IB, InlineKeyboardMarkup as IM
        parts[-1] += "\n\n💼 <b>Sizga topshirilgan, tasdiqlanmagan:</b>"
        kb = IM(inline_keyboard=[[IB(text=f"✅ Qabul qildim — {S.fmt_som(h.amount)}", callback_data=f"hoy:{h.id}"),
                                  IB(text="✏️", callback_data=f"hos:{h.id}"),
                                  IB(text="❌", callback_data=f"hon:{h.id}")] for h in pend[:5]])
    for b in bosses:
        for i, part in enumerate(parts):
            await send(bot, b, part, reply_markup=kb if i == len(parts) - 1 else None)


def setup(bot: Bot) -> AsyncIOScheduler:
    sch = AsyncIOScheduler(timezone=TZ)
    sch.add_job(debt_reminders, "cron", hour=10, minute=0, args=[bot])
    sch.add_job(attendance_watch, "cron", minute="*/10", args=[bot])
    from app.bot import attwatch
    attwatch.register(sch, bot)
    from app.bot import outcome
    outcome.register(sch, bot)
    from app import test_online
    test_online.register(sch, bot)
    from app.bot.lesson_nudge import lesson_nudge_job
    sch.add_job(lesson_nudge_job, "cron", minute="*/5", args=[bot])
    sch.add_job(evening_report, "cron", hour=21, minute=0, args=[bot])
    from app.bot.homework import homework_watch, tomorrow_reminder
    sch.add_job(homework_watch, "cron", minute="*/10", args=[bot])
    sch.add_job(tomorrow_reminder, "cron", hour=18, minute=0, args=[bot])
    from app.bot.exams import weekly_plan_job, exam_reminder_job, missed_job
    sch.add_job(weekly_plan_job, "cron", day_of_week="sun", hour=19, minute=0, args=[bot])
    sch.add_job(exam_reminder_job, "cron", hour=18, minute=5, args=[bot])
    sch.add_job(missed_job, "cron", day_of_week="sat", hour=20, minute=30, args=[bot])
    from app.bot.status import risk_job
    sch.add_job(risk_job, "cron", hour=20, minute=40, args=[bot])
    from app.bot.cash import social_job, close_reminder
    sch.add_job(social_job, "cron", hour=7, minute=0, args=[bot])
    sch.add_job(close_reminder, "cron", hour=19, minute=30, args=[bot])
    from app.bot.salary import payroll_job, negative_notice
    from app.bot.finance import petty_reminder, printer_reminder
    sch.add_job(payroll_job, "cron", minute=1, args=[bot])
    from app.bot.prepay import prepay_job
    sch.add_job(prepay_job, "cron", hour=10, minute=5, args=[bot])
    sch.add_job(negative_notice, "cron", day=25, hour=10, minute=15, args=[bot])
    sch.add_job(petty_reminder, "cron", day=1, hour=9, minute=0, args=[bot])
    from app.bot.funds import distribution_job, month_end_reminders
    sch.add_job(distribution_job, "cron", minute=12, args=[bot])
    sch.add_job(month_end_reminders, "cron", day="last", hour=18, minute=0, args=[bot, "moliya"])
    from app.bot.stock import month_end_count, month_report
    sch.add_job(month_end_count, "cron", day_of_week="sat", hour=16, minute=0, args=[bot])
    sch.add_job(month_end_count, "cron", day="last", hour=17, minute=0, args=[bot])
    sch.add_job(month_report, "cron", day=1, hour=9, minute=25, args=[bot])
    from app.bot.money_digest import weekly_money_job
    sch.add_job(weekly_money_job, "cron", day_of_week="mon", hour=8, minute=20, args=[bot])
    from app.bot.rating import weekly as rating_weekly, month_stars
    sch.add_job(rating_weekly, "cron", day_of_week="sun", hour=18, minute=7, args=[bot])
    sch.add_job(month_stars, "cron", day=1, hour=10, minute=3, args=[bot])
    from app.bot.murojaat import reminder as mj_reminder
    sch.add_job(mj_reminder, "cron", hour=10, minute=4, args=[bot])
    from app.bot.certs import exam_job as cert_exam_job, month_job as cert_month_job
    sch.add_job(cert_exam_job, "cron", minute=17, args=[bot])
    sch.add_job(cert_month_job, "cron", day=3, hour=10, minute=20, args=[bot])
    from app.bot.prints import daily_summary as print_summary
    sch.add_job(print_summary, "cron", hour=19, minute=12, args=[bot])
    sch.add_job(month_end_reminders, "cron", day="last", hour=21, minute=30, args=[bot, "rahbar"])
    sch.add_job(printer_reminder, "cron", day_of_week="mon", hour=10, minute=5, args=[bot])
    sch.add_job(late_penalties, "cron", hour=20, minute=5, args=[bot])
    from app.bot.achieve import alumni_job
    sch.add_job(alumni_job, "cron", month=8, day=5, hour=10, minute=0, args=[bot])
    from app.bot.nur import refund_job
    sch.add_job(refund_job, "cron", hour=3, minute=40, args=[bot])
    from app.bot.revise import revise_job
    sch.add_job(revise_job, "cron", hour=17, minute=20, args=[bot])
    from app.bot.wish import wish_job
    sch.add_job(wish_job, "cron", hour=11, minute=10, args=[bot])
    from app.bot.extra import makeup_job, survey_job, weekly_report, stock_reminder
    sch.add_job(makeup_job, "cron", hour=21, minute=10, args=[bot])
    sch.add_job(survey_job, "cron", day=20, hour=11, minute=0, args=[bot])
    sch.add_job(weekly_report, "cron", day_of_week="sat", hour=18, minute=0, args=[bot])
    sch.add_job(stock_reminder, "cron", hour=17, minute=0, args=[bot])
    from app.bot.manage import recurring_job, tasks_job
    sch.add_job(recurring_job, "cron", hour=8, minute=30, args=[bot])
    sch.add_job(tasks_job, "cron", hour=9, minute=0, args=[bot])
    from app.bot.coach import morning_job as coach_morning, evening_job as coach_evening
    sch.add_job(coach_morning, "cron", hour=8, minute=45, args=[bot])
    sch.add_job(coach_evening, "cron", hour=20, minute=40, args=[bot])
    from app.bot.online import tick as online_tick
    sch.add_job(online_tick, "interval", minutes=2, args=[bot], max_instances=1, coalesce=True)
    sch.start()
    return sch


async def late_penalties(bot: Bot) -> None:
    """20:05 — bugun davomat yoki uy vazifasi o'z vaqtida kiritilmagan bo'lsa mas'ulga −1 ball (ruxsatda emas)."""
    from app.bot.exams import on_leave
    from app.bot.homework import responsible_id
    t = now().date()
    msgs = []
    async with Session() as s:
        for g in (await s.execute(select(Group).where(Group.active))).scalars():
            if not is_lesson_day(t, g.days) or await S.group_paused(s, g.id, t):
                continue
            les = (await s.execute(select(Lesson).where(Lesson.group_id == g.id, Lesson.date == t))).scalar_one_or_none()
            if les and les.cancelled:
                continue
            checks = [("attendance", not (les and les.confirmed_at), "Davomat o'z vaqtida olinmadi"),
                      ("homework", not (les and les.homework_at), "Uy vazifasi o'z vaqtida berilmadi")]
            for job, missing, why in checks:
                if not missing:
                    continue
                sid = responsible_id(g, job)
                st = await s.get(Staff, sid) if sid else None
                if not st or await on_leave(s, st.id, t):
                    continue
                role = "yordamchi" if sid == g.assistant_id and sid != g.teacher_id else "oqituvchi"
                pr = PR.penalty_row(st.id, -1, role, t, f"{why}: {g.name} {t:%d.%m}")
                if pr:
                    s.add(pr)
                if st.tg_id:
                    msgs.append((st.tg_id, f"⚠️ {why} («{g.name}»): −1 ball." if pr else
                                 f"⚠️ {why} («{g.name}»). {PR.PENALTY_FREE_UNTIL:%d.%m} gacha jarima ball yo'q, lekin vaqtida bajaring."))
        await s.commit()
    for tg, text in msgs:
        await send(bot, tg, text)
