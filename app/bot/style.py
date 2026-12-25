"""Bot xabarlarining umumiy ko'rinishi: bitta xabar qolipi va qaror tugmalarining rangi.

`xabar` — oila va qatnashchiga boradigan xabar: sarlavha, kimga tegishli, asosiy natija, izoh. Hisob-kitob bu yerda yo'q.
`Colors` — yuborilayotgan inline tugmalarga rang: tasdiqlash yashil, rad etish va o'chirish qizil. Ro'yxatdagi belgilar
(masalan «✅ Fizika», «❌ Aliyev Vali») qaror emas, ular rangsiz qoladi.
"""
from __future__ import annotations

import re
from html import escape

from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.types import InlineKeyboardMarkup

_GO = ("tasdiqla", "ha,", "ha ", "ha—", "saqla", "yubor", "ruxsat", "yaratish", "qabul", "yozilaman", "yakunla", "roziman", "to'liq qabul", "so'rovni yubor", "tugatdim")
_NO = ("rad ", "bekor", "o'chir", "ha, o'chir", "ha, sinov", "olib tashla", "tozala", "nazoratni bekor", "guruhni o'chir", "kitob o'chir", "kutubxonadan olib", "saytdan ol",
       "vazifani bekor", "so'rovni bekor", "yo'q")


def style_of(text: str) -> str | None:
    m = re.match(r"^(✅|❌|🗑)\s*(.+)$", (text or "").strip())
    if not m:
        return None
    w = m[2].lower().replace("‘", "'").replace("’", "'")
    if m[1] == "✅":
        if w.startswith(("ha, o'chir", "ha, bekor")):
            return "danger"
        return "success" if w in ("ha", "tayyor") or w.startswith(_GO) else None
    return "danger" if w == "rad" or w.startswith(_NO) or m[1] == "🗑" and "olib tashlash" in w else None


def paint(kb: InlineKeyboardMarkup) -> InlineKeyboardMarkup:
    """Rang bor tugmalarning nusxasi; `style` maydonini aiogram 3.13 bilmaydi, lekin Telegramga o'zgarishsiz uzatadi."""
    rows = [[b.model_copy(update={"style": st}) if (st := style_of(b.text)) and not getattr(b, "style", None) else b for b in r] for r in kb.inline_keyboard]
    return InlineKeyboardMarkup(inline_keyboard=rows)


class Colors(BaseRequestMiddleware):
    async def __call__(self, make_request, bot, method):
        kb = getattr(method, "reply_markup", None)
        if isinstance(kb, InlineKeyboardMarkup):
            method = method.model_copy(update={"reply_markup": paint(kb)})
        return await make_request(bot, method)


def xabar(icon: str, title: str, who: str = "", main: str = "", lines: list[str] | tuple = (), note: str = "") -> str:
    """Bir xil tartib: sarlavha → kim va qayer → asosiy raqam yoki natija → tafsilot → izoh. Bo'sh qism tashlab ketiladi.
    `who` oddiy matn (ism, guruh), qolganlari tayyor HTML."""
    head = f"{icon} <b>{title}</b>" + (f"\n{escape(who, quote=False)}" if who else "")
    body = "\n".join(x for x in (f"<b>{main}</b>" if main else "", *lines) if x)
    return "\n\n".join(x for x in (head, body, note) if x)


def fam_kb(tab: str = "", text: str = "🏠 Kabinetda ko'rish"):
    """Oila kabinetini kerakli bo'limda ochadigan bitta tugma (HTTPS manzil bo'lmasa — tugmasiz)."""
    from aiogram.types import InlineKeyboardButton as IB, WebAppInfo
    from app.family_api import family_url
    url = family_url()
    return InlineKeyboardMarkup(inline_keyboard=[[IB(text=text, web_app=WebAppInfo(url=url + (f"?tab={tab}" if tab else "")))]]) if url else None
