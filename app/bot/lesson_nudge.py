"""O'qituvchiga dars eslatmalari — tugma bosilsa Mini App to'g'ridan-to'g'ri shu guruh davomatini ochadi (?att=<guruh>).

• Dars boshlanishiga 10 daqiqa qolganda: «davomatni oldindan oching».
• Dars tugaganidan 20 daqiqa o'tib davomat olingan, lekin «Dars tugadi» bosilmagan bo'lsa: ota-onalarga xabar ketmagan.
Har eslatma bir darsga bir marta (Setting kaliti bilan). Sinov rejimida, ta'tilda, to'xtatilgan guruhda yuborilmaydi."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.types import InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, WebAppInfo
from sqlalchemy import select

from app import services as S
from app.bot.notify import send
from app.config import settings
from app.db.models import Group, Lesson, Setting, Staff
from app.db.session import Session
from app.logic.calendar import is_lesson_day

TZ = ZoneInfo(settings.timezone)
SOON_MIN = 10          # dars boshlanishidan necha daqiqa oldin
END_NUDGE_MIN = 20     # dars tugagach necha daqiqada «Dars tugadi» eslatmasi
TICK = 5               # job har necha daqiqada ishlaydi


def now() -> datetime:
    return datetime.now(TZ)


def att_url(uname: str, gid: int) -> str:
    from app.staff_api import staff_url
    base = staff_url(uname)
    if not base:
        return ""
    return base + ("&" if "?" in base else "?") + f"att={gid}"


def _kb(url: str, text: str) -> IM | None:
    return IM(inline_keyboard=[[IB(text=text, web_app=WebAppInfo(url=url))]]) if url else None


async def _once(s, key: str) -> bool:
    """Shu kalit bilan birinchi marta bo'lsa True (va belgilab qo'yadi)."""
    if await s.get(Setting, key):
        return False
    s.add(Setting(key=key, value={"at": now().isoformat(timespec="seconds")}))
    await s.commit()
    return True


async def due(n: datetime | None = None) -> list[tuple[str, int, str, int]]:
    """[(tur, tg_id, guruh nomi, guruh id)] — hozir yuboriladigan eslatmalar (tur: soon | end)."""
    from app.bot.exams import on_leave
    from app.bot.golive import is_test
    n = n or now()
    t = n.date()
    out: list[tuple[str, int, str, int]] = []
    async with Session() as s:
        if await is_test(s):
            return out
        for g in (await s.execute(select(Group).where(Group.active, Group.start_time.is_not(None)))).scalars():
            if not is_lesson_day(t, g.days) or await S.group_paused(s, g.id, t):
                continue
            les = (await s.execute(select(Lesson).where(Lesson.group_id == g.id, Lesson.date == t))).scalar_one_or_none()
            if les and les.cancelled:
                continue
            resp_id = g.assistant_id if (g.delegated or {}).get("attendance") and g.assistant_id else g.teacher_id
            resp = await s.get(Staff, resp_id) if resp_id else None
            if not (resp and resp.tg_id) or await on_leave(s, resp.id, t):
                continue
            start = datetime.combine(t, g.start_time, TZ)
            a = start - timedelta(minutes=SOON_MIN)
            if a <= n < a + timedelta(minutes=TICK) and not (les and les.confirmed_at):
                if await _once(s, f"soon_{g.id}_{t:%Y%m%d}"):
                    out.append(("soon", resp.tg_id, g.name, g.id))
            if g.end_time:
                b = datetime.combine(t, g.end_time, TZ) + timedelta(minutes=END_NUDGE_MIN)
                if b <= n < b + timedelta(minutes=2 * TICK) and les and les.confirmed_at and not les.ended_at:
                    if await _once(s, f"endn_{g.id}_{t:%Y%m%d}"):
                        out.append(("end", resp.tg_id, g.name, g.id))
    return out


async def lesson_nudge_job(bot: Bot) -> None:
    items = await due()
    if not items:
        return
    from app.bot.cabinet import _uname
    uname = await _uname(bot)
    for kind, tg, name, gid in items:
        url = att_url(uname, gid)
        if kind == "soon":
            await send(bot, tg, f"⏰ 10 daqiqadan keyin «{name}» darsi. Davomatni hozir tayyorlab qo'ying — "
                                "tugma to'g'ridan-to'g'ri shu guruhni ochadi.", reply_markup=_kb(url, "📋 Davomatni ochish"))
        else:
            await send(bot, tg, f"🔔 «{name}» darsi tugadi, lekin «Dars tugadi» bosilmagan — ota-onalarga «uyga chiqdi» "
                                "xabari hali bormagan. Uy vazifasi va yakunlash shu yerda:",
                       reply_markup=_kb(url, "✅ Darsni yakunlash"))
