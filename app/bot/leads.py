"""Kursga yozilish arizalari (lidlar) va rahbar uchun «Hozirgi holat»."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM,
                           KeyboardButton, Message, ReplyKeyboardMarkup, ReplyKeyboardRemove)
from sqlalchemy import func, select

from app.bot import keyboards as K
from app.bot.notify import send
from app.config import settings
from app.db.models import Attendance, Group, Lead, Lesson, Payment, Task
from app.db.session import Session
from app.logic.calendar import is_lesson_day
from app import services as S

router = Router()
TZ = ZoneInfo(settings.timezone)
STATUS = {"yangi": "🆕 Yangi", "boglanildi": "📞 Bog'lanildi", "oquvchi": "✅ O'quvchi bo'ldi", "rad": "❌ Rad etildi"}


def now() -> datetime:
    return datetime.now(TZ)


class Ap(StatesGroup):
    name = State()
    subject = State()
    phone = State()


# ---------- ariza (mehmon) ----------
@router.message(F.text == K.B_APPLY)
async def apply_button(m: Message, state: FSMContext) -> None:
    from app.bot import terms
    if await terms.needs(m.from_user.id):
        return await terms.ask(m, "apply")
    await apply_start(m, state, m.from_user.id)


async def apply_start(m: Message, state: FSMContext, tg: int = 0) -> None:
    """Profili bor odamdan ism va raqam qayta so'ralmaydi: o'zi uchunmi yoki boshqa odam uchunmi, shuni tanlaydi."""
    from app.logic import onboard as OB
    await state.clear()
    async with Session() as s:
        prof = await OB.get(s, tg)
    if prof:
        await state.update_data(apme=prof["name"], phone=S.norm_phone(prof.get("phone") or ""))
        return await m.answer("✍️ <b>Kursga yozilish</b>\nKim o'qiydi?", reply_markup=IM(inline_keyboard=[
            [IB(text=f"👤 {prof['name'][:40]}", callback_data="apw:me")], [IB(text="Boshqa odam", callback_data="apw:other")]]))
    await _ask_name(m, state)


async def _ask_name(m: Message, state: FSMContext) -> None:
    await state.set_state(Ap.name)
    await m.answer("O'quvchining ism-familiyasini yozing:", reply_markup=ReplyKeyboardRemove())


@router.callback_query(F.data.startswith("apw:"))
async def apply_who(c: CallbackQuery, state: FSMContext) -> None:
    d = await state.get_data()
    if not d.get("apme"):
        return await c.answer("Jarayon eskirgan. «✍️ Kursga yozilish» ni qayta bosing.", show_alert=True)
    await c.answer()
    await c.message.edit_reply_markup(reply_markup=None)
    if c.data == "apw:me":
        await state.update_data(name=d["apme"][:120])
        return await _ask_subject(c.message, state)
    await _ask_name(c.message, state)


@router.message(Ap.name)
async def apply_name(m: Message, state: FSMContext) -> None:
    name = "" if (m.text or "").startswith("/") else (m.text or "").strip()
    if len(name) < 3:
        await m.answer("Ism-familiyani to'liq yozing.")
        return
    await state.update_data(name=name[:120])
    await _ask_subject(m, state)


async def _ask_subject(m: Message, state: FSMContext) -> None:
    async with Session() as s:
        subjects = sorted({g.subject for g in (await s.execute(select(Group).where(Group.active))).scalars()
                           if g.subject})
    kb = IM(inline_keyboard=[[IB(text=x, callback_data=f"aps:{x[:40]}")] for x in subjects]
            + [[IB(text="Boshqa / bilmayman", callback_data="aps:-")]])
    await state.set_state(Ap.subject)
    await m.answer("Qaysi fanga qiziqasiz?", reply_markup=kb)


@router.callback_query(Ap.subject, F.data.startswith("aps:"))
async def apply_subject(c: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    subj = c.data.split(":", 1)[1]
    await state.update_data(subject=None if subj == "-" else subj)
    if (await state.get_data()).get("phone"):
        await c.answer()
        await c.message.edit_reply_markup(reply_markup=None)
        return await _apply_done(c.message, state, bot, c.from_user.id)
    await state.set_state(Ap.phone)
    await c.message.edit_text("Rahmat! Endi siz bilan bog'lanishimiz uchun telefon raqamingizni yuboring:")
    await c.message.answer("Pastdagi tugmani bosing 👇", reply_markup=ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=K.B_CONTACT, request_contact=True)]], resize_keyboard=True,
        one_time_keyboard=True))


@router.message(Ap.phone)
async def apply_phone(m: Message, state: FSMContext, bot: Bot) -> None:
    phone = S.norm_phone(m.contact.phone_number if m.contact else m.text)
    if not phone:
        await m.answer("Raqamni tugma orqali yuboring yoki +998901234567 ko'rinishida yozing.")
        return
    await state.update_data(phone=phone)
    await _apply_done(m, state, bot, m.from_user.id)


async def _apply_done(m: Message, state: FSMContext, bot: Bot, tg: int) -> None:
    d = await state.get_data()
    phone = d["phone"]
    async with Session() as s:
        lead = Lead(tg_id=tg, phone=phone, child_name=d["name"], subject=d.get("subject"))
        s.add(lead)
        await s.flush()
        admins = [x.tg_id for x in await S.staff_with_role(s, "admin") if x.tg_id]
        await s.commit()
    await state.clear()
    await m.answer(f"✅ Arizangiz qabul qilindi! {settings.center_name} administratori tez orada siz bilan "
                   "bog'lanadi.", reply_markup=ReplyKeyboardRemove())
    from app.bot.guest import is_guest, menu_kb
    if await is_guest(tg):
        await m.answer("Shu orada nima qilamiz?", reply_markup=menu_kb())
    for a in admins:
        await send(bot, a, f"🧲 <b>Yangi ariza</b>\n{lead.child_name}\nFan: {lead.subject or '—'}\nTel: {phone}\n"
                           "Bog'lanib, holatini belgilang.", reply_markup=_lead_kb(lead.id))


async def site_lead(bot: Bot, tg: int | None, name: str, phone: str, subject: str | None) -> None:
    """Saytdan kelgan ariza (tekshirilgan ma'lumot bilan): shu ro'yxatga tushadi, adminlarga xabar boradi.
    Shu raqam va ismdan ochiq ariza bo'lsa takror yozilmaydi."""
    async with Session() as s:
        if (await s.execute(select(Lead.id).where(Lead.phone == phone, Lead.child_name == name,
                                                  Lead.status.in_(("yangi", "boglanildi"))))).first():
            return
        lead = Lead(tg_id=tg, phone=phone, child_name=name, subject=subject, note="Saytdan")
        s.add(lead)
        await s.flush()
        admins = [x.tg_id for x in await S.staff_with_role(s, "admin") if x.tg_id]
        await s.commit()
    from html import escape
    for a in admins:
        await send(bot, a, f"🧲 <b>Yangi ariza (saytdan)</b>\n{escape(name)}\nFan: {escape(subject or '—')}\nTel: {phone}\n"
                           "Bog'lanib, holatini belgilang.", reply_markup=_lead_kb(lead.id))


async def add_lead(bot: Bot, tg: int, name: str, phone_raw: str, subject: str | None) -> dict:
    """Admin/rahbar telefon orqali kelgan qiziquvchini ro'yxatga oladi (Mini App). Shu raqamdan ochiq ariza bo'lsa — takror qo'shilmaydi."""
    name = " ".join((name or "").split())
    if len(name) < 3 or len(name) > 120:
        return {"err": "Ism-familiyani to'liq yozing."}
    phone = S.norm_phone(phone_raw)
    if not phone:
        return {"err": "Telefon raqam noto'g'ri. Masalan: +998901234567"}
    async with Session() as s:
        who = await S.who_by_tg(s, tg)
        if not who.staff or who.staff.current_role not in ("admin", "rahbar"):
            return {"err": "Faqat admin va rahbar ariza qo'sha oladi."}
        dup = (await s.execute(select(Lead.id).where(Lead.phone == phone, Lead.status.in_(("yangi", "boglanildi"))))).first()
        if dup:
            return {"err": "Bu raqamdan ochiq ariza allaqachon bor."}
        lead = Lead(tg_id=None, phone=phone, child_name=name, subject=(subject or None), handled_by=who.staff.id)
        s.add(lead)
        await s.flush()
        await S.audit(s, who.staff, "ariza_qoshildi", name=name)
        await s.commit()
        lid = lead.id
    return {"ok": True, "id": lid}


def _lead_kb(lid: int) -> IM:
    return IM(inline_keyboard=[[IB(text="📞 Bog'lanildi", callback_data=f"ld:{lid}:boglanildi"),
                                IB(text="✅ O'quvchi bo'ldi", callback_data=f"ld:{lid}:oquvchi")],
                               [IB(text="❌ Rad etildi", callback_data=f"ld:{lid}:rad")]])


async def set_lead_status(tg: int, lid: int, st: str) -> dict:
    """Ariza holatini o'zgartiradi (admin/rahbar). Bot ham, Mini App ham shuni chaqiradi."""
    if st not in STATUS or st == "yangi":
        return {"err": "Holat noto'g'ri."}
    async with Session() as s:
        who = await S.who_by_tg(s, tg)
        if not (who.staff and who.staff.current_role in ("admin", "rahbar")):
            return {"err": "Faqat admin yoki rahbar."}
        lead = await s.get(Lead, lid)
        if not lead:
            return {"err": "Ariza topilmadi."}
        lead.status, lead.handled_by = st, who.staff.id
        await S.audit(s, who.staff, "ariza", name=lead.child_name, status=st)
        await s.commit()
    return {"ok": True}


@router.callback_query(F.data.startswith("ld:"))
async def lead_status(c: CallbackQuery) -> None:
    _, lid, st = c.data.split(":")
    r = await set_lead_status(c.from_user.id, int(lid), st)
    if r.get("err"):
        await c.answer(r["err"], show_alert=True)
        return
    await c.answer(STATUS[st])
    if st == "oquvchi":
        await c.message.edit_text(f"{c.message.html_text}\n\nHolat: <b>{STATUS[st]}</b>",
                                  reply_markup=IM(inline_keyboard=[[IB(text="➕ Ro'yxatga olish",
                                                                       callback_data=f"rgl:{lid}")]]))
    elif st == "rad":
        await c.message.edit_text(f"{c.message.html_text}\n\nHolat: <b>{STATUS[st]}</b>")


@router.message(F.text == K.B_LEADS)
async def leads_list(m: Message) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        if not (who.staff and who.staff.current_role in ("admin", "rahbar")):
            return
        rows = (await s.execute(select(Lead).where(Lead.status.in_(("yangi", "boglanildi")))
                                .order_by(Lead.created_at))).scalars().all()
        month_start = now().date().replace(day=1)
        total = (await s.execute(select(func.count(Lead.id)).where(Lead.created_at >= month_start))).scalar()
        conv = (await s.execute(select(func.count(Lead.id)).where(Lead.created_at >= month_start,
                                                                   Lead.status == "oquvchi"))).scalar()
    await m.answer(f"🧲 <b>Arizalar</b>\nShu oy: {total} ta, o'quvchi bo'lgani: {conv} ta\n"
                   f"Ochiq: {len(rows)} ta" + ("" if rows else " ✅"),
                   reply_markup=IM(inline_keyboard=[[IB(text="📁 Yopilgan arizalar (tahrirlash)", callback_data="ldc")]]))
    for lead in rows:
        kb = _lead_kb(lead.id)
        kb.inline_keyboard.append([IB(text="✏️ Tahrirlash", callback_data=f"lde:{lead.id}")])
        await m.answer(f"{STATUS[lead.status]} · {lead.created_at:%d.%m}\n<b>{lead.child_name}</b>\n"
                       f"Fan: {lead.subject or '—'}\nTel: {lead.phone}", reply_markup=kb)


# ---------- 📊 hozirgi holat (rahbar) ----------
@router.message(F.text == K.B_NOW)
async def now_status(m: Message) -> None:
    t = now().date()
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        if not (who.staff and who.staff.current_role == "rahbar"):
            return
        groups = [g for g in (await s.execute(select(Group).where(Group.active).order_by(Group.start_time)))
                  .scalars() if is_lesson_day(t, g.days)]
        lines = [f"📊 <b>Hozirgi holat · {now():%d.%m %H:%M}</b>", "", "<b>Bugungi darslar</b>"]
        for g in groups:
            les = (await s.execute(select(Lesson).where(Lesson.group_id == g.id, Lesson.date == t))).scalar_one_or_none()
            when = f"{g.start_time:%H:%M}" if g.start_time else "vaqt yo'q"
            if les and les.confirmed_at:
                absent = (await s.execute(select(func.count(Attendance.id)).where(
                    Attendance.lesson_id == les.id, Attendance.mark == "y"))).scalar()
                lines.append(f"✅ {when} {g.name} — davomat olindi, kelmagan {absent}")
            else:
                lines.append(f"⏳ {when} {g.name} — davomat hali yo'q")
        if not groups:
            lines.append("Bugun dars yo'q")
        pays = (await s.execute(select(Payment).where(Payment.paid_date == t, Payment.status == "tasdiq"))).scalars().all()
        cash = sum(p.amount for p in pays if p.method == "naqd")
        card = sum(p.amount for p in pays if p.method == "karta")
        pending = len({p.batch or p.id for p in await S.pending_payments(s)})
        open_tasks = (await s.execute(select(func.count(Task.id)).where(Task.status == "ochiq"))).scalar()
        late_tasks = (await s.execute(select(func.count(Task.id)).where(Task.status == "ochiq", Task.due < t))).scalar()
        new_leads = (await s.execute(select(func.count(Lead.id)).where(Lead.status == "yangi"))).scalar()
        from app.bot.homework import missing_today
        no_hw = await missing_today(s, t)
        from app.bot.cash import expected_cash
        exp_cash = await expected_cash(s)
    lines += ["", "<b>Bugungi tushum</b>", f"Naqd: {S.fmt_som(cash)} · Karta: {S.fmt_som(card)}",
              f"Tasdiq kutayotgan to'lovlar: {pending}",
              f"💼 Kassada bo'lishi kerak: {S.fmt_som(exp_cash)}" if exp_cash is not None else "💼 Kassa: boshlang'ich qoldiq kiritilmagan",
              "",
              f"📝 Ochiq vazifalar: {open_tasks} (muddati o'tgan: {late_tasks})",
              f"📚 Uy vazifasi hali berilmagan: {len(no_hw)}" + (f" ({', '.join(no_hw)})" if no_hw else ""),
              f"🧲 Yangi arizalar: {new_leads}"]
    await m.answer("\n".join(lines))
