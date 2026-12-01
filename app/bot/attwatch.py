"""Davomat nazorati (1-dekabrdan to'lov qoidasi davomatga tayanadi, shuning uchun bo'shliqlar bo'lmasligi kerak).

• 21:00 — bugun davomat olinmagan guruhlar → rahbarga.        • 09:05 — kechagi hali olinmagan → rahbarga va mas'ulga.
• Oyning oxirgi 3 kuni 19:20 — oydagi davomat bo'shliqlari (guruh, kunlar) → rahbarga.
• 20:45 — bugun kelgan, lekin sababi hali aniqlanmagan o'quvchilar ro'yxati → ADMINga (har kelmaganga alohida xabar `notify_absent` darsdan keyin boradi); «to'lov hisoblanmaydi» belgisi bilan.
• Oldindan to'lagan o'quvchi 1 darsga kelib to'xtasa → rahbarga (qaytarish yoki keyingi oyga o'tkazish — qarori rahbarniki).
• 21:20 — yangi o'quvchi 1-darsga keldi → mas'ul o'qituvchiga «davom etadimi?» (nsd:); «o'ylayapti/ketdi» → adminga.
Har xabar bir marta (Setting kaliti bilan)."""
from __future__ import annotations

import logging
from calendar import monthrange
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app import services as S
from app.bot.notify import send
from app.config import settings
from app.db.models import Attendance, Enrollment, Group, Lesson, Setting, Staff, Student
from app.db.session import Session
from app.logic.calendar import is_lesson_day

log = logging.getLogger(__name__)
router = Router()
TZ = ZoneInfo(settings.timezone)
LAUNCH = date(2026, 12, 1)


def now() -> datetime:
    return datetime.now(TZ)


async def _flag(s, key: str) -> bool:
    if await s.get(Setting, key):
        return False
    s.add(Setting(key=key, value={"at": now().strftime("%Y-%m-%d %H:%M")}))
    return True


async def _ids(s, role: str) -> list[int]:
    return [x.tg_id for x in await S.staff_with_role(s, role) if x.tg_id]


async def _chunks(bot: Bot, tgs: list[int], head: str, lines: list[str], kb: IM | None = None) -> None:
    parts, cur = [], head
    for ln in lines:
        if len(cur) + len(ln) + 1 > 3500:
            parts.append(cur)
            cur = ln
        else:
            cur += "\n" + ln
    parts.append(cur)
    for t in tgs:
        for i, p in enumerate(parts):
            await send(bot, t, p, reply_markup=kb if i == len(parts) - 1 else None)


def _resp(g: Group) -> int | None:
    from app.bot.homework import responsible_id
    return responsible_id(g, "attendance")


async def _late_kb(bot: Bot) -> IM | None:
    """Rahbar uchun «davomatni kiritish» tugmasi — Mini App'ning «O'tgan kun davomati» bo'limini ochadi."""
    from aiogram.types import WebAppInfo
    from app.bot.cabinet import _uname
    from app.staff_api import staff_url
    base = staff_url(await _uname(bot))
    if not base:
        return None
    return IM(inline_keyboard=[[IB(text="✍️ Davomatni kiritish", web_app=WebAppInfo(url=base + ("&" if "?" in base else "?") + "late=1"))]])


# ---------- 1. Davomat olinmagan darslar ----------
async def missing_on(s, day: date) -> list[tuple[Group, Staff | None]]:
    """Shu kuni darsi bo'lgan, lekin davomat olinmagan (va bekor/to'xtatilmagan, mas'ul ruxsatda emas) guruhlar."""
    from app.bot.exams import on_leave
    if day < LAUNCH:
        return []
    out = []
    for g in (await s.execute(select(Group).where(Group.active))).scalars():
        if not is_lesson_day(day, g.days) or await S.group_paused(s, g.id, day):
            continue
        if not (await s.execute(select(Enrollment.id).where(Enrollment.group_id == g.id, Enrollment.active).limit(1))).first():
            continue
        les = (await s.execute(select(Lesson).where(Lesson.group_id == g.id, Lesson.date == day))).scalar_one_or_none()
        if les and (les.confirmed_at or les.cancelled):
            continue
        rid = _resp(g)
        if rid and await on_leave(s, rid, day):
            continue
        out.append((g, await s.get(Staff, rid) if rid else None))
    return out


