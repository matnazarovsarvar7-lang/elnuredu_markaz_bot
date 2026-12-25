"""Kirish eshigi (8-bosqich): salomlashuv → 🚀 Boshlash → rozilik → ism → telefon → kabinet.

- Yangi foydalanuvchi birinchi soniyadan «farzandingiz o'qiydimi?» deb so'ralmaydi — avval jozibali tanishuv.
- Telefon markaz ro'yxatida topilsa (xodim / ota-ona / o'quvchi) — o'z roli menyusi ochiladi.
- Topilmasa — umumiy profil yaratiladi va kabinet (imtihonsiz ham) ochiladi.
- Shaxsiy ma'lumot: faqat ism va telefon; shartlarga rozilik (app/bot/terms.py) oldin so'raladi; /ochir bilan o'chiriladi.
"""
from __future__ import annotations

import logging
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (CallbackQuery, FSInputFile, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, KeyboardButton,
                           MenuButtonWebApp, Message, ReplyKeyboardMarkup, ReplyKeyboardRemove, WebAppInfo)
from aiogram.filters import Command
from sqlalchemy import select

from app import services as S
from app.bot import keyboards as K
from app.config import settings
from app.db.models import Moc, MocSeat
from app.db.session import Session
from app.logic import onboard as OB
from app.logic import terms as T

router = Router(name="onboard")
log = logging.getLogger(__name__)


class Ob(StatesGroup):
    name = State()
    phone = State()


WELCOME = (f"✨ <b>{settings.center_name}</b>\n\n"
           "Imtihonga tayyorgarlik — aniq maqsad, aniq reja, aniq natija.\n\n"
           "• 🎯 maqsadingizni belgilaysiz — har natija unga solishtiriladi\n"
           "• 📊 imtihon natijangiz va xatolaringiz tahlili — faqat o'zingizga\n"
           "• 🏆 sertifikat, mashq arxivi, do'st taklifi uchun mukofot\n\n"
           "Boshlaymizmi? Bu 1 daqiqa.")

BANNER = Path(__file__).resolve().parents[1] / "assets" / "salom.jpg"
_BANNER: dict[str, str] = {}                                    # bir marta yuklanadi, keyin Telegramdagi nusxasi ishlatiladi


async def _bump(step: str) -> None:
    try:
        async with Session() as s:
            await OB.bump(s, step)
            await s.commit()
    except Exception:
        log.exception("funnel")


async def welcome(m: Message) -> None:
    await _bump("start")
    kb = IM(inline_keyboard=[[IB(text="🚀 Boshlash", callback_data="obw:go")]])
    try:                                                        # rasm yuborilmasa ham salom matni boradi
        r = await m.answer_photo(_BANNER.get("id") or FSInputFile(BANNER), caption=WELCOME, reply_markup=kb)
        if getattr(r, "photo", None):
            _BANNER["id"] = r.photo[-1].file_id
    except Exception:
        log.exception("banner")
        await m.answer(WELCOME, reply_markup=kb)


async def open_cabinet(m: Message, bot: Bot, name: str, first: bool = False) -> None:
    """Bitta asosiy tugma: savollar, darslar, imtihon va natija bitta joyda ochiladi. Shaxsiy menyu tugmasi ham shunga olib boradi."""
    from app.bot.weblogin import app_url
    url = app_url()
    kb = []
    if url:
        kb.append([IB(text="🚀 Boshlash" if first else "▶️ Davom etish", web_app=WebAppInfo(url=url))])
        try:
            await bot.set_chat_menu_button(chat_id=m.chat.id, menu_button=MenuButtonWebApp(text="Ochish", web_app=WebAppInfo(url=url)))
        except Exception:
            log.exception("menu button")
    async with Session() as s:                                    # chek va holat botda: faqat tugamagan imtihoni bor odamga
        if (await s.execute(select(MocSeat.id).join(Moc, Moc.id == MocSeat.moc_id)
                            .where(MocSeat.tg_id == m.chat.id, Moc.status == "tayyor").limit(1))).first():
            kb.append([IB(text="🎓 Yozilgan imtihonim", callback_data="onmy")])
    text = (f"✅ Tanishdik, <b>{name}</b>!\n\nSizga nima kerakligini birga aniqlaymiz: bir necha qisqa savol, 1 daqiqa.\n\n"
            "Keyin o'zingizga mos darsdan boshlaysiz." if first else f"👋 Qaytganingiz bilan, <b>{name}</b>!\n\nTo'xtagan joyingizdan davom etasiz.")
    await m.answer(text, reply_markup=IM(inline_keyboard=kb) if kb else None)


async def entry(m: Message, bot: Bot) -> bool:
    """/start (roli yo'q foydalanuvchi): profil bor — kabinet; yo'q — salomlashuv. Imtihon ro'yxati o'zgarmaydi."""
    async with Session() as s:
        prof = await OB.get(s, m.from_user.id)
        agreed = await T.get(s, m.from_user.id)
    if prof and not agreed:                                   # shartlar kengaytirilgan: avval kirganlardan ham bir marta so'raladi
        from app.bot.terms import ask
        await ask(m)
        return True
    if prof:
        await m.answer("🏠", reply_markup=ReplyKeyboardRemove())
        await open_cabinet(m, bot, prof["name"])
        return True
    from app.bot.online import guest_home
    if await guest_home(m):
        return True
    await m.answer("✨", reply_markup=ReplyKeyboardRemove())
    await welcome(m)
    return True


