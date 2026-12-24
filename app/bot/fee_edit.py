"""✏️ O'quvchining shu oylik to'lov summasini qo'lda tahrirlash (moliya va rahbar).

Avtomatik hisob (qo'shilgan sana, muzlatish, chegirma, guruhdan o'tish) summani qisman chiqargan bo'lsa —
masalan 350 000 o'rniga 325 000 — shu oy uchun aniq summa belgilanadi. Boshqa oylarga ta'sir qilmaydi,
«↩️ Avtomatik hisob» bilan qaytariladi. Saqlash: `services.set_month_amount` (Setting feemode_<eid>_<YYYY-MM>).

Kirish joylari: 💵 To'lov kiritish (o'quvchi ekrani va boshlanishi), 📒 Qarzdorlar, Mini App to'lov ekrani.
"""
from __future__ import annotations

from datetime import date, timedelta

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app import services as S
from app.bot.notify import send
from app.db.models import Enrollment, Group
from app.db.session import Session
from app.logic.money import FULL_FEE_LAST_JOIN_DAY

router = Router()
PAGE = 30
MIN_SUM = 1000
FREE_KINDS = ("ijtimoiy", "qarindosh")


class FeeEdit(StatesGroup):
    amount = State()


def _today() -> date:
    from app.bot.payments import today
    return today()


async def _enr(s, eid: int) -> Enrollment | None:
    return (await s.execute(select(Enrollment).where(Enrollment.id == eid).options(
        selectinload(Enrollment.group), selectinload(Enrollment.student)))).scalar_one_or_none()


async def why_partial(s, e: Enrollment, y: int, m: int) -> str:
    """Summa nega to'liq oylikdan kam — qisqa sabab(lar)."""
    if await S.manual_amount(s, e, y, m) is not None:
        return "✏️ qo'lda belgilangan"
    out = []
    if (e.join_date.year, e.join_date.month) == (y, m) and e.join_date.day > FULL_FEE_LAST_JOIN_DAY:
        out.append(f"📅 {e.join_date:%d.%m} da qo'shilgan")
    d1, d2 = date(y, m, 1), date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    hol = (await S.month_status(s, e, y, m)).hol_days
    if hol:
        out.append(f"🏖 tatildagi {hol} ta darssiz")
    for f in await S.freezes_for(s, e, only_fee=True):
        if f.start <= d2 and f.end >= d1:
            out.append(f"❄️ {'guruh to‘xtatilgan' if f.group_id else 'muzlatilgan'} {f.start:%d.%m}–{f.end:%d.%m}")
    if await S.att_pay_on(s, e.id, y, m):
        out.append("💵 faqat kelgan kunlari")
    if S.discount_label(e):
        out.append(f"🏷 chegirma: {S.discount_label(e)}")
    moved = (await s.execute(select(Group.name).join(Enrollment, Enrollment.group_id == Group.id).where(
        Enrollment.student_id == e.student_id, Enrollment.id != e.id, Enrollment.left_date >= d1,
        Enrollment.left_date < e.join_date))).scalars().first()
    if moved and (e.join_date.year, e.join_date.month) == (y, m):
        out.append(f"🔀 «{moved}» guruhidan o'tgan")
    return " · ".join(out)


async def edit_month_amount(bot: Bot, tg: int, eid: int, amount: int | None, full: bool = False) -> dict:
    """Shu oy summasini belgilash (bot ham, Mini App ham shuni chaqiradi). amount=None — avtomatik hisobga qaytarish;
    full=True — to'liq oylik narx. Qaytadi: {"err"} yoki {"name","group","sid","old","payable","paid","debt","over"}."""
    t = _today()
    async with Session() as s:
        st = (await S.who_by_tg(s, tg)).staff
        if not st or not {"moliya", "rahbar"} & set(st.role_list()):
            return {"err": "Bu amal moliya yoki rahbar uchun"}
        e = await _enr(s, eid)
        if not e or not (e.active or (e.left_date and e.left_date >= t.replace(day=1))):
            return {"err": "Guruh topilmadi"}
        if e.discount_kind in FREE_KINDS:
            return {"err": f"Chegirma turi: {S.discount_label(e)}. Avval o'quvchi kartasidan chegirmani o'zgartiring."}
        fee = await S.enrollment_fee(s, e, t.year, t.month)
        if full:
            amount = fee
        if amount is not None:
            if amount < 0 or 0 < amount < MIN_SUM:
                return {"err": "Summani to'liq yozing, masalan 350000"}
            if amount > fee:
                return {"err": f"To'liq oylik narx {S.fmt_som(fee)}. Undan ko'p bo'lsa, o'quvchi kartasidan oylik narxni o'zgartiring."}
        old = (await S.month_status(s, e, t.year, t.month)).payable
        await S.set_month_amount(s, st, e, t.year, t.month, amount, old)
        await s.flush()
        ms = await S.month_status(s, e, t.year, t.month)
        boss = "rahbar" in st.role_list()
        bosses = [] if boss else [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id and x.tg_id != tg]
        r = {"name": e.student.full_name, "group": e.group.name, "sid": e.student_id, "old": old, "payable": ms.payable,
             "paid": ms.paid, "debt": ms.debt, "over": max(0, ms.paid - ms.payable), "auto": amount is None}
        actor = st.full_name
        await s.commit()
    for b in bosses:
        await send(bot, b, f"✏️ {r['name']} · {r['group']}: {t:%m.%Y} to'lov summasi {S.fmt_som(old)} → "
                           f"<b>{S.fmt_som(r['payable'])}</b>" + (" (avtomatik hisob)" if amount is None else "") + f" ({actor}).")
    return r


