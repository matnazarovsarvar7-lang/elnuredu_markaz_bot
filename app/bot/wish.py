"""Yo'q fanni kutayotganlar: fan qo'shilgan kuni botdan bir marta xabar. Tanlov saytdagi kirish yo'lida (Setting `wish:<tg>`)."""
from __future__ import annotations

from collections import Counter

from aiogram import Bot
from aiogram.types import InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, WebAppInfo
from sqlalchemy import select

from app.db.models import Setting
from app.db.session import Session


async def wish_job(bot: Bot) -> int:
    from app import learn_api as LA
    from app.bot.notify import send
    from app.bot.weblogin import site_url
    if not site_url():
        return 0
    todo = []
    async with Session() as s:
        rows = (await s.execute(select(Setting).where(Setting.key.like("wish:%")))).scalars().all()
        have = {x["f"] for x in await LA._ways(s, (await LA._tracks(s))[1])} if any((r.value or {}).get("list") for r in rows) else set()
        for r in rows:
            l = (r.value or {}).get("list", [])
            if new := [f for f in l if f in have]:
                r.value = {"list": [f for f in l if f not in have]}
                todo.append((int(r.key.split(":")[1]), new))
        await s.commit()
    n = 0
    for tg, new in todo:
        n += await send(bot, tg, f"🎉 <b>{', '.join(new)}</b> qo'shildi.\n\nSiz kutgan fan tayyor. Boshlaysizmi?",
                        reply_markup=IM(inline_keyboard=[[IB(text="🚀 Boshlash", web_app=WebAppInfo(url=site_url() + "?p=boshla"))]]))
    return n


async def wanted(s) -> list[tuple[str, int]]:
    """Rahbar uchun: qaysi fanni necha kishi kutyapti."""
    c = Counter(f for v in (await s.execute(select(Setting.value).where(Setting.key.like("wish:%")))).scalars() for f in (v or {}).get("list", []))
    return c.most_common()
