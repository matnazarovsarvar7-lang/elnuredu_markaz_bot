"""Oylikdan 2 kun oldin (oylik sanasi − 2 kun, 10:00):

1) ❄️ Shu oy muzlatilgan o'quvchilar ro'yxati — rahbar va moliyaga. Har biri uchun qaror (faqat moliya/rahbar):
   «0 so'm (kechildi)» · «Faqat kelgan kunlari» · «To'liq summa» · «Odatdagi (muzlatish bo'yicha)».
2) 📊 Har xodimga shu oy yig'ilgan bonus/jarima ballari — «✅ Tasdiqlayman» yoki «❓ E'tirozim bor».
   2 kun ichida tasdiqlamasa ham ballar shu oy oyligiga qo'shiladi. Shu kundan keyingi ballar keyingi oyga o'tadi
   (`payroll.points_window`).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app import payroll as PR
from app import services as S
from app.bot.notify import send
from app.config import settings
from app.db.models import Enrollment, Freeze, Setting, Staff
from app.db.session import Session

router = Router()
TZ = ZoneInfo(settings.timezone)
DECISIONS = {"z": ("zero", "0 so'm (kechildi)"), "a": ("att", "faqat kelgan kunlari"), "f": ("full", "to'liq summa"),
             "u": ("auto", "odatdagi (muzlatish bo'yicha)")}


def now() -> datetime:
    return datetime.now(TZ)


def send_day(month: str) -> date:
    y, m = map(int, month.split("-"))
    return PR.close_moment(y, m).date() - timedelta(days=PR.POINTS_LEAD_DAYS)


# ---------------- muzlatilganlar ----------------
async def frozen_in_month(s, y: int, m: int) -> list[tuple[Enrollment, list[Freeze]]]:
    d1 = date(y, m, 1)
    d2 = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    rows = (await s.execute(select(Freeze).where(Freeze.enrollment_id.is_not(None), Freeze.start <= d2,
                                                 Freeze.end >= d1).order_by(Freeze.start))).scalars().all()
    by: dict[int, list[Freeze]] = {}
    for f in rows:
        by.setdefault(f.enrollment_id, []).append(f)
    out = []
    if by:
        enrs = (await s.execute(select(Enrollment).where(Enrollment.id.in_(list(by)))
                                .options(selectinload(Enrollment.group), selectinload(Enrollment.student)))).scalars().all()
        for e in sorted(enrs, key=lambda x: (x.group.name, x.student.full_name)):
            if e.student.status == "ketgan":
                continue
            out.append((e, by[e.id]))
    return out


async def _decision_label(s, e: Enrollment, y: int, m: int) -> str:
    mode = await S.fee_mode(s, e.id, y, m)
    if mode == "zero":
        return DECISIONS["z"][1]
    if mode == "full":
        return DECISIONS["f"][1]
    if await S.manual_amount(s, e, y, m) is not None:
        return "summa qo'lda belgilangan"
    if await S.att_pay_on(s, e.id, y, m):
        return DECISIONS["a"][1]
    return ""


async def card(s, e: Enrollment, frs: list[Freeze], y: int, m: int) -> tuple[str, IM]:
    ms = await S.month_status(s, e, y, m)
    fee = await S.enrollment_fee(s, e, y, m)
    att, ab = await S.attendance_in_month(s, e.id, y, m)
    dec = await _decision_label(s, e, y, m)
    per = "; ".join(f"{f.start:%d.%m}–{f.end:%d.%m}" + (f" ({f.reason})" if f.reason else "")
                    + {"kutilmoqda": " · ⏳ qaror kutilmoqda", "rad": " · rad etilgan", "tasdiq": " · tasdiqlangan"}.get(f.recalc, "")
                    for f in frs)
    text = (f"❄️ <b>{e.student.full_name}</b> · {e.group.name}\nMuzlatish: {per}\n"
            f"Davomat: ✅ {att} · ❌ {ab}\nTo'liq oy: {S.fmt_som(fee)} · hozirgi hisob: <b>{S.fmt_som(ms.payable)}</b>"
            + (f" · to'langan {S.fmt_som(ms.paid)}" if ms.paid else "")
            + (f"\nQaror: <b>{dec}</b> ✅" if dec else "\nQaror: hali yo'q"))
    kb = IM(inline_keyboard=[
        [IB(text=("• " if dec == DECISIONS["z"][1] else "") + "0 so'm (kechish)", callback_data=f"fzd:{e.id}:{y}-{m:02d}:z"),
         IB(text=("• " if dec == DECISIONS["a"][1] else "") + "Kelgan kunlari", callback_data=f"fzd:{e.id}:{y}-{m:02d}:a")],
        [IB(text=("• " if dec == DECISIONS["f"][1] else "") + "To'liq summa", callback_data=f"fzd:{e.id}:{y}-{m:02d}:f"),
         IB(text="Odatdagi", callback_data=f"fzd:{e.id}:{y}-{m:02d}:u")]])
    return text, kb


async def send_frozen_list(bot: Bot, targets: list[int], y: int, m: int) -> int:
    async with Session() as s:
        items = await frozen_in_month(s, y, m)
        cards = [await card(s, e, frs, y, m) for e, frs in items]
    head = (f"❄️ <b>{m:02d}.{y} — shu oy muzlatilgan o'quvchilar: {len(cards)} ta</b>\n"
            "Har biri uchun to'lov qarorini tanlang (faqat moliya va rahbar):\n"
            "• <b>0 so'm</b> — bu oy to'lovdan kechiladi\n• <b>Kelgan kunlari</b> — faqat kelgan darslari uchun\n"
            "• <b>To'liq summa</b> — muzlatish hisobga olinmaydi\n• <b>Odatdagi</b> — muzlatish bo'yicha avtomatik hisob")
    for t in targets:
        await send(bot, t, head if cards else f"❄️ {m:02d}.{y}: shu oy muzlatilgan o'quvchi yo'q ✅")
        for text, kb in cards:
            await send(bot, t, text, reply_markup=kb)
    return len(cards)


async def _fin_or_boss(s, tg: int) -> Staff | None:
    st = (await S.who_by_tg(s, tg)).staff
    return st if st and st.current_role in ("rahbar", "moliya") else None


@router.callback_query(F.data.startswith("fzd:"))
async def decide(c: CallbackQuery) -> None:
    _, eid, month, k = c.data.split(":")
    y, m = map(int, month.split("-"))
    async with Session() as s:
        st = await _fin_or_boss(s, c.from_user.id)
        if not st:
            await c.answer("Faqat moliya va rahbar.", show_alert=True)
            return
        e = (await s.execute(select(Enrollment).where(Enrollment.id == int(eid))
                             .options(selectinload(Enrollment.group), selectinload(Enrollment.student)))).scalar_one()
        await S.set_fee_decision(s, st, e, y, m, DECISIONS[k][0])
        await s.commit()
        frs = list((await s.execute(select(Freeze).where(Freeze.enrollment_id == e.id))).scalars())
        d1, d2 = date(y, m, 1), date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
        text, kb = await card(s, e, [f for f in frs if f.start <= d2 and f.end >= d1], y, m)
    await c.answer("Saqlandi: " + DECISIONS[k][1])
    await c.message.edit_text(text + f"\n<i>— {st.full_name}</i>", reply_markup=kb)


@router.callback_query(F.data == "fzl")
async def frozen_now(c: CallbackQuery, bot: Bot) -> None:
    async with Session() as s:
        if not await _fin_or_boss(s, c.from_user.id):
            await c.answer("Faqat moliya va rahbar.", show_alert=True)
            return
    t = now().date()
    await c.answer()
    await send_frozen_list(bot, [c.from_user.id], t.year, t.month)


# ---------------- xodim ballari ----------------
def points_text(st: Staff, role: str, month: str, pts: int, why: list[str]) -> str:
    d1, d2 = PR.points_window(month)
    return (f"📊 <b>{month} oyi ballaringiz</b> · {S.ROLE_TITLES.get(role, role)}\n"
            f"Davr: {d1:%d.%m} – {d2:%d.%m}\n\n" + ("\n".join(f"• {w}" for w in why) or "• ball yo'q")
            + f"\n\nJami: <b>{pts:+d} ball</b> (oylikda bonus/jarima shu ball bo'yicha hisoblanadi).\n\n"
            "2 kun ichida tasdiqlang. Tasdiqlamasangiz ham ballar shu oy oyligiga qo'shiladi. "
            f"{d2 + timedelta(days=1):%d.%m} dan keyingi ballar keyingi oyga o'tadi.")


def points_kb(sid: int, month: str) -> IM:
    return IM(inline_keyboard=[[IB(text="✅ Tasdiqlayman", callback_data=f"pok:{sid}:{month}"),
                                IB(text="❓ E'tirozim bor", callback_data=f"pno:{sid}:{month}")]])


async def send_points(bot: Bot, month: str) -> int:
    msgs = []
    async with Session() as s:
        staff = list((await s.execute(select(Staff).where(Staff.active))).scalars())
        for st, role in PR.role_slots(staff):
            if not st.tg_id:
                continue
            pts, why = await PR.kpi_points(s, st, role, month)
            msgs.append((st.tg_id, points_text(st, role, month, pts, why), points_kb(st.id, month)))
    for tg, text, kb in msgs:
        await send(bot, tg, text, reply_markup=kb)
    return len(msgs)


@router.callback_query(F.data.startswith("pok:"))
async def points_ok(c: CallbackQuery) -> None:
    _, sid, month = c.data.split(":")
    async with Session() as s:
        st = (await S.who_by_tg(s, c.from_user.id)).staff
        if not st or st.id != int(sid):
            await c.answer("Bu sizning ballaringiz emas.", show_alert=True)
            return
        if not await s.get(Setting, f"ptsok_{sid}_{month}"):
            s.add(Setting(key=f"ptsok_{sid}_{month}", value={"at": f"{now():%Y-%m-%d %H:%M}"}))
            await S.audit(s, st, "ballar_tasdiq", month=month)
            await s.commit()
    await c.answer("Tasdiqlandi")
    await c.message.edit_text(c.message.html_text + "\n\n✅ Tasdiqladingiz.")


class Obj(StatesGroup):
    text = State()


@router.callback_query(F.data.startswith("pno:"))
async def points_object(c: CallbackQuery, state: FSMContext) -> None:
    _, sid, month = c.data.split(":")
    async with Session() as s:
        st = (await S.who_by_tg(s, c.from_user.id)).staff
    if not st or st.id != int(sid):
        await c.answer("Bu sizning ballaringiz emas.", show_alert=True)
        return
    await state.set_state(Obj.text)
    await state.update_data(month=month)
    await c.answer()
    await c.message.answer("Qaysi ball noto'g'ri? Qisqa yozing — rahbarga boradi:")


@router.message(Obj.text)
async def points_object_text(m: Message, state: FSMContext, bot: Bot) -> None:
    text = (m.text or "").strip()[:1000]
    if len(text) < 3:
        await m.answer("E'tirozingizni yozing.")
        return
    d = await state.get_data()
    await state.clear()
    async with Session() as s:
        st = (await S.who_by_tg(s, m.from_user.id)).staff
        await S.audit(s, st, "ballar_etiroz", month=d["month"], text=text[:300])
        await s.commit()
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
    await m.answer("E'tirozingiz rahbarga yuborildi. Rahbar ko'rib chiqadi.")
    for b in bosses:
        await send(bot, b, f"❓ <b>Ballar bo'yicha e'tiroz</b> · {d['month']}\n{st.full_name}: «{text}»\n\n"
                           "Ballni to'g'rilash kerak bo'lsa — oy yopilishidan oldin «🛠 Sozlamalar» / davomat tarixi orqali.")


async def confirmed_count(s, month: str) -> tuple[int, int]:
    staff = list((await s.execute(select(Staff).where(Staff.active))).scalars())
    ids = {st.id for st, _ in PR.role_slots(staff) if st.tg_id}
    ok = 0
    for i in ids:
        ok += await s.get(Setting, f"ptsok_{i}_{month}") is not None
    return ok, len(ids)


# ---------------- har kuni 10:00 ----------------
async def prepay_job(bot: Bot) -> None:
    n = now()
    async with Session() as s:
        await PR.load_payday(s)
    month = PR.current_month(n.replace(tzinfo=None))
    if n.date() != send_day(month):
        return
    async with Session() as s:
        if await s.get(Setting, f"prepay_{month}"):
            return
        s.add(Setting(key=f"prepay_{month}", value={"at": f"{n:%Y-%m-%d %H:%M}"}))
        await s.commit()
        targets = list(dict.fromkeys([x.tg_id for r in ("rahbar", "moliya") for x in await S.staff_with_role(s, r) if x.tg_id]))
    y, m = map(int, month.split("-"))
    await send_frozen_list(bot, targets, y, m)
    if PR.payday_rule(month):
        await send_points(bot, month)
