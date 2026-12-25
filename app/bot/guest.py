"""Tashqi foydalanuvchi bilan muloqot: bot vitrinasi (tavsif, buyruqlar), erkin yozilgan xabarga javob, markazga savol.

gs:test|info|ask — «Sizga qaysi biri kerak?» tugmalari
gsr:<tg>         — admin savolga javob yozadi, javob odamga bot orqali boradi (raqami ko'rsatilmaydi)
Savol matni bazada saqlanmaydi: u adminning Telegramiga nusxa bo'lib boradi.
"""
from __future__ import annotations

import logging
import time
from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (BotCommand, BotCommandScopeAllPrivateChats, CallbackQuery, InlineKeyboardButton as IB,
                           InlineKeyboardMarkup as IM, Message, WebAppInfo)

from app import services as S
from app.config import settings
from app.db.models import MocSeat, Setting
from app.db.session import Session
from app.logic import onboard as OB

router = Router(name="guest")
log = logging.getLogger(__name__)

SHORT = "Milliy sertifikat va attestatsiyaga tayyorgarlik: online imtihon, natija, xatolar tahlili. ELNUR EDU."
ABOUT = ("ELNUR EDU: imtihonga tayyorgarlik boti.\n\n"
         "• Online imtihon va eski imtihonlar arxivi\n"
         "• Ball, daraja va zaif mavzular tahlili\n"
         "• Maqsadingizgacha qancha ball qolgani\n"
         "• O'qituvchilar uchun attestatsiya bo'limi\n\n"
         "Boshlash uchun «Start» tugmasini bosing.")
COMMANDS = [("start", "Bosh sahifa"), ("kabinet", "Kabinetim"), ("imtihonlar", "Ochiq imtihonlar"), ("kurs", "Kursga yozilish"),
            ("aloqa", "Manzil va aloqa"), ("savol", "Markazga savol berish"), ("shartlar", "Shartlar va shaxsiy ma'lumot"),
            ("ochir", "Ma'lumotlarimni o'chirish")]
MAX_ASK, WINDOW = 5, 3600                                          # bir odamdan soatiga 5 ta savol
_ASKED: dict[int, list[float]] = {}


class Gs(StatesGroup):
    ask = State()
    answer = State()


async def setup_profile(bot: Bot) -> None:
    """Buyruqlar shaxsiy suhbatlar uchun qo'yiladi. Tavsif BotFather'da qo'lda yozilgan bo'lsa, tegilmaydi."""
    try:
        await bot.set_my_commands([BotCommand(command=a, description=b) for a, b in COMMANDS], scope=BotCommandScopeAllPrivateChats())
        if not (await bot.get_my_short_description()).short_description:
            await bot.set_my_short_description(SHORT)
        if not (await bot.get_my_description()).description:
            await bot.set_my_description(ABOUT)
    except Exception:
        log.exception("bot vitrinasi")


async def is_guest(tg: int) -> bool:
    async with Session() as s:
        who = await S.who_by_tg(s, tg)
    return not (who.staff or who.parent or who.student)


def menu_kb() -> IM:
    return IM(inline_keyboard=[[IB(text="📝 Test ishlash", callback_data="gs:test"), IB(text="✍️ Kursga yozilish", callback_data="obw:apply")],
                               [IB(text="📍 Manzil va aloqa", callback_data="gs:info"), IB(text="💬 Savol berish", callback_data="gs:ask")]])


async def offer(m: Message) -> None:
    """Erkin matn, rasm yoki ovozga javob: bot hech qachon jim qolmaydi."""
    await m.answer("Xabaringizni oldim. Sizga qaysi biri kerak?", reply_markup=menu_kb())