async def evening_missing(bot: Bot) -> None:
    day = now().date()
    async with Session() as s:
        rows = [(g, r) for g, r in await missing_on(s, day) if await _flag(s, f"attesc:ev:{g.id}:{day}")]
        bosses = await _ids(s, "rahbar")
        await s.commit()
    if rows:
        await _chunks(bot, bosses, f"⏰ <b>Bugun ({day:%d.%m}) davomat olinmagan guruhlar</b>",
                      [f"• {g.name} — {r.full_name if r else 'mas’ul yo‘q'}" for g, r in rows]
                      + ["", "O'qituvchi bilan bog'laning; ertaga ertalab yana eslatiladi."])


async def morning_missing(bot: Bot) -> None:
    day = now().date() - timedelta(days=1)
    async with Session() as s:
        rows = [(g, r) for g, r in await missing_on(s, day) if await _flag(s, f"attesc:mo:{g.id}:{day}")]
        bosses = await _ids(s, "rahbar")
        await s.commit()
    for g, r in rows:
        if r and r.tg_id:
            await send(bot, r.tg_id, f"⚠️ «{g.name}» guruhining kechagi ({day:%d.%m}) davomati olinmagan. "
                                     "O'tgan kun davomatini faqat rahbar kiritadi — rahbarga yozing.")
    if rows:
        await _chunks(bot, bosses, f"🔴 <b>Kechagi ({day:%d.%m}) davomat hali olinmagan</b>",
                      [f"• {g.name} — {r.full_name if r else 'mas’ul yo‘q'}" for g, r in rows]
                      + ["", "Davomatni o'qituvchi bilan aniqlab kiriting (o'tgan kunni faqat rahbar kiritadi)."], await _late_kb(bot))


# ---------- 2. Oy oxirida bo'shliqlar ----------
async def month_gaps(s, upto: date) -> dict[str, list[date]]:
    """Joriy oyda (1-dekabrdan) davomat olinmagan darslar: guruh nomi -> kunlar."""
    out: dict[str, list[date]] = {}
    start = max(date(upto.year, upto.month, 1), LAUNCH)
    d = start
    while d <= upto:
        for g, _ in await missing_on(s, d):
            out.setdefault(g.name, []).append(d)
        d += timedelta(days=1)
    return out


async def month_end_gaps(bot: Bot) -> None:
    t = now().date()
    if monthrange(t.year, t.month)[1] - t.day > 2:
        return
    async with Session() as s:
        if not await _flag(s, f"attgap:{t}"):
            return
        gaps = await month_gaps(s, t)
        bosses = await _ids(s, "rahbar")
        await s.commit()
    if gaps:
        await _chunks(bot, bosses, "🧾 <b>Oy yopilishidan oldin: davomat olinmagan darslar</b>",
                      [f"• {g}: " + ", ".join(f"{d:%d.%m}" for d in ds) for g, ds in gaps.items()]
                      + ["", "Bo'sh dars to'lov qoidasi va o'qituvchi bonusini buzadi — oy yopilguncha kiriting."], await _late_kb(bot))
    else:
        for b in bosses:
            await send(bot, b, "✅ Bu oy hamma darsning davomati olingan.")


