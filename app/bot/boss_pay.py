"""💸 Oylik berish — rahbar uchun alohida bo'lim: har bir xodim qancha olishi kerakligi (hisob-kitob bilan),
berilgan/qolgan summa va «Berish» tugmasi. Pul berishning o'zi salary.salary_given (pay:<id>) orqali — PIN,
fond/kassa tekshiruvi va «Oldim» tasdig'i o'sha yerda."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message
from sqlalchemy import select

from app import payroll as PR
from app import services as S
from app.bot import keyboards as K
from app.config import settings
from app.db.models import Payroll, Setting, Staff
from app.db.session import Session

router = Router()
TZ = ZoneInfo(settings.timezone)
MONTH_UZ = ["", "yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentyabr", "oktyabr",
            "noyabr", "dekabr"]


FIRST_MONTH = "2026-12"  # rasmiy ishga tushgan oy: undan oldingi oylar ko'rsatilmaydi


def now() -> datetime:
    return datetime.now(TZ)


def month_title(month: str) -> str:
    y, m = map(int, month.split("-"))
    return f"{MONTH_UZ[m]} {y}"


def role_names(st: Staff) -> str:
    return ", ".join(S.ROLE_TITLES.get(r, r) for r in (st.roles or "").split(",") if r and r != "rahbar") or "—"


async def month_rows(s, month: str, now_local: datetime | None = None) -> dict:
    """Oy bo'yicha xodimlar hisobi.
    Yopilgan oy: Payroll bo'yicha aniq (hisoblangan, avans, bonus, jarima, qo'lga).
    Ochiq oy: bugungacha ishlab topilgan (taxminiy) — bonus/jarima oy yopilganda qo'shiladi."""
    now_local = now_local or now()
    closed = await s.get(Setting, f"closed_{month}") is not None
    start, end = PR.period(month)
    prs = {p.staff_id: p for p in (await s.execute(select(Payroll).where(Payroll.month == month))).scalars()}
    staff = list((await s.execute(select(Staff).where(Staff.active).order_by(Staff.full_name))).scalars())
    rows = []
    for st in staff:
        if PR.has_role(st, "rahbar") and not st.percent:
            continue
        pr = prs.get(st.id)
        paid = await PR.payouts(s, st.id, month, "oylik")
        avans = await PR.payouts(s, st.id, month, "avans")
        if pr:
            row = dict(staff=st, lines=[tuple(x) for x in pr.lines], gross=pr.gross, avans=pr.avans, bonus=pr.bonus,
                       penalty=pr.penalty, net=pr.net, pr_id=pr.id, estimate=False)
        elif closed:
            continue
        else:
            y, m = map(int, month.split("-"))
            from calendar import monthrange
            cur = PR.current_month(now_local) == month
            prorate = min(1.0, now_local.day / monthrange(y, m)[1]) if cur else 1.0
            cutoff = min(end, now_local.replace(tzinfo=None) - PR.UTC_SHIFT) if cur else end
            gross, lines = await PR.earned(s, st, start, cutoff, prorate)
            row = dict(staff=st, lines=lines, gross=gross, avans=avans, bonus=0, penalty=0,
                       net=max(0, gross - avans), pr_id=None, estimate=True)
        row.update(paid=paid, left=max(0, row["net"] - paid), roles=role_names(st))
        rows.append(row)
    return {"month": month, "closed": closed, "rows": rows, "total": sum(r["net"] for r in rows),
            "paid": sum(r["paid"] for r in rows), "left": sum(r["left"] for r in rows)}


def row_text(r: dict, month: str) -> str:
    st: Staff = r["staff"]
    out = [f"👤 <b>{st.full_name}</b> · {r['roles']}", f"📅 {month_title(month)}" + (" · taxminiy (oy hali yopilmagan)" if r["estimate"] else ""), ""]
    if r["lines"]:
        out.append("<b>Hisoblandi:</b>")
        out += [f"• {n}: {S.fmt_som(v)}" for n, v in r["lines"]]
    else:
        out.append("Hisoblangan summa yo'q.")
    out.append(f"Jami hisoblandi: <b>{S.fmt_som(r['gross'])}</b>")
    if r["avans"]:
        out.append(f"Avans (oldin olgan): −{S.fmt_som(r['avans'])}")
    if r["bonus"]:
        out.append(f"Bonus: +{S.fmt_som(r['bonus'])}")
    if r["penalty"]:
        out.append(f"Jarima: −{S.fmt_som(r['penalty'])}")
    out.append(f"\n💰 <b>Qo'liga berilishi kerak: {S.fmt_som(r['net'])}</b>")
    if r["paid"]:
        out.append(f"Berilgan: {S.fmt_som(r['paid'])} · Qoldi: {S.fmt_som(r['left'])}")
    if r["estimate"]:
        out.append("\n⏳ Aniq summa oyning so'nggi kuni 14:00 da yopilgach chiqadi (bonus va jarima ballari ham o'sha paytda).")
    return "\n".join(out)


