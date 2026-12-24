"""Bir hafta offline nazoratlar bekor (2026-12-21 … 12-27, sovuq ob-havo) — rahbar qarori, bir martalik.

  • «reja»dagi offline nazoratlar «bekor» bo'ladi; onlayn testli nazorat qoladi;
  • shu hafta nazorati uchun hech kimga jarima ball yozilmaydi (`exams.missed_job`), kunlik natija foizi tushmaydi (`coach`);
  • yozib bo'lingan −2 ballar o'chiriladi;
  • nazorat aslida o'tkazilgan bo'lsa, natijasini baribir kiritish mumkin (`exams.exam_card`).
Bekor qilish bot ishga tushganda o'zi bajariladi. Ota-ona va xodimlarga xabar — faqat rahbar tugmasi bilan (`exo:send`).
"""
from __future__ import annotations

from datetime import date, timedelta

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM
from sqlalchemy import select

from app import services as S
from app.bot import exams as EX
from app.bot.notify import send
from app.db.models import Exam, Group, Setting, Staff, StaffPoint, Test
from app.db.session import Session

router = Router()
WEEK = date(2026, 12, 21)
APPLY_UNTIL = date(2026, 12, 31)
KEY = "exam_off_2026-12-21"
NOTE = "Sovuq ob-havo sababli bekor qilindi"


def today() -> date:
    return EX.now().date()


def is_online(t: Test) -> bool:
    m = t.meta or {}
    return t.status not in ("bekor", "rad") and (m.get("mode") or m.get("want")) == "online"


async def apply_exam_off(bot: Bot | None) -> bool:
    """Bir marta: nazoratlarni bekor qiladi, yozilgan jarimalarni o'chiradi, rahbarga hisobot va xabar tugmasi."""
    t = today()
    if not WEEK <= t <= APPLY_UNTIL:
        return False
    async with Session() as s:
        if await s.get(Setting, KEY):
            return False
        rows = (await s.execute(select(Exam, Group).join(Group, Group.id == Exam.group_id).where(
            Exam.week == WEEK, Exam.status.in_(["reja", "otkazilmadi"])).order_by(Exam.date))).all()
        off, online = [], []
        for ex, g in rows:
            if ex.status == "reja" and any(is_online(x) for x in (await s.execute(
                    select(Test).where(Test.exam_id == ex.id))).scalars()):
                online.append((ex, g))
                continue
            ex.status, ex.moved_note = "bekor", NOTE
            off.append((ex, g))
        pts = (await s.execute(select(StaffPoint).where(
            StaffPoint.date >= WEEK, StaffPoint.date <= WEEK + timedelta(days=6), StaffPoint.points < 0,
            StaffPoint.reason.startswith("Nazorat o'tkazilmadi:", autoescape=True)))).scalars().all()
        for p in pts:
            await s.delete(p)
        soon = [ex.id for ex, g in off if ex.date >= t and g.active]
        s.add(Setting(key=KEY, value={"notify": soon, "sent": False}))
        await S.audit(s, None, "nazorat_hafta_bekor", week=WEEK.isoformat(), exams=len(off),
                      removed_points=[{"staff": p.staff_id, "points": p.points, "reason": p.reason} for p in pts])
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
        await s.commit()
    lines = [f"• {g.name} · {EX.fmt_day(ex.date)}" for ex, g in off]
    text = (f"❄️ <b>Bu hafta ({WEEK:%d.%m}–{WEEK + timedelta(days=6):%d.%m}) offline nazoratlar bekor: {len(off)} ta</b>\n"
            + "\n".join(lines[:40]) + (f"\n…yana {len(lines) - 40} ta" if len(lines) > 40 else "")
            + "\n\nShu hafta nazorati uchun hech kimga jarima ball yozilmaydi."
            + (f"\nYozilgan {len(pts)} ta jarima o'chirildi." if pts else "")
            + (f"\n🌐 Onlayn nazoratlar qoldi: {', '.join(g.name for _, g in online)}." if online else ""))
    kb = None
    if soon:
        text += (f"\n\nOta-ona va xodimlarga hali xabar yuborilmadi. Oldinda turgan {len(soon)} ta nazorat haqida "
                 "xabar berish uchun tugmani bosing:")
        kb = IM(inline_keyboard=[[IB(text="📣 Ota-ona va ustozlarga xabar", callback_data="exo:send")]])
    if bot:
        for x in bosses:
            await send(bot, x, text, reply_markup=kb)
    return True


@router.callback_query(F.data == "exo:send")
async def exo_send(c: CallbackQuery, bot: Bot) -> None:
    t = today()
    async with Session() as s:
        st = (await S.who_by_tg(s, c.from_user.id)).staff
        if not st or st.current_role != "rahbar":
            await c.answer("Faqat rahbar.", show_alert=True)
            return
        row = await s.get(Setting, KEY, with_for_update=True)
        if not row or row.value.get("sent"):
            await c.answer("Xabar allaqachon yuborilgan.", show_alert=True)
            return
        msgs: list[tuple[int, str]] = []
        for eid in row.value.get("notify", []):
            ex = await s.get(Exam, eid)
            if not ex or ex.status != "bekor" or ex.date < t:       # o'tib ketgan yoki baribir o'tkazilgan — xabar kerak emas
                continue
            g = await s.get(Group, ex.group_id)
            txt = f"❄️ «{g.name}» guruhida {ex.date:%d.%m} dagi nazorat sovuq ob-havo sababli bekor qilindi."
            msgs += [(x, txt) for x in await EX._family_targets(s, g, ex.date)]
            for sid in {ex.conductor_id, g.teacher_id} - {None}:
                x = await s.get(Staff, sid)
                if x and x.tg_id:
                    msgs.append((x.tg_id, txt + " Jarima ball yozilmaydi."))
        if not msgs:
            await c.answer("Xabar beriladigan nazorat qolmadi.", show_alert=True)
            return
        row.value = {**row.value, "sent": True}
        await S.audit(s, st, "nazorat_hafta_bekor_xabar", n=len(msgs))
        await s.commit()
    await c.answer("Yuborilmoqda…")
    for x, txt in dict.fromkeys(msgs):
        await send(bot, x, txt)
    await c.message.answer(f"✅ Xabar yuborildi: {len(dict.fromkeys(msgs))} ta.")