def result_text(r: dict) -> str:
    text = (f"✅ <b>{r['name']}</b> · {r['group']}\nShu oy summasi: {S.fmt_som(r['old'])} → <b>{S.fmt_som(r['payable'])}</b>"
            + (" (avtomatik hisob)" if r["auto"] else ""))
    if r["paid"]:
        text += f"\nTo'langan: {S.fmt_som(r['paid'])}"
    if r["over"]:
        text += f"\n⚠️ Ortiqcha to'langan: {S.fmt_som(r['over'])}"
    return text + (f"\nQoldi: <b>{S.fmt_som(r['debt'])}</b>" if r["debt"] else "\nQarzi yo'q ✅")


def _done_kb(r: dict) -> IM:
    return IM(inline_keyboard=[[IB(text="💵 To'lov ekrani", callback_data=f"ps:{r['sid']}")],
                               [IB(text="✏️ Qisman summalar ro'yxati", callback_data="fedl:0")]])


async def _allowed(tg: int) -> bool:
    async with Session() as s:
        st = (await S.who_by_tg(s, tg)).staff
    return bool(st and st.current_role in ("moliya", "rahbar"))


# ---------------- bitta o'quvchi ----------------
@router.callback_query(F.data.startswith("fed:"))
async def open_edit(c: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(c.from_user.id):
        await c.answer("Faqat moliya va rahbar.", show_alert=True)
        return
    t = _today()
    async with Session() as s:
        e = await _enr(s, int(c.data.split(":")[1]))
        if not e:
            await c.answer("Guruh topilmadi", show_alert=True)
            return
        ms = await S.month_status(s, e, t.year, t.month)
        fee = await S.enrollment_fee(s, e, t.year, t.month)
        why = await why_partial(s, e, t.year, t.month)
    await state.clear()                       # to'lov kiritish holati qolmasin: yozilgan raqam to'lov emas, oy summasi
    await state.set_state(FeeEdit.amount)
    await state.update_data(eid=e.id)
    text = (f"✏️ <b>{e.student.full_name}</b> · {e.group.name}\n{t:%m.%Y} uchun hisoblangan: <b>{S.fmt_som(ms.payable)}</b>\n"
            f"To'liq oylik: {S.fmt_som(fee)}"
            + (f" · chegirma bilan {S.fmt_som(S.net_amount(e, fee))}" if S.net_amount(e, fee) != fee else "")
            + (f"\nTo'langan: {S.fmt_som(ms.paid)}" if ms.paid else "")
            + (f"\nSabab: {why}" if why else "")
            + "\n\nShu oy uchun to'g'ri summani yozing yoki tugmani bosing. <i>Bu to'lov emas, faqat shu oy hisobi.</i>")
    rows = []
    if ms.payable != fee:
        rows.append([IB(text=f"✅ To'liq oylik: {S.fmt_som(fee)}", callback_data=f"fedf:{e.id}")])
    if ms.manual:
        rows.append([IB(text="↩️ Avtomatik hisobga qaytarish", callback_data=f"feda:{e.id}")])
    rows.append([IB(text="💵 To'lov ekraniga qaytish", callback_data=f"ps:{e.student_id}")])
    await c.answer()
    await c.message.answer(text, reply_markup=IM(inline_keyboard=rows))


async def _button(c: CallbackQuery, state: FSMContext, bot: Bot, full: bool) -> None:
    if not await _allowed(c.from_user.id):
        await c.answer("Faqat moliya va rahbar.", show_alert=True)
        return
    r = await edit_month_amount(bot, c.from_user.id, int(c.data.split(":")[1]), None, full=full)
    if r.get("err"):
        await c.answer(r["err"][:190], show_alert=True)
        return
    await state.clear()
    await c.answer("Saqlandi")
    await c.message.edit_text(result_text(r), reply_markup=_done_kb(r))


@router.callback_query(F.data.startswith("fedf:"))
async def set_full(c: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    await _button(c, state, bot, True)


@router.callback_query(F.data.startswith("feda:"))
async def set_auto(c: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    await _button(c, state, bot, False)


@router.message(FeeEdit.amount)
async def got_amount(m: Message, state: FSMContext, bot: Bot) -> None:
    raw = (m.text or "").lower().replace("so'm", "").replace("so‘m", "").replace("som", "")
    raw = "".join(ch for ch in raw if ch not in " .,\u00a0'")
    if not raw.isdigit():
        await m.answer("Summani raqam bilan yozing, masalan 350000. Chiqish — menyudagi istalgan tugma.")
        return
    d = await state.get_data()
    if not await _allowed(m.from_user.id):
        await state.clear()
        return
    r = await edit_month_amount(bot, m.from_user.id, d["eid"], int(raw))
    if r.get("err"):
        await m.answer("⚠️ " + r["err"])
        return
    await state.clear()
    await m.answer(result_text(r), reply_markup=_done_kb(r))


# ---------------- qisman hisoblanganlar ro'yxati ----------------
async def partials(s, y: int, m: int) -> list[tuple[Enrollment, int, int, str]]:
    """Shu oy summasi to'liq oylikdan kam chiqqan faol o'quvchilar: (o'rin, summa, to'liq oylik, sabab)."""
    enrs = (await s.execute(select(Enrollment).join(Group, Group.id == Enrollment.group_id).where(
        Enrollment.active, Group.active, Enrollment.discount_kind.not_in(FREE_KINDS)).options(
        selectinload(Enrollment.group), selectinload(Enrollment.student)))).scalars().all()
    out = []
    for e in enrs:
        ms = await S.month_status(s, e, y, m)
        fee = await S.enrollment_fee(s, e, y, m)
        if 0 < ms.payable < fee:
            out.append((e, ms.payable, fee, await why_partial(s, e, y, m)))
    out.sort(key=lambda x: (x[0].student.full_name, x[0].group.name))
    return out


@router.callback_query(F.data.startswith("fedl:"))
async def show_list(c: CallbackQuery) -> None:
    if not await _allowed(c.from_user.id):
        await c.answer("Faqat moliya va rahbar.", show_alert=True)
        return
    t = _today()
    await c.answer()
    async with Session() as s:
        items = await partials(s, t.year, t.month)
    if not items:
        await c.message.answer(f"{t:%m.%Y}: summasi qisman chiqqan o'quvchi yo'q ✅")
        return
    pages = (len(items) - 1) // PAGE + 1
    p = max(0, min(int(c.data.split(":")[1]), pages - 1))
    part = items[p * PAGE:(p + 1) * PAGE]
    lines = [f"✏️ <b>Qisman hisoblanganlar · {t:%m.%Y}: {len(items)} ta</b>" + (f" ({p + 1}/{pages})" if pages > 1 else ""),
             "Tahrirlash uchun ism tugmasini bosing.", ""]
    rows = []
    for i, (e, a, fee, why) in enumerate(part, p * PAGE + 1):
        lines.append(f"{i}. <b>{e.student.full_name}</b> · {e.group.name}: {S.fmt_som(a)} / {S.fmt_som(fee)}"
                     + (f"\n    {why}" if why else ""))
        rows.append([IB(text=f"{i}. {e.student.full_name} · {S.fmt_som(a)}", callback_data=f"fed:{e.id}")])
    nav = []
    if p:
        nav.append(IB(text="◀️", callback_data=f"fedl:{p - 1}"))
    if p < pages - 1:
        nav.append(IB(text="▶️", callback_data=f"fedl:{p + 1}"))
    if nav:
        rows.append(nav)
    text = "\n".join(lines)
    if len(text) > 4000:                      # juda uzun bo'lsa — faqat tugmalar (sabab ism bosilganda ko'rinadi)
        text = "\n".join(lines[:2])
    await c.message.answer(text, reply_markup=IM(inline_keyboard=rows))
