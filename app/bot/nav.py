"""⬅️ Orqaga — hamma inline menyularda.

Qanday ishlaydi: xabar tugma orqali tahrirlanganda (edit_text) oldingi ko'rinish xotirada saqlanadi.
Yangi ko'rinishga avtomatik «⬅️ Orqaga» tugmasi qo'shiladi (agar o'zida orqaga tugmasi bo'lmasa) va bosilganda
oldingi ko'rinish aynan tiklanadi. Bir xabarda 12 qadamgacha ketma-ket orqaga qaytish mumkin.
Faqat xotirada (qayta ishga tushsa tarix tozalanadi — «eskirgan» deb xabar beradi). Xato bo'lsa — hech narsani buzmaydi.
"""
from __future__ import annotations

import logging
from collections import OrderedDict
from contextvars import ContextVar

from aiogram import F, Router
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.fsm.context import FSMContext
from aiogram.methods import EditMessageReplyMarkup, EditMessageText
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM

log = logging.getLogger("nav")
router = Router()
DEPTH, MAX_MSGS = 12, 4000
BACK_CB = "nav:b"
_store: OrderedDict[tuple, dict] = OrderedDict()
_skip: ContextVar[bool] = ContextVar("nav_skip", default=False)


def _entry(key: tuple) -> dict:
    e = _store.get(key)
    if e is None:
        e = _store[key] = {"cur": None, "stack": []}
        while len(_store) > MAX_MSGS:
            _store.popitem(last=False)
    else:
        _store.move_to_end(key)
    return e


def has_back(markup: IM | None) -> bool:
    for row in (markup.inline_keyboard if isinstance(markup, IM) else []):
        for b in row:
            if (b.callback_data or "").startswith("nav:") or any(w in (b.text or "") for w in ("Orqaga", "qaytish", "Kartaga", "Bekor")):
                return True
    return False


def with_back(markup: IM | None, depth: int) -> IM | None:
    if depth <= 0 or not isinstance(markup, IM) or has_back(markup):
        return markup
    return IM(inline_keyboard=[list(r) for r in markup.inline_keyboard] + [[IB(text="⬅️ Orqaga", callback_data=BACK_CB)]])


def snapshot(chat_id: int, message_id: int, text: str | None, markup: IM | None) -> None:
    """Tugma bosilganda xabarning joriy ko'rinishini eslab qoladi (birinchi marta)."""
    if text is None:
        return
    e = _entry((chat_id, message_id))
    if e["cur"] is None:
        e["cur"] = (text, markup)


def prep(method) -> None:
    """Tahrirlashdan oldin: oldingi ko'rinishni stekka qo'shadi va yangisiga «Orqaga» tugmasini qo'shadi."""
    if getattr(method, "inline_message_id", None) or method.chat_id is None or method.message_id is None:
        return
    key = (int(method.chat_id) if str(method.chat_id).lstrip("-").isdigit() else method.chat_id, method.message_id)
    e = _entry(key)
    cur = e["cur"]
    if isinstance(method, EditMessageText):
        new_text, new_markup = method.text, method.reply_markup
        if cur is not None and new_text != cur[0]:                   # boshqa ekran — eskisini saqlaymiz
            e["stack"].append(cur)
            del e["stack"][:-DEPTH]
    else:
        new_text, new_markup = (cur[0] if cur else None), method.reply_markup   # faqat tugmalar o'zgardi — bir ekran
    if new_text is None:
        return
    e["cur"] = (new_text, new_markup)
    wb = with_back(new_markup, len(e["stack"]))
    if wb is not new_markup:
        method.reply_markup = wb


def restore(chat_id: int, message_id: int):
    """«Orqaga»: (matn, tugmalar) yoki None (tarix yo'q)."""
    e = _store.get((chat_id, message_id))
    if not e or not e["stack"]:
        return None
    text, markup = e["stack"].pop()
    e["cur"] = (text, markup)
    return text, with_back(markup, len(e["stack"]))


class NavMW(BaseRequestMiddleware):
    async def __call__(self, make_request, bot, method):
        if not _skip.get() and isinstance(method, (EditMessageText, EditMessageReplyMarkup)):
            try:
                prep(method)
            except Exception:
                log.exception("nav prep")
        return await make_request(bot, method)


async def snap_middleware(handler, event: CallbackQuery, data):
    try:
        m = event.message
        if m is not None and getattr(m, "text", None) is not None and not (event.data or "").startswith("nav:"):
            snapshot(m.chat.id, m.message_id, m.html_text, m.reply_markup)
    except Exception:
        log.exception("nav snapshot")
    return await handler(event, data)


@router.callback_query(F.data == BACK_CB)
async def go_back(c: CallbackQuery, state: FSMContext) -> None:
    m = c.message
    r = restore(m.chat.id, m.message_id) if m else None
    if not r:
        await c.answer("Orqaga qaytish eskirgan — menyudan qayta boshlang.", show_alert=True)
        return
    await state.set_state(None)                    # yarim qolgan kiritish bekor; ma'lumotlar saqlanadi
    token = _skip.set(True)
    try:
        await m.edit_text(r[0], reply_markup=r[1])
    except Exception:
        log.exception("nav restore")
    finally:
        _skip.reset(token)
    await c.answer()


def setup(dp, bot) -> None:
    dp.callback_query.outer_middleware(snap_middleware)
    bot.session.middleware(NavMW())