@router.callback_query(F.data.in_(("obw:go", "obw:ok")))              # obw:ok — eski xabarlardagi «Roziman» tugmasi
async def go(c: CallbackQuery, state: FSMContext) -> None:
    from app.bot import terms
    await c.answer()
    await _bump("go")
    await c.message.edit_reply_markup(reply_markup=None)
    if await terms.needs(c.from_user.id):
        return await terms.ask(c.message, "new")
    await ask_name(c.message, state)


async def ask_name(m: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(Ob.name)
    await m.answer("✍️ <b>Ism va familiyangizni</b> yozing.\nMasalan: <i>Aliyev Vali</i>", reply_markup=ReplyKeyboardRemove())


@router.message(Ob.name, F.text, ~F.text.startswith("/"))
async def got_name(m: Message, state: FSMContext) -> None:
    name = OB.clean_name(m.text)
    if not name:
        return await m.answer("Ism va familiyani to'liq, harflar bilan yozing. Masalan: <i>Aliyev Vali</i>")
    await state.update_data(obname=name)
    await state.set_state(Ob.phone)
    await _bump("name")
    await m.answer(f"Tanishganimizdan xursandman, <b>{name}</b>! 🤝\n\n📱 Endi telefon raqamingizni pastdagi tugma orqali "
                   "yuboring. U markaz siz bilan bog'lanishi uchun kerak, boshqa qatnashchilarga ko'rinmaydi.",
                   reply_markup=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📱 Raqamni yuborish", request_contact=True)]],
                                                    resize_keyboard=True, one_time_keyboard=True))


@router.message(Ob.phone, F.contact)
async def got_phone(m: Message, state: FSMContext, bot: Bot) -> None:
    if m.contact.user_id != m.from_user.id:
        return await m.answer("Iltimos, o'zingizning raqamingizni tugma orqali yuboring.")
    name = (await state.get_data()).get("obname")
    await state.clear()
    if not name:
        return await m.answer("Jarayon eskirgan — /start bosing.", reply_markup=ReplyKeyboardRemove())
    phone = S.norm_phone(m.contact.phone_number) or m.contact.phone_number
    async with Session() as s:
        who = await S.link_by_phone(s, m.from_user.id, phone)
        await OB.save(s, m.from_user.id, name, phone)
        await OB.bump(s, "phone")
        await OB.bump(s, "done")
        await s.commit()
    await m.answer("✅", reply_markup=ReplyKeyboardRemove())
    if who.staff or who.parent or who.student:             # markaz ro'yxatida bor — o'z roli menyusi
        from app.bot.handlers import show_menu
        if who.parent and not any(c.consent_at for c in who.parent.children):
            await m.answer("Farzandingiz ma'lumotlari (davomat, to'lov, baholar) markaz tomonidan saqlanadi va "
                           "faqat siz, farzandingiz va markaz xodimlariga ko'rinadi. Rozimisiz?",
                           reply_markup=K.consent_kb())
        await show_menu(m, who)
        if who.staff:
            from app.bot.golive import welcome_new_staff
            await welcome_new_staff(bot, who.staff)
        return
    await open_cabinet(m, bot, name, first=True)


@router.message(Ob.phone)
async def phone_text(m: Message) -> None:
    await m.answer("Iltimos, «📱 Raqamni yuborish» tugmasini bosing.")


@router.callback_query(F.data == "obw:apply")
async def apply(c: CallbackQuery, state: FSMContext) -> None:
    await c.answer()
    from app.bot import terms
    from app.bot.leads import apply_start
    if await terms.needs(c.from_user.id):
        return await terms.ask(c.message, "apply")
    await apply_start(c.message, state, c.from_user.id)


@router.message(Command("ochir"))
async def erase_ask(m: Message) -> None:
    await m.answer("🗑 Profilingiz, maqsad, rasm, mavzu natijalari, Nur va kurs arizangizdagi ism va raqam o'chiriladi.\n"
                   "Imtihon natijalari, sertifikat va to'lov yozuvlari markazda qoladi.\nDavom etamizmi?", reply_markup=IM(inline_keyboard=[
                       [IB(text="Ha, o'chirish", callback_data="obw:del")], [IB(text="Bekor", callback_data="obw:no")]]))


@router.callback_query(F.data == "obw:del")
async def erase_do(c: CallbackQuery) -> None:
    async with Session() as s:
        n = await OB.erase(s, c.from_user.id)
        await s.commit()
    await c.answer()
    await c.message.edit_text(f"✅ O'chirildi ({n} ta yozuv). Qayta boshlash uchun /start.")


@router.callback_query(F.data == "obw:no")
async def erase_no(c: CallbackQuery) -> None:
    await c.answer()
    await c.message.edit_text("Bekor qilindi.")


@router.message(Command("voronka"))
async def funnel_view(m: Message) -> None:
    """Rahbar uchun: kirish eshigidan necha kishi qayerga yetdi (shaxsiy ma'lumotsiz)."""
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        st = who.staff
        if not st or (st.current_role or (st.role_list() or [""])[0]) != "rahbar":
            return
        f = await OB.funnel(s)
        d = await OB.results(s)
    names = {"start": "Botga kirdi", "go": "«Boshlash» bosdi", "consent": "Rozilik berdi", "name": "Ism yozdi",
             "phone": "Raqam yubordi", "done": "Profil tayyor"}
    base = f["start"] or 1
    await m.answer("📈 <b>Kirish voronkasi</b>\n\n" + "\n".join(
        f"{names[k]}: <b>{f[k]}</b> ({round(100 * f[k] / base)}%)" for k in OB.STEPS)
        + "\n\n<b>Keyingi qadamlar</b> (markaz o'quvchilari ham kiradi)\n" + "\n".join(f"{t}: <b>{d[k]}</b>" for k, t in OB.RESULTS.items()))
