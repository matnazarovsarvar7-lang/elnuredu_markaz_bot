"""Rahbar qarorlari uchun yagona kirish nuqtasi (bot tugmalari ham, Mini App ham shu yerdan o'tadi)."""
from __future__ import annotations

from aiogram import Bot


async def handover(bot: Bot, tg: int, hid: int, ok: bool) -> dict:
    from app.bot.cash import decide_handover
    return await decide_handover(bot, tg, hid, ok)


async def advance(bot: Bot, tg: int, pid: int, ok: bool, method: str = "naqd") -> dict:
    from app.bot.salary import decide_advance
    return await decide_advance(bot, tg, pid, ok, method)


async def expense(bot: Bot, tg: int, eid: int, ok: bool, topup: bool = False) -> dict:
    from app.bot.finance import decide_expense
    return await decide_expense(bot, tg, eid, ok, topup)
