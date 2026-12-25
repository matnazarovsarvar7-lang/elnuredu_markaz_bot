"""O'quv yo'lidagi takrorlash eslatmasi: vaqti kelgan mavzusi bor odamga botdan qisqa xabar.

3 kunda bir martadan ko'p emas; ketma-ket 3 ta eslatmadan keyin ham takrorlamasa, to'xtaydi (takrorlasa, yana davom etadi).
/eslatma yoki xabardagi tugma bilan o'chiriladi. Holat: Setting `rev:<tg>` = {off, at, n}; /ochir bilan o'chadi.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message, WebAppInfo
from sqlalchemy import func, select

from app.db.models import LearnProgress, LearnQuestion, LearnRun, LearnTopic, Setting
from app.db.session import Session

router = Router(name="revise")
EVERY, STOP = 3, 3


async def _put(s, tg: int, v: dict) -> None:
    row = await s.get(Setting, f"rev:{tg}")
    if row:
        row.value = v
    else:
        s.add(Setting(key=f"rev:{tg}", value=v))


async def due(s, today: date) -> dict[int, list[str]]:
    """{odam: takrorlanadigan mavzular nomi}. Savoli bor mavzulargina hisobga olinadi."""
    has_q = select(LearnQuestion.topic).where(LearnQuestion.active)
    rows = (await s.execute(select(LearnProgress.tg_id, LearnTopic.title).join(LearnTopic, LearnTopic.code == LearnProgress.topic)
                            .where(LearnProgress.rev_due <= today, LearnTopic.active, LearnProgress.topic.in_(has_q)).order_by(LearnProgress.rev_due, LearnProgress.id))).all()
    out: dict[int, list[str]] = {}
    for tg, t in rows:
        out.setdefault(tg, []).append(t)
    return out


async def revise_job(bot: Bot, today: date | None = None) -> int:
    from html import escape
    from app.bot.notify import send
    from app.bot.weblogin import site_url
    today, sent = today or date.today(), 0
    if not site_url():
        return 0
    async with Session() as s:
        people = await due(s, today)
    for tg, topics in people.items():
        async with Session() as s:
            row = await s.get(Setting, f"rev:{tg}")
            v = dict(row.value or {}) if row else {}
            if v.get("off"):
                continue
            if v.get("at"):
                at = date.fromisoformat(v["at"])
                if today - at < timedelta(days=EVERY):
                    continue
                back = (await s.execute(select(func.count(LearnRun.id)).where(LearnRun.tg_id == tg, LearnRun.kind == "takror",
                                                                              LearnRun.finished_at >= datetime.combine(at, datetime.min.time())))).scalar()
                if back:
                    v["n"] = 0
            if v.get("n", 0) >= STOP:
                continue
            await _put(s, tg, {**v, "at": today.isoformat(), "n": v.get("n", 0) + 1})
            await s.commit()
        names = "\n".join("• " + escape(x) for x in topics[:3]) + (f"\n• yana {len(topics) - 3} ta" if len(topics) > 3 else "")
        sent += await send(bot, tg, f"🔁 <b>Takrorlash vaqti keldi</b>\n{names}\n\nBir necha savol yechsangiz, mavzu esdan chiqmaydi.",
                           reply_markup=IM(inline_keyboard=[[IB(text="Takrorlashni boshlash", web_app=WebAppInfo(url=site_url() + "?p=takror"))],
                                                            [IB(text="🔕 Eslatmasin", callback_data="rvoff")]]))
    return sent


async def _toggle(tg: int, off: bool | None = None) -> bool:
    async with Session() as s:
        row = await s.get(Setting, f"rev:{tg}")
        now = bool(row and (row.value or {}).get("off"))
        off = (not now) if off is None else off
        await _put(s, tg, {"off": True} if off else {})
        await s.commit()
    return off


@router.callback_query(F.data == "rvoff")
async def stop(c: CallbackQuery) -> None:
    await _toggle(c.from_user.id, True)
    await c.answer("Eslatma o'chirildi")
    await c.message.edit_reply_markup(reply_markup=None)
    await c.message.answer("🔕 Takrorlash eslatmasi o'chirildi. Yana yoqish: /eslatma")


@router.message(Command("eslatma"))
async def switch(m: Message) -> None:
    off = await _toggle(m.from_user.id)
    await m.answer("🔕 Takrorlash eslatmasi o'chirildi. Yana yoqish: /eslatma" if off else "🔔 Takrorlash eslatmasi yoqildi. O'chirish: /eslatma")