# ---------- 3. Admin: bugun kelmaganlar ro'yxati ----------
async def absent_rows(s, day: date) -> list[dict]:
    rows = (await s.execute(select(Attendance, Enrollment).join(Lesson, Lesson.id == Attendance.lesson_id)
                            .join(Enrollment, Enrollment.id == Attendance.enrollment_id)
                            .where(Lesson.date == day, Lesson.cancelled.is_(False), Attendance.mark == "y", Enrollment.active,
                                   Attendance.absence_reason.is_(None))
                            .options(selectinload(Enrollment.student).selectinload(Student.parents), selectinload(Enrollment.group))
                            )).all()
    out = []
    for a, e in rows:
        if await S.is_frozen(s, e, day):
            continue
        att, ab = await S.attendance_in_month(s, e.id, day.year, day.month)
        paid = await S.paid_for_month(s, e.id, f"{day.year:04d}-{day.month:02d}")
        phones = ", ".join(p.phone for p in e.student.parents if p.phone) or e.student.phone or "raqam yo'q"
        out.append({"eid": e.id, "name": e.student.full_name, "group": e.group.name, "att": att, "ab": ab, "paid": paid,
                    "reason": a.absence_reason, "phones": phones, "month": f"{day.year:04d}-{day.month:02d}",
                    "waive": day >= date(*S.NOSHOW_FROM, 1) and not paid and att < S.NOSHOW_MIN and ab >= S.NOSHOW_ABSENT,
                    "prepaid_stop": bool(paid) and att < S.NOSHOW_MIN and ab >= S.NOSHOW_ABSENT})
    out.sort(key=lambda r: (r["group"], r["name"]))
    return out


async def absent_list(bot: Bot) -> None:
    day = now().date()
    if day < LAUNCH:
        return
    async with Session() as s:
        if not await _flag(s, f"abslist:{day}"):
            return
        rows = await absent_rows(s, day)
        admins, bosses = await _ids(s, "admin"), await _ids(s, "rahbar")
        notes = []
        for r in rows:
            if r["prepaid_stop"] and await _flag(s, f"prepaid:{r['eid']}:{r['month']}"):
                notes.append(r)
        await s.commit()
    if rows:
        lines = []
        for r in rows:
            lines.append(f"• <b>{r['name']}</b> · {r['group']}\n   bu oy: {r['att']} keldi, {r['ab']} kelmadi"
                         + (f" · sabab: {r['reason']}" if r["reason"] else "") + f"\n   📞 {r['phones']}"
                         + ("\n   ⚠️ 2 darsdan kam keldi — to'lov hisoblanmaydi" if r["waive"] else ""))
        kb = IM(inline_keyboard=[[IB(text=f"👤 {r['name'][:28]}", callback_data=f"en:{r['eid']}")] for r in rows[:30]])
        await _chunks(bot, admins, f"📞 <b>Bugun ({day:%d.%m}) kelmaganlar — qo'ng'iroq qilib sababini aniqlang</b>", lines, kb)
    for r in notes:
        for b in bosses:
            await send(bot, b, f"💵 <b>Oldindan to'lagan, lekin kelmayapti</b>\n{r['name']} · {r['group']}\n"
                               f"Bu oy: {r['att']} keldi, {r['ab']} kelmadi · to'langan: {S.fmt_som(r['paid'])}\n"
                               "To'lov bekor qilinmaydi. Qaror sizniki: pulni qaytarish yoki keyingi oyga o'tkazish.",
                       reply_markup=IM(inline_keyboard=[[IB(text="👤 O'quvchi kartasi", callback_data=f"en:{r['eid']}")]]))


# ---------- 4. Yangi o'quvchi 1-darsdan keyin ----------
async def new_students(s, today: date) -> list[Enrollment]:
    """Yaqinda qo'shilgan, hozirgacha aynan 1 ta darsga kelgan (u ham kecha-bugun) va hali so'ralmagan o'quvchilar."""
    out = []
    es = (await s.execute(select(Enrollment).where(Enrollment.active, Enrollment.join_date >= today - timedelta(days=30),
                                                   Enrollment.join_date >= LAUNCH)
                          .options(selectinload(Enrollment.student), selectinload(Enrollment.group)))).scalars().all()
    for e in es:
        rows = (await s.execute(select(Lesson.date).join(Attendance, Attendance.lesson_id == Lesson.id).where(
            Attendance.enrollment_id == e.id, Attendance.mark.in_(("k", "l"))))).scalars().all()
        if len(rows) == 1 and rows[0] >= today - timedelta(days=1) and not await s.get(Setting, f"newq:{e.id}"):
            out.append(e)
    return out


