"""Rahbar qarorlari uchun yagona kirish nuqtasi (bot tugmalari ham, Mini App ham shu yerdan o'tadi)."""
from __future__ import annotations

from aiogram import Bot


async def handover(bot: Bot, tg: int, hid: int, ok: bool) -> dict:
    from app.bot.cash import decide_handover
    return await decide_handover(bot, tg, hid, ok)


async def advance(bot: Bot, tg: int, pid: int, ok: bool, method: str = "naqd") -> dict:
    from app.bot.salary import decide_advance
    return await decide_advance(bot, tg, pid, ok, method)


async def salary_request(bot: Bot, tg: int, pid: int, ok: bool, method: str = "naqd") -> dict:
    """Xodimning oylik so'rovi: tasdiq — oylikni beradi (give_salary), rad — so'rovni yopadi."""
    from sqlalchemy import select
    from app.bot import salary as SAL
    from app.db.models import Payout, Payroll
    from app.db.session import Session
    if not ok:
        return await SAL.reject_salary_request(bot, tg, pid)
    async with Session() as s:
        rq = await s.get(Payout, pid)
        if not rq or rq.kind != "oylik_sorov" or rq.status != "kutilmoqda":
            return {"err": "Allaqachon hal qilingan."}
        pr = (await s.execute(select(Payroll).where(Payroll.staff_id == rq.staff_id, Payroll.month == rq.month))).scalar_one_or_none()
    if not pr:
        return {"err": "Oylik hisobi topilmadi."}
    return await SAL.give_salary(bot, tg, pr.id, method)


async def expense(bot: Bot, tg: int, eid: int, ok: bool, topup: bool = False) -> dict:
    from app.bot.finance import decide_expense
    return await decide_expense(bot, tg, eid, ok, topup)
