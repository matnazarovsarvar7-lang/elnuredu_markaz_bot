"""Rahbarga har dushanba ertalab o'tgan hafta pul xulosasi + «📜 Haftalik tarix» (so'nggi 12 hafta)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM
from sqlalchemy import select

from app import flow_api as FA
from app import services as S
from app.bot.notify import send
from app.bot.reports import TZ
from app.db.session import Session

router = Router()


def _som(n: int) -> str:
    return f"{n:,}".replace(",", " ") + " so'm"


def _arrow(p: float | None) -> str:
    return "" if p is None else (f" ▲{p:g}%" if p >= 0 else f" ▼{abs(p):g}%")


def digest_text(sm: dict) -> str:
    """summarize(mode='hafta') natijasidan: oxirgi TUGAGAN hafta."""
    rows = [r for r in sm["rows"] if not r["open"]]
    if not rows:
        return ""
    r = rows[-1]
    prev = rows[-2] if len(rows) > 1 else None
    out = [f"💹 <b>Haftalik pul xulosasi</b> · {r['from'][:5]}–{r['to'][:5]}",
           f"\n💰 Tushum: <b>{_som(r['tushum'])}</b>{_arrow(r['d_tushum'])}",
           f"   naqd {_som(r['naqd'])} · karta {_som(r['karta'])} · xizmat {_som(r['xizmat'])}",
           f"💸 Chiqim: <b>{_som(r['chiqim'])}</b> (xarajat {_som(r['xarajat'])}, oylik/avans {_som(r['oylik'])})",
           f"📊 Sof natija: <b>{_som(r['sof'])}</b>{_arrow(r['d_sof'])}"]
    if prev:
        out.append(f"\nOldingi hafta ({prev['from'][:5]}–{prev['to'][:5]}): tushum {_som(prev['tushum'])}, sof {_som(prev['sof'])}")
    full = [x for x in rows if x["tushum"] or x["chiqim"]]
    if len(full) >= 3:
        best = max(full, key=lambda x: x["sof"])
        worst = min(full, key=lambda x: x["sof"])
        out.append(f"\n🏆 Eng yaxshi hafta: {best['from'][:5]} ({_som(best['sof'])})")
        out.append(f"⚠️ Eng past hafta: {worst['from'][:5]} ({_som(worst['sof'])})")
    return "\n".join(out)


def history_text(sm: dict) -> str:
    rows = [r for r in sm["rows"] if r["tushum"] or r["chiqim"]]
    if not rows:
        return "📜 Haftalik tarix hozircha bo'sh."
    out = ["📜 <b>Haftalik pul tarixi</b> (so'nggi 12 hafta)\n"]
    for r in reversed(rows):
        out.append(f"<b>{r['from'][:5]}–{r['to'][:5]}</b>{' (davom etmoqda)' if r['open'] else ''}\n"
                   f"  💰 {_som(r['tushum'])}{_arrow(r['d_tushum'])} · 💸 {_som(r['chiqim'])} · 📊 <b>{_som(r['sof'])}</b>")
    return "\n".join(out)[:4000]


KB = IM(inline_keyboard=[[IB(text="📜 Haftalik tarix", callback_data="mdg:hist")]])


async def _summary() -> dict:
    t = datetime.now(TZ).date()
    async with Session() as s:
        data = await FA._fetch(s, "hafta", t)
    return FA.summarize(data, "hafta", t)


async def weekly_money_job(bot: Bot) -> None:
    sm = await _summary()
    txt = digest_text(sm)
    if not txt:
        return
    async with Session() as s:
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
    for b in bosses:
        await send(bot, b, txt, reply_markup=KB)


@router.callback_query(F.data == "mdg:hist")
async def hist(c: CallbackQuery) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
    if not (who.staff and "rahbar" in who.staff.role_list()):
        await c.answer()
        return
    await c.answer()
    await c.message.answer(history_text(await _summary()))