def summary_text(d: dict) -> str:
    head = [f"💸 <b>Oylik berish — {month_title(d['month'])}</b>",
            "Oy yopilgan, summalar aniq." if d["closed"] else
            "Hozirgacha ishlab topilgani. Aniq summa oy oxirida chiqadi."]
    rows = [r for r in d["rows"] if r["net"] > 0]
    if not rows:
        return "\n".join(head + ["", "Hozircha hisoblangan oylik yo'q."])
    lines = []
    for r in rows:
        mark = "✅" if r["left"] == 0 else "⏳"
        lines.append(f"{mark} {r['staff'].full_name} — <b>{S.fmt_som(r['net'])}</b>"
                     + (f" (berildi {S.fmt_som(r['paid'])})" if r["paid"] and r["left"] else ""))
    head += ["", *lines, "", f"Jami: <b>{S.fmt_som(d['total'])}</b>", f"Berilgan: {S.fmt_som(d['paid'])}",
             f"Berilishi kerak: <b>{S.fmt_som(d['left'])}</b>", "", "Xodimni bossangiz — batafsil hisob va «Berish»."]
    return "\n".join(head)


def valid_months(cur: str) -> list[str]:
    prev, pp = PR.prev_month(cur), PR.prev_month(PR.prev_month(cur))
    return [m for m in (pp, prev, cur) if m >= FIRST_MONTH]


def clamp_month(month: str | None, cur: str) -> str:
    return month if month and month in valid_months(cur) else cur


def months_kb(cur: str) -> list[IB]:
    ms = valid_months(cur)
    if len(ms) < 2:
        return []
    return [IB(text=f"{'• ' if m == cur else ''}{MONTH_UZ[int(m[5:])]}", callback_data=f"bpy:m:{m}") for m in ms]


async def _boss(s, tg: int) -> Staff | None:
    st = (await S.who_by_tg(s, tg)).staff
    return st if st and st.current_role == "rahbar" else None


async def render(tg: int, month: str | None = None) -> tuple[str, IM] | None:
    async with Session() as s:
        if not await _boss(s, tg):
            return None
        base = PR.current_month(now().replace(tzinfo=None))
        month = clamp_month(month, base)
        d = await month_rows(s, month)
    kb = [months_kb(base)] if months_kb(base) else []
    for r in d["rows"]:
        if r["net"] > 0:
            kb.append([IB(text=f"{'✅' if r['left'] == 0 else '👤'} {r['staff'].full_name} · {S.fmt_som(r['net'])}",
                          callback_data=f"bpy:s:{r['staff'].id}:{month}")])
    return summary_text(d), IM(inline_keyboard=kb)


@router.message(F.text == K.B_PAYROLL)
async def payroll_menu(m: Message) -> None:
    r = await render(m.from_user.id)
    if not r:
        return
    await m.answer(r[0], reply_markup=r[1])


@router.callback_query(F.data.startswith("bpy:m:"))
async def payroll_month(c: CallbackQuery) -> None:
    r = await render(c.from_user.id, c.data.split(":")[2])
    if not r:
        await c.answer("Faqat rahbar.", show_alert=True)
        return
    await c.answer()
    await c.message.edit_text(r[0], reply_markup=r[1])


@router.callback_query(F.data.startswith("bpy:s:"))
async def payroll_staff(c: CallbackQuery) -> None:
    _, _, sid, month = c.data.split(":")
    month = clamp_month(month, PR.current_month(now().replace(tzinfo=None)))
    async with Session() as s:
        if not await _boss(s, c.from_user.id):
            await c.answer("Faqat rahbar.", show_alert=True)
            return
        d = await month_rows(s, month)
    row = next((x for x in d["rows"] if x["staff"].id == int(sid)), None)
    if not row:
        await c.answer("Topilmadi.", show_alert=True)
        return
    kb = []
    if row["pr_id"] and row["left"] > 0:
        kb.append([IB(text=f"💵 Berish · {S.fmt_som(row['left'])}", callback_data=f"pay:{row['pr_id']}")])
    kb.append([IB(text="⬅️ Ro'yxat", callback_data=f"bpy:m:{month}")])
    await c.answer()
    await c.message.edit_text(row_text(row, month), reply_markup=IM(inline_keyboard=kb))
