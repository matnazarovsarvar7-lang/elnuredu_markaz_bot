"""Kursni tugatish natijasi: imtihon topshirib ketgan o'quvchi «natija kutilmoqda» turadi; natija chiqqach
«🎓 Sertifikat oldi» (daraja + fayl) yoki «Olmadi» belgilanadi. Sertifikat «Yutuq» sifatida rahbar tasdig'idan keyin
yutuqlar/reklama bazasiga tushadi. Belgilash: rahbar, admin, o'qituvchi (o'z guruhi)."""
from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message
from sqlalchemy.orm import selectinload

from app import services as S
from app.bot import keyboards as K
from app.bot.notify import send
from app.db.models import Enrollment
from app.db.session import Session

log = logging.getLogger(__name__)
router = Router()
ROLES = ("rahbar", "admin", "oqituvchi")
LEVELS = ("A+", "A", "B+", "B", "C+", "C")


class Oc(StatesGroup):
    doc = State()


def _row(e: Enrollment) -> str:
    return f"{e.student.full_name} · {e.group.name}" + (f" ({e.left_date:%d.%m})" if e.left_date else "")


async def _list(who) -> tuple[str, IM]:
    async with Session() as s:
        t = who.staff if who.staff.current_role == "oqituvchi" else None
        rows = await S.pending_outcomes(s, t)
    kb = [[IB(text=f"⏳ {_row(e)}", callback_data=f"ocs:{e.id}")] for e in rows[:40]]
    kb.append([IB(text="➕ Avval ketganni qo'shish", callback_data="ocold:0")])
    head = f"🎓 <b>Natijasi kutilayotganlar: {len(rows)} ta</b>\nNatija chiqqach o'quvchini bosing." if rows else \
        "🎓 Natijasi kutilayotgan o'quvchi yo'q."
    return head, IM(inline_keyboard=kb)


@router.message(Command("natijalar"))
@router.message(F.text == K.B_RESULTS)
async def natijalar(m: Message) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
    if not (who.staff and who.staff.current_role in ROLES):
        return
    text, kb = await _list(who)
    await m.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("ocold:"))
async def old_list(c: CallbackQuery) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        if not (who.staff and who.staff.current_role in ROLES):
            await c.answer("Ruxsat yo'q.", show_alert=True)
            return
        rows = await S.recent_leavers(s, 90, who.staff if who.staff.current_role == "oqituvchi" else None)
    if not rows:
        await c.answer("Yaqinda ketgan, natijasi belgilanmagan o'quvchi yo'q.", show_alert=True)
        return
    kb = [[IB(text=_row(e), callback_data=f"ocq:{e.id}")] for e in rows]
    kb.append([IB(text="⬅️ Orqaga", callback_data="ocs:0")])
    await c.answer()
    await c.message.edit_text("Imtihon topshirgan (natijasi kutilayotgan) o'quvchini tanlang:", reply_markup=IM(inline_keyboard=kb))


@router.callback_query(F.data.startswith("ocq:"))
async def old_set(c: CallbackQuery) -> None:
    eid = int(c.data.split(":")[1])
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        if not (who.staff and who.staff.current_role in ROLES):
            await c.answer("Ruxsat yo'q.", show_alert=True)
            return
        e = await s.get(Enrollment, eid, options=[selectinload(Enrollment.student), selectinload(Enrollment.group)])
        e.outcome = "kutilmoqda"
        await s.commit()
    await c.answer("Qo'shildi")
    await _card(c, eid)


async def _card(c: CallbackQuery, eid: int) -> None:
    async with Session() as s:
        e = await s.get(Enrollment, eid, options=[selectinload(Enrollment.student), selectinload(Enrollment.group)])
        text = f"🎓 <b>{e.student.full_name}</b> · {e.group.name}\nNatija: {S.OUTCOME_LABEL.get(e.outcome or '', '—')}"
    await c.message.edit_text(text, reply_markup=IM(inline_keyboard=[
        [IB(text="🎓 Sertifikat oldi — muvaffaqiyatli tugatdi", callback_data=f"ocy:{eid}")],
        [IB(text="❌ Olmadi / imtihon topshirmadi", callback_data=f"ocn:{eid}")],
        [IB(text="⬅️ Ro'yxat", callback_data="ocs:0")]]))