# ---------- test ishlash, kabinet, imtihonlar ----------
async def _tests(m: Message, tg: int, tab: str = "") -> None:
    """Kabineti bor odamga kabinet va o'quv yo'li; yo'q odamga avval ro'yxatdan o'tish."""
    from sqlalchemy import select
    from app.bot.cabinet import _uname, cabinet_url
    from app.bot.weblogin import site_url
    async with Session() as s:
        ready = await OB.has(s, tg) or (await s.execute(select(MocSeat.id).where(MocSeat.tg_id == tg).limit(1))).first()
    if not ready:
        from app.bot.onboard import welcome
        return await welcome(m)
    url, kb = cabinet_url(await _uname(m.bot)), []
    if url:
        kb.append([IB(text="🎓 Ochiq imtihonlar" if tab else "🏠 Kabinetni ochish",
                      web_app=WebAppInfo(url=url + (("&" if "?" in url else "?") + "tab=" + tab if tab else "")))])
    if site_url():
        kb.append([IB(text="📚 Darslar va testlar", web_app=WebAppInfo(url=site_url()))])
    if not kb:
        return await m.answer("Hozircha test sahifasi ochiq emas. Savolingiz bo'lsa, /savol bosing.")
    await m.answer("Ochiq imtihonlar va eski imtihonlar arxivi kabinetda, mavzular bo'yicha darslar o'quv yo'lida.", reply_markup=IM(inline_keyboard=kb))


async def _info(m: Message) -> None:
    async with Session() as s:
        row = await s.get(Setting, "site:info")
    await m.answer(info_text((row.value if row else None) or {}),
                   reply_markup=IM(inline_keyboard=[[IB(text="✍️ Kursga yozilish", callback_data="obw:apply"), IB(text="💬 Savol berish", callback_data="gs:ask")]]),
                   disable_web_page_preview=True)


def info_text(site: dict) -> str:
    """Faqat rahbar to'ldirgan bo'limlar chiqadi, bo'shi umuman ko'rinmaydi."""
    M, out = site.get("markaz") or {}, [f"📍 <b>{escape(settings.center_name)}</b>"]
    if M.get("haqida"):
        out.append(escape(M["haqida"]))
    rows = [("Manzil", "manzil"), ("Ish vaqti", "vaqt"), ("Telefon", "telefon"), ("Telegram", "telegram")]
    lines = [f"<b>{a}:</b> {escape(M[k])}" for a, k in rows if M.get(k)]
    if M.get("xarita"):
        lines.append(f'<a href="{escape(M["xarita"], quote=True)}">Xaritada ochish</a>')
    if lines:
        out.append("\n".join(lines))
    if site.get("kurs"):
        out.append("<b>Kurslar</b>\n" + "\n".join("• " + escape(", ".join(x for x in (k["nomi"], k.get("kimga"), k.get("kunlar"), k.get("narx")) if x)) for k in site["kurs"][:20]))
    if site.get("ustoz"):
        out.append("<b>Ustozlar</b>\n" + "\n".join("• " + escape(", ".join(x for x in (u["ism"], u.get("fan")) if x)) for u in site["ustoz"][:20]))
    if len(out) == 1:
        out.append("Manzil va aloqani administrator aytadi. Savol yozing yoki kursga ariza qoldiring, siz bilan bog'lanadi.")
    text = "\n\n".join(out)
    return text if len(text) <= 4000 else "\n\n".join(out[:3])[:3900]


async def _ask(m: Message, state: FSMContext, tg: int) -> None:
    from app.bot import terms
    if await terms.needs(tg):
        return await terms.ask(m, "savol")
    await state.clear()
    await state.set_state(Gs.ask)
    await m.answer("💬 Savolingizni bitta xabarda yozing. Rasm yoki ovozli xabar ham bo'ladi.\nAdministrator javobi shu yerga keladi.",
                   reply_markup=IM(inline_keyboard=[[IB(text="Bekor", callback_data="gs:no")]]))


@router.callback_query(F.data.startswith("gs:"))
async def pick(c: CallbackQuery, state: FSMContext) -> None:
    k = c.data.split(":")[1]
    await c.answer()
    if k == "test":
        await _tests(c.message, c.from_user.id)
    elif k == "info":
        await _info(c.message)
    elif k == "ask":
        await _ask(c.message, state, c.from_user.id)
    else:
        await state.clear()
        await c.message.edit_text("Bekor qilindi.")


