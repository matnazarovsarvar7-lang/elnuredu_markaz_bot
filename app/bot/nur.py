"""Nur (7A): rahbar uchun /nur bo'limi va bonus xabarlari.

- /nur          — rahbar: sozlamalar (taklif bonusi, oylik chegara), jami berilgan va qoldiq
- nurc:menu|bonus|cap|rate|pct — rahbar: qiymatni o'zgartirish (faqat keyingi bonus va chegirmalarga ta'sir qiladi)
- nurp:<o'rin> / nurq:<o'rin> — qatnashchi: pullik onlayn imtihonga chegirmani qo'llash / qaytarib olish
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

LABEL = {"invite_bonus": "Taklif bonusi (Nur)", "monthly_cap": "Oyiga do'st chegarasi", "rate": "1 Nur necha so'm", "max_pct": "Chegirma narxning ko'pi bilan necha foizi"}
KEY = {"bonus": "invite_bonus", "cap": "monthly_cap", "rate": "rate", "pct": "max_pct"}


class NurS(StatesGroup):
    val = State()


async def _boss(s, tg: int):
    st = (await S.who_by_tg(s, tg)).staff
    return st if st and st.current_role == "rahbar" else None


async def _panel() -> tuple[str, IM]:
    async with Session() as s:
        c, t = await N.cfg(s), await N.totals(s)
    on = c["rate"] and c["max_pct"]
    text = ("💎 <b>Nur (do'st taklifi)</b>\n\n"
            f"• Taklif bonusi: <b>{c['invite_bonus']}</b> Nur (taklif qiluvchiga ham, do'stga ham)\n"
            f"• Bir odam oyiga ko'pi bilan <b>{c['monthly_cap']}</b> do'st uchun bonus oladi\n\n"
            f"Jami berilgan: <b>{t['issued']}</b> Nur · chegirmaga ishlatilgan: <b>{t['spent']}</b> · qoldiq: <b>{t['balance']}</b> · hisobi bor: {t['n']} kishi\n"
            + (f"✅ <b>Chegirma yoqilgan:</b> 1 Nur = {S.fmt_som(c['rate'])}, narxning ko'pi bilan {c['max_pct']}%.\n" if on else
               "⏸ <b>Chegirma o'chiq.</b> Yoqish uchun ikkalasini kiriting: 1 Nur necha so'm va eng ko'p foiz.\n")
            + "<i>Chegirma faqat pullik onlayn imtihonlarga tegadi. O'chirish uchun 0 yozing.</i>")
    return text, IM(inline_keyboard=[[IB(text="✏️ Taklif bonusi", callback_data="nurc:bonus")],
                                     [IB(text="✏️ Oylik chegara", callback_data="nurc:cap")],
                                     [IB(text="✏️ 1 Nur necha so'm", callback_data="nurc:rate")],
                                     [IB(text="✏️ Eng ko'p chegirma, %", callback_data="nurc:pct")]])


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
    if c.data == "nurc:menu":
        text, kb = await _panel()
        await c.answer()
        return await c.message.answer(text, reply_markup=kb)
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


@router.callback_query(F.data.startswith(("nurp:", "nurq:")))
async def nur_use(c: CallbackQuery) -> None:
    """Faqat o'z o'rniga, to'lov yuborilguncha."""
    from sqlalchemy.exc import IntegrityError
    from app.bot import online as O
    from app.db.models import Moc, MocSeat
    kind, zid = c.data.split(":")
    async with Session() as s:
        z = await s.get(MocSeat, int(zid))
        moc = await s.get(Moc, z.moc_id) if z else None
        if not z or z.tg_id != c.from_user.id or not O.is_online(moc):
            return await c.answer()
        if kind == "nurq":
            ok = not z.paid and not O.zinfo(z).get("receipt") and await N.unspend(s, z)
        else:
            try:
                ok = await N.spend(s, c.from_user.id, moc, z)
            except IntegrityError:
                await s.rollback()
                return await c.answer()
        if not ok:
            return await c.answer("Hozir o'zgartirib bo'lmaydi: chek yuborilgan yoki Nur yetarli emas.", show_alert=True)
        await s.commit()
    await c.answer("Chegirma qo'llandi" if kind == "nurp" else "Nur qaytarildi")
    await c.message.edit_reply_markup(reply_markup=None)
    await O.status_view(c.message, moc, z)


async def refund_job(bot: Bot) -> None:
    """Kuniga bir marta: bekor bo'lgan yoki to'lanmay qolgan imtihonlardagi Nur egasiga qaytadi."""
    from sqlalchemy import select
    from app.db.models import Moc, NurTx, MocSeat
    async with Session() as s:
        refs = [int(x) for x in (await s.execute(select(NurTx.ref).where(NurTx.kind == "spend"))).scalars() if x.isdigit()]
        for moc in (await s.execute(select(Moc).where(Moc.status.in_(("bekor", "yakun")), Moc.id.in_(select(MocSeat.moc_id).where(MocSeat.id.in_(refs)))))).scalars().all():
            await N.refund_unused(s, moc)
        await s.commit()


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
