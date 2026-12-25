"""Shartlar va rozilik (botda). Tashqi foydalanuvchidan ism yoki raqam olinadigan har yo'l oldidan so'raladi:
/start, imtihon va olimpiada havolasi, ustozlar ro'yxati, chipta, do'st taklifi, kurs arizasi.

rz:<tanlov>:<davomi>   — katak belgilash (0 — belgilanmagan, k — 18 ga to'lgan, v — to'lmagan, ota-onasi rozi)
rzok:<tanlov>:<davomi> — davom etish; davomi — /start dan keyingi kod, «new» — ism so'rash, «apply» — kurs arizasi
"""
from __future__ import annotations

import re

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message

from app import services as S
from app.db.session import Session
from app.logic import terms as T

router = Router(name="terms")
ASKS = re.compile(r"^(i\d+|o\d+|u\d+|l\d+(_t[0-9a-f]+)?|r\d+_\w+)$")          # shaxsiy ma'lumot oladigan havolalar
PICK = {"k": "katta", "v": "vasiy"}
SHORT = ("🔒 <b>Davom etishdan oldin</b>\n\n"
         "Ism, telefon raqami, Telegram ID va test natijalaringiz saqlanadi. Ular kabinet, imtihon, sertifikat va o'zlashtirishingizni "
         "hisoblash uchun kerak. Ayrim imtihonlarda maktab, sinf yoki to'lov cheki ham so'raladi.\n\n"
         "Imtihondagi eng yaxshi natijalar kanalda ism va familiyaning bosh harfi bilan chiqishi mumkin. "
         "Ma'lumotingizni istalgan vaqtda /ochir bilan o'chirasiz.\n\n"
         "To'liq matnni o'qing va o'zingizga mos katakni belgilang.")


def kb(sel: str, arg: str) -> IM:
    box = lambda k: "☑️" if sel == k else "⬜️"                                                     # noqa: E731
    return IM(inline_keyboard=[
        [IB(text="📄 Shartlarni to'liq o'qish", callback_data="rzt")],
        [IB(text=f"{box('k')} 18 yoshga to'lganman, roziman", callback_data=f"rz:k:{arg}")],
        [IB(text=f"{box('v')} 18 dan kichikman, ota-onam ham rozi", callback_data=f"rz:v:{arg}")],
        [IB(text="Davom etish", callback_data=f"rzok:{sel}:{arg}"), IB(text="Rozi emasman", callback_data="rzno")]])


async def needs(tg: int) -> bool:
    """Rozilik hali olinmagan tashqi foydalanuvchimi? Xodim, ota-ona va markaz o'quvchisining o'z tartibi bor."""
    async with Session() as s:
        if await T.get(s, tg):
            return False
        who = await S.who_by_tg(s, tg)
        return not (who.staff or who.parent or who.student)


async def ask(m: Message, arg: str = "") -> None:
    await m.answer(SHORT, reply_markup=kb("0", arg))


async def hold(m: Message, arg: str) -> bool:
    """Havola shaxsiy ma'lumot olsa va rozilik yo'q bo'lsa, avval shartlar. True — to'xtatildi."""
    if not ASKS.match(arg) or len(arg) > 50 or not await needs(m.from_user.id):
        return False
    await ask(m, arg)
    return True


@router.callback_query(F.data == "rzt")
async def full(c: CallbackQuery) -> None:
    await c.answer()
    await c.message.answer(T.full_text())


@router.callback_query(F.data.startswith("rz:"))
async def pick(c: CallbackQuery) -> None:
    _, sel, arg = c.data.split(":", 2)
    await c.answer()
    try:
        await c.message.edit_reply_markup(reply_markup=kb(sel, arg))
    except Exception:                                          # belgilangan katak yana bosildi
        pass


@router.callback_query(F.data == "rzno")
async def no(c: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await c.answer()
    await c.message.edit_text("Tushunarli. Rozilik bermaganingiz uchun ro'yxatdan o'tkazmaymiz, ism va raqamingiz so'ralmaydi.\n\n"
                              "Fikringiz o'zgarsa, /start bosing.")


@router.callback_query(F.data.startswith("rzok:"))
async def ok(c: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    _, sel, arg = c.data.split(":", 2)
    if sel not in PICK:
        return await c.answer("Avval o'zingizga mos katakni belgilang.", show_alert=True)
    async with Session() as s:
        await T.agree(s, c.from_user.id, PICK[sel], "bot")
        await s.commit()
    await c.answer()
    await c.message.edit_text("✅ Rozilik qayd etildi. Shartlar: /shartlar")
    from app.bot import onboard
    await onboard._bump("consent")
    if arg == "new":
        return await onboard.ask_name(c.message, state)
    if arg == "apply":
        from app.bot.leads import apply_start
        return await apply_start(c.message, state, c.from_user.id)
    if arg == "savol":
        from app.bot.guest import _ask
        return await _ask(c.message, state, c.from_user.id)
    from app.bot.handlers import start                         # to'xtagan joyidan: odam /start ni o'zi qayta yozgandek
    m = c.message.model_copy(update={"from_user": c.from_user, "text": f"/start {arg}".strip()})
    await start(m.as_(bot), state, bot)


@router.message(Command("shartlar"))
async def show(m: Message) -> None:
    await m.answer(T.full_text())