@router.message(Command("kabinet", "imtihonlar"))
async def cmd_cabinet(m: Message, state: FSMContext, bot: Bot) -> None:
    if not await is_guest(m.from_user.id):
        from app.bot.handlers import any_command
        return await any_command(m, state)
    await state.clear()
    await _tests(m, m.from_user.id, "moc" if (m.text or "").startswith("/imtihonlar") else "")


@router.message(Command("aloqa"))
async def cmd_info(m: Message, state: FSMContext) -> None:
    await state.clear()
    await _info(m)


@router.message(Command("kurs"))
async def cmd_apply(m: Message, state: FSMContext) -> None:
    from app.bot.leads import apply_button
    await apply_button(m, state)


@router.message(Command("savol"))
async def cmd_ask(m: Message, state: FSMContext) -> None:
    await _ask(m, state, m.from_user.id)


# ---------- savol → admin → javob ----------
def _too_many(tg: int) -> bool:
    t = time.time()
    lst = [x for x in _ASKED.get(tg, []) if t - x < WINDOW]
    _ASKED[tg] = lst
    if len(lst) >= MAX_ASK:
        return True
    lst.append(t)
    return False


@router.message(Gs.ask, ~F.text.startswith("/"))
async def got_ask(m: Message, state: FSMContext, bot: Bot) -> None:
    if not (m.text or m.photo or m.voice or m.document or m.video):
        return await m.answer("Savolni matn, rasm yoki ovozli xabar qilib yuboring.")
    await state.clear()
    if _too_many(m.from_user.id):
        return await m.answer("Bir soatda 5 tagacha savol yuboriladi. Birozdan keyin qayta yozing.")
    async with Session() as s:
        prof = await OB.get(s, m.from_user.id)
        to = [x.tg_id for x in await S.staff_with_role(s, "admin") if x.tg_id] or [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
    name, n = escape((prof or {}).get("name") or m.from_user.full_name or "Ismi yo'q"), 0
    for a in dict.fromkeys(to):
        try:
            await bot.send_message(a, f"💬 <b>Botdan savol</b>\n{name}")
            await m.copy_to(a, reply_markup=IM(inline_keyboard=[[IB(text="✍️ Javob yozish", callback_data=f"gsr:{m.from_user.id}")]]))
            n += 1
        except Exception:
            log.warning("savol yetkazilmadi")
    if not n:
        return await m.answer("Savol hozir yetib bormadi. Birozdan keyin qayta yuboring yoki kursga ariza qoldiring.", reply_markup=menu_kb())
    await m.answer("✅ Savolingiz markazga yetkazildi. Javob shu yerga keladi.")


@router.callback_query(F.data.startswith("gsr:"))
async def answer_start(c: CallbackQuery, state: FSMContext) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
    if not (who.staff and who.staff.current_role in ("admin", "rahbar")):
        return await c.answer("Faqat admin yoki rahbar.", show_alert=True)
    await c.answer()
    await state.clear()
    await state.set_state(Gs.answer)
    await state.update_data(gsto=int(c.data.split(":")[1]))
    await c.message.reply("Javobni yozing, odamga bot nomidan boradi.", reply_markup=IM(inline_keyboard=[[IB(text="Bekor", callback_data="gs:no")]]))


@router.message(Gs.answer, ~F.text.startswith("/"))
async def answer_send(m: Message, state: FSMContext, bot: Bot) -> None:
    to = (await state.get_data()).get("gsto")
    await state.clear()
    try:
        await bot.send_message(to, "✉️ <b>Markazdan javob</b>")
        await m.copy_to(to, reply_markup=IM(inline_keyboard=[[IB(text="💬 Yana savol berish", callback_data="gs:ask")]]))
    except Exception:
        return await m.answer("Javob yetib bormadi: odam botni to'xtatgan bo'lishi mumkin.")
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        others = [x.tg_id for x in await S.staff_with_role(s, "admin") if x.tg_id and x.tg_id != m.from_user.id]
        await S.audit(s, who.staff, "savolga_javob")
        await s.commit()
    await m.answer("✅ Javob yuborildi.")
    from app.bot.notify import send
    name = escape(who.staff.full_name if who.staff else "")
    for a in dict.fromkeys(others):
        await send(bot, a, f"💬 Botdan kelgan savolga {name} javob berdi.")
