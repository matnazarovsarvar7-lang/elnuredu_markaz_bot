"""Saytga kirishni botda tasdiqlash (/start w<kod>) va /sayt buyrug'i."""
from __future__ import annotations

import random
from datetime import datetime

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message, WebAppInfo
from sqlalchemy import select

from app.config import settings
from app.db.models import WebLogin
from app.db.session import Session

router = Router(name="weblogin")
OLD = "⌛ Bu kirish kodi eskirgan. Saytda «Kirish» tugmasini qaytadan bosing."


def site_url() -> str:
    return f"https://{settings.print_host}/" if settings.print_host else ""


def app_url(page: str = "bugun") -> str:
    """Bot ichidan ochiladigan yagona kirish: tanlovi yo'q odamga savollar, boriga «Davom etish» chiqadi."""
    return site_url() + "?p=" + page if site_url() else ""


async def confirm_start(m: Message, arg: str) -> bool:
    code = arg[1:]
    if len(code) != 16 or not all(ch in "0123456789abcdef" for ch in code):
        return False
    async with Session() as s:
        x = await s.get(WebLogin, code)
    if not x or x.status != "yangi" or x.expires_at < datetime.now():
        await m.answer(OLD)
        return True
    nums = {x.num}
    while len(nums) < 3:
        nums.add(random.randint(10, 99))
    row = [IB(text=str(n), callback_data=f"wlg:{code}:{n}") for n in random.sample(sorted(nums), 3)]
    await m.answer("🔐 <b>Saytga kirish</b>\n\nSayt ekranida qaysi raqam turibdi? Shuni bosing.\n\n"
                   "Saytni o'zingiz ochmagan bo'lsangiz yoki havolani birov yuborgan bo'lsa, raqam bosmang.",
                   reply_markup=IM(inline_keyboard=[row, [IB(text="❌ Bu men emasman", callback_data=f"wlg:{code}:0")]]))
    return True


@router.callback_query(F.data.startswith("wlg:"))
async def choose(c: CallbackQuery) -> None:
    _, code, n = c.data.split(":")
    async with Session() as s:
        x = (await s.execute(select(WebLogin).where(WebLogin.code == code).with_for_update())).scalar_one_or_none()
        if not x or x.status != "yangi" or x.expires_at < datetime.now():
            await c.answer()
            await c.message.edit_text(OLD)
            return
        ok = int(n) == x.num
        x.status = "ok" if ok else "rad"
        if ok:
            x.tg_id, x.name = c.from_user.id, (c.from_user.full_name or "")[:80]
        await s.commit()
    await c.answer()
    await c.message.edit_text("✅ Kirdingiz. Saytga qayting, u o'zi ochiladi." if ok else
                              "❌ Kirish bekor qilindi. Kerak bo'lsa, saytda «Kirish» tugmasini qaytadan bosing.")


@router.message(Command("sayt"))
async def site_cmd(m: Message) -> None:
    url = site_url()
    if not url:
        await m.answer("Sayt manzili hali sozlanmagan.")
        return
    await m.answer("📚 <b>O'quv yo'li</b>\n\nMatematika, fizika va biologiya mavzulari tartib bilan. Natijangiz saqlanadi va "
                   "faqat o'zingizga ko'rinadi.",
                   reply_markup=IM(inline_keyboard=[[IB(text="📚 Bot ichida ochish", web_app=WebAppInfo(url=url))],
                                                    [IB(text="🌐 Brauzerda ochish", url=url)]]))
