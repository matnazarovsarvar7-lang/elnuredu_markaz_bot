"""Nur (7A): rahbar uchun /nur bo'limi va bonus xabarlari.

- /nur          — rahbar: sozlamalar (taklif bonusi, oylik chegara), jami berilgan va qoldiq
- nurc:bonus|cap — rahbar: qiymatni o'zgartirish (faqat keyingi bonuslarga ta'sir qiladi)
"""
from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message

from app import services as S
from app.db.session import Session
from app.db.models import Setting
from app.logic import nur as N

router = Router(name="nur")
log = logging.getLogger(__name__)

LABEL = {"invite_bonus": "Taklif bonusi (Nur)", "monthly_cap": "Oyiga do'st chegarasi"}
KEY = {"bonus": "invite_bonus", "cap": "monthly_cap"}


class NurS(StatesGroup):
    val = State()


async def _boss(s, tg: int):
    st = (await S.who_by_tg(s, tg)).staff
    return st if st and st.current_role == "rahbar" else None


async def _panel() -> tuple[str, IM]:
    async with Session() as s:
        c, t = await N.cfg(s), await N.totals(s)
    text = ("💎 <b>Nur (do'st taklifi)</b>\n\n"
            f"• Taklif bonusi: <b>{c['invite_bonus']}</b> Nur (taklif qiluvchiga ham, do'stga ham)\n"
            f"• Bir odam oyiga ko'pi bilan <b>{c['monthly_cap']}</b> do'st uchun bonus oladi\n\n"
            f"Jami berilgan: <b>{t['issued']}</b> Nur · qoldiq: <b>{t['balance']}</b> · hisobi bor: {t['n']} kishi\n"
            "<i>Sarflash (chegirma) hali yo'q. O'zgarish faqat keyingi bonuslarga tegadi.</i>")
    return text, IM(inline_keyboard=[[IB(text="✏️ Taklif bonusi", callback_data="nurc:bonus")],
                                     [IB(text="✏️ Oylik chegara", callback_data="nurc:cap")]])


@router.message(Command("nur"))
async def nur_cmd(m: Message, state: FSMContext) -> None:
    await state.clear()
    async with Session() as s:
        if not await _boss(s, m.from_user.id):
            return await m.answer("Bu bo'lim faqat rahbar uchun.")
    text, kb = await _panel()
    await m.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("nurc:"))
async def nur_edit(c: CallbackQuery, state: FSMContext) -> None:
    async with Session() as s:
        if not await _boss(s, c.from_user.id):
            return await c.answer("Faqat rahbar.", show_alert=True)
    k = KEY.get(c.data.split(":")[1])
    if not k:
        return await c.answer()
    lo, hi = N.LIMITS[k]
    await state.set_state(NurS.val)
    await state.update_data(k=k)
    await c.answer()
    await c.message.answer(f"{LABEL[k]}: yangi qiymatni yozing ({lo}–{hi}).")


@router.message(NurS.val, F.text)
async def nur_val(m: Message, state: FSMContext) -> None:
    k = (await state.get_data()).get("k")
    v = N.clamp(k, (m.text or "").strip()) if k else None
    if v is None:
        lo, hi = N.LIMITS[k]
        return await m.answer(f"Son {lo} dan {hi} gacha bo'lishi kerak. Qayta yozing.")
    async with Session() as s:
        st = await _boss(s, m.from_user.id)
        if not st:
            await state.clear()
            return await m.answer("Faqat rahbar.")
        row = await s.get(Setting, "nur_cfg")
        val = dict(row.value or {}) if row else {}
        old = val.get(k, N.DEFAULT[k])
        val[k] = v
        if row:
            row.value = val
        else:
            s.add(Setting(key="nur_cfg", value=val))
        await S.audit(s, st, "nur_sozlama", key=k, old=old, new=v)
        await s.commit()
    await state.clear()
    text, kb = await _panel()
    await m.answer(f"✅ {LABEL[k]}: {old} → <b>{v}</b>\n\n" + text, reply_markup=kb)


async def notify(bot: Bot, events: list[dict]) -> None:
    for e in events:
        txt = (f"💎 <b>+{e['amount']} Nur!</b>\n" + ("Do'stingiz birinchi imtihonini tugatdi." if e["kind"] == "invite_by"
               else "Do'stingiz taklifi bilan kelib, birinchi imtihoningizni tugatdingiz."))
        try:
            await bot.send_message(e["tg"], txt)
        except Exception:
            log.info("nur xabari yuborilmadi: %s", e["tg"])


async def award_and_notify(bot: Bot, moc_id: int) -> None:
    try:
        async with Session() as s:
            ev = await N.award(s, moc_id)
        await notify(bot, ev)
    except Exception:
        log.exception("nur bonusi berilmadi (moc %s)", moc_id)


async def register_invite(friend: int, inviter: int) -> None:
    """/start i<id>: faqat rolsiz yangi odam; xato bo'lsa oddiy kirishga halaqit bermaydi."""
    try:
        async with Session() as s:
            who = await S.who_by_tg(s, friend)
            if who.staff or who.parent or who.student:
                return
            await N.register_ref(s, friend, inviter)
    except Exception:
        log.exception("taklif qayd etilmadi")