@router.callback_query(F.data.startswith("ocs:"))
async def show(c: CallbackQuery) -> None:
    eid = int(c.data.split(":")[1])
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
    if not (who.staff and who.staff.current_role in ROLES):
        await c.answer("Ruxsat yo'q.", show_alert=True)
        return
    await c.answer()
    if not eid:
        text, kb = await _list(who)
        await c.message.edit_text(text, reply_markup=kb)
        return
    await _card(c, eid)


@router.callback_query(F.data.startswith("ocn:"))
async def not_got(c: CallbackQuery, bot: Bot) -> None:
    eid = int(c.data.split(":")[1])
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        if not (who.staff and who.staff.current_role in ROLES):
            await c.answer("Ruxsat yo'q.", show_alert=True)
            return
        e = await s.get(Enrollment, eid, options=[selectinload(Enrollment.student), selectinload(Enrollment.group)])
        await S.set_outcome(s, e, "olmadi", who.staff)
        await s.commit()
        name = _row(e)
    await c.answer("Belgilandi")
    await c.message.edit_text(f"❌ {name} — sertifikat olmadi deb belgilandi.")


@router.callback_query(F.data.startswith("ocy:"))
async def got(c: CallbackQuery) -> None:
    eid = c.data.split(":")[1]
    kb = [[IB(text=lv, callback_data=f"ocl:{eid}:{lv}") for lv in LEVELS[i:i + 3]] for i in (0, 3)]
    await c.answer()
    await c.message.edit_text("Sertifikat darajasi:", reply_markup=IM(inline_keyboard=kb))


@router.callback_query(F.data.startswith("ocl:"))
async def level(c: CallbackQuery, state: FSMContext) -> None:
    _, eid, lv = c.data.split(":")
    await state.set_state(Oc.doc)
    await state.update_data(eid=int(eid), lv=lv)
    await c.answer()
    await c.message.edit_text(f"📎 Sertifikat ({lv}) rasmi yoki PDF faylini yuboring:")


@router.message(Oc.doc, F.photo | F.document)
async def save(m: Message, state: FSMContext, bot: Bot) -> None:
    d = await state.get_data()
    await state.clear()
    fid = m.photo[-1].file_id if m.photo else m.document.file_id
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        e = await s.get(Enrollment, d["eid"], options=[selectinload(Enrollment.student), selectinload(Enrollment.group)])
        ach = await S.set_outcome(s, e, "bitirdi", who.staff, fid, d["lv"])
        await s.commit()
        aid, boss = ach.id, who.staff.current_role == "rahbar"
        text = f"🎓 <b>Sertifikat — tasdiqlang</b>\n{_row(e)}\nDaraja: {d['lv']}\nKiritdi: {who.staff.full_name}"
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
        name = e.student.full_name
    if boss:
        await m.answer(f"🎓 {name} muvaffaqiyatli tugatdi deb belgilandi. Sertifikat yutuqlar bazasiga qo'shildi.")
        return
    await m.answer(f"🎓 {name} muvaffaqiyatli tugatdi deb belgilandi. Sertifikat rahbar tasdig'iga yuborildi.")
    kb = IM(inline_keyboard=[[IB(text="✅ Tasdiqlash", callback_data=f"acy:{aid}"), IB(text="❌ Rad", callback_data=f"acn:{aid}")]])
    for b in bosses:
        if m.photo:
            await bot.send_photo(b, fid, caption=text, reply_markup=kb)
        else:
            await bot.send_document(b, fid, caption=text, reply_markup=kb)


async def remind_job(bot: Bot) -> None:
    """Dushanba 10:00: natijasi kutilayotganlar ro'yxati rahbar va adminga."""
    async with Session() as s:
        rows = await S.pending_outcomes(s)
        to = [x.tg_id for r in ("rahbar", "admin") for x in await S.staff_with_role(s, r) if x.tg_id]
    if not rows:
        return
    text = (f"🎓 <b>Natijasi kutilayotgan o'quvchilar: {len(rows)} ta</b>\n"
            + "\n".join(f"• {_row(e)}" for e in rows[:30]) + "\n\nSertifikat natijasini bilib, /natijalar orqali belgilang.")
    for t in set(to):
        await send(bot, t, text)


def register(sch, bot: Bot) -> None:
    sch.add_job(remind_job, "cron", day_of_week="mon", hour=10, minute=0, args=[bot])