async def new_student_check(bot: Bot) -> None:
    t = now().date()
    msgs = []
    async with Session() as s:
        for e in await new_students(s, t):
            await _flag(s, f"newq:{e.id}")
            rid = _resp(e.group)
            st = await s.get(Staff, rid) if rid else None
            if st and st.tg_id:
                msgs.append((st.tg_id, e.id, e.student.full_name, e.group.name))
        await s.commit()
    for tg, eid, name, gname in msgs:
        kb = IM(inline_keyboard=[[IB(text="✅ Davom etadi", callback_data=f"nsd:{eid}:y"),
                                  IB(text="⏳ O'ylayapti", callback_data=f"nsd:{eid}:m")],
                                 [IB(text="🚪 Ketdi", callback_data=f"nsd:{eid}:n")]])
        await send(bot, tg, f"🆕 <b>{name}</b> «{gname}» — 1-darsga keldi. Davom etadimi? "
                            "(To'lov 2-darsga kelgandan keyin hisoblanadi.)", reply_markup=kb)


@router.callback_query(F.data.startswith("nsd:"))
async def new_student_answer(c: CallbackQuery, bot: Bot) -> None:
    _, eid, code = c.data.split(":")
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        e = await s.get(Enrollment, int(eid), options=[selectinload(Enrollment.student).selectinload(Student.parents),
                                                      selectinload(Enrollment.group)])
        st = who.staff
        if not (st and e and (st.current_role in ("rahbar", "admin") or st.id in (e.group.teacher_id, e.group.assistant_id))):
            await c.answer("Ruxsat yo'q.", show_alert=True)
            return
        phones = ", ".join(p.phone for p in e.student.parents if p.phone) or e.student.phone or "raqam yo'q"
        await S.audit(s, st, "yangi_oquvchi", student=e.student.full_name, group=e.group.name,
                      answer={"y": "davom etadi", "m": "o'ylayapti", "n": "ketdi"}.get(code, code))
        admins, bosses = await _ids(s, "admin"), await _ids(s, "rahbar")
        name, gname = e.student.full_name, e.group.name
        await s.commit()
    await c.message.edit_text({"y": f"✅ {name} — davom etadi, qayd qilindi.",
                               "m": f"⏳ {name} — o'ylayapti. Admin qo'ng'iroq qilib aniqlaydi.",
                               "n": f"🚪 {name} — ketdi. Admin tasdiqlab guruhdan chiqaradi."}.get(code, "Qabul qilindi"))
    kb = IM(inline_keyboard=[[IB(text="👤 O'quvchi kartasi", callback_data=f"en:{eid}")]])
    if code == "m":
        for a in admins:
            await send(bot, a, f"⏳ {name} «{gname}» 1-darsdan keyin o'ylayapti ({st.full_name}). Qo'ng'iroq qiling: {phones}", reply_markup=kb)
    if code == "n":
        for a in {*admins, *bosses}:
            await send(bot, a, f"🚪 {name} «{gname}» — {st.full_name} aytishicha 1-darsdan keyin ketdi. "
                               f"Qo'ng'iroq qilib tasdiqlang: {phones}\nTasdiqlansa kartadan «chiqarish» ni bosing.", reply_markup=kb)
    await c.answer()


def register(sch, bot: Bot) -> None:
    sch.add_job(evening_missing, "cron", hour=21, minute=0, args=[bot])
    sch.add_job(morning_missing, "cron", hour=9, minute=5, args=[bot])
    sch.add_job(month_end_gaps, "cron", hour=19, minute=20, args=[bot])
    sch.add_job(absent_list, "cron", hour=20, minute=45, args=[bot])
    sch.add_job(new_student_check, "cron", hour=21, minute=20, args=[bot])
