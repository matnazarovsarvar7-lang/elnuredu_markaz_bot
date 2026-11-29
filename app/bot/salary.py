"""💰 Oyligim, 💸 avans, oylik yopilishi (so'nggi kun 14:00), berildi/oldim, bonus, foyda taqsimoti hisoboti."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message
from sqlalchemy import func, select
import logging

from app.bot import keyboards as K
from app.bot.notify import send
from app.config import settings
from app.db.models import BonusLedger, Expense, Payout, Payroll, Setting, Staff
from app.db.session import Session
from app import payroll as PR
from app import services as S

log = logging.getLogger(__name__)
router = Router()
TZ = ZoneInfo(settings.timezone)
from app.bot.funds import FUNDS as FUND_NAMES, SPLIT   # noqa: E402  (bitta joyda)
PROFIT_MIN = 0.30


def now() -> datetime:
    return datetime.now(TZ)


def _amount(text: str | None) -> int | None:
    digits = "".join(ch for ch in (text or "") if ch.isdigit())
    return int(digits) if digits else None


async def _fund(s, key: str) -> int:
    """Fond qoldig'i — haqiqiy pul (oy yakuni taqsimotidan, app/bot/funds.py)."""
    from app.bot.funds import balance
    return await balance(s, key)


# ================= 💰 Oyligim =================
@router.message(F.text == K.B_MY_SALARY)
async def my_salary(m: Message) -> None:
    n = now()
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        st = who.staff
        if not st:
            return
        month = PR.current_month(n)
        start, _ = PR.period(month)
        from calendar import monthrange
        y_, m_ = map(int, month.split("-"))
        e, lines = await PR.earned(s, st, start, n.replace(tzinfo=None) - PR.UTC_SHIFT,
                                   min(1.0, n.day / monthrange(y_, m_)[1]))
        _, taken, can = await PR.avans_info(s, st, n)
        av_why = "" if can else await PR.avans_reason(s, st, n)
        acc = int((await s.execute(select(func.coalesce(func.sum(BonusLedger.amount), 0)).where(
            BonusLedger.staff_id == st.id, BonusLedger.status == "yigilmoqda"))).scalar())
        prev = (await s.execute(select(Payroll).where(Payroll.staff_id == st.id).order_by(Payroll.month.desc())
                                .limit(12))).scalars().all()
        pts_lines = []
        for r in (st.roles or "").split(","):
            if r and r != "rahbar":
                p, why = await PR.kpi_points(s, st, r, f"{n:%Y-%m}")
                pts_lines.append(f"{S.ROLE_TITLES.get(r, r)}: <b>{p}</b> ball" + (f" ({'; '.join(why)})" if why else ""))
        monthly = await PR._pref_monthly(s, st.id)
    out = [f"💰 <b>Oyligim · {month}</b> (hozirgacha)"]
    out += [f"• {name}: {S.fmt_som(v)}" for name, v in lines] or ["• hozircha hisob yo'q"]
    out += [f"Jami ishlab topilgan: <b>{S.fmt_som(e)}</b>", f"Olingan avans: {S.fmt_som(taken)}",
            f"Avans olish mumkin: {S.fmt_som(can)}" if can else f"Avans: hozir mumkin emas — {av_why}",
            "", "<b>Ballar (shu oy, taxminiy)</b>"] + (pts_lines or ["—"])
    out.append(f"Yig'ilgan bonus/jarima: <b>{S.fmt_som(acc)}</b> — " + ("har oy beriladi" if monthly else "dekabr va iyunda beriladi"))
    if prev:
        out += ["", "<b>Oxirgi oylar</b>"] + [f"{p.month}: {S.fmt_som(p.net)} (hisob {S.fmt_som(p.gross)}"
                                              + (f", bonus {S.fmt_som(p.bonus)}" if p.bonus else "")
                                              + (f", jarima −{S.fmt_som(p.penalty)}" if p.penalty else "") + ")"
                                              for p in prev]
        out.append(f"Yil bo'yicha jami: {S.fmt_som(sum(p.net for p in prev))}")
    kb = [[IB(text="💸 Avans so'rash", callback_data="av:new")]] if can else []
    kb.append([IB(text=("🔁 Bonusni 6 oyda olish" if monthly else "🔁 Bonusni har oy olish"), callback_data="bp:toggle")])
    await m.answer("\n".join(out), reply_markup=IM(inline_keyboard=kb))


@router.callback_query(F.data == "bp:toggle")
async def bonus_pref(c: CallbackQuery) -> None:
    """Bonusni har oy yoki 6 oyda olish — yarim yilda bir marta o'zgartiriladi."""
    t = now().replace(tzinfo=None)
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        row = await s.get(Setting, f"bonus_pref_{who.staff.id}")
        cur = bool(row and (row.value or {}).get("monthly"))
        changed = (row.value or {}).get("changed") if row else None
        if changed and t - datetime.fromisoformat(changed) < timedelta(days=180):
            await c.answer("Tanlovni yarim yilda bir marta o'zgartirish mumkin.", show_alert=True)
            return
        val = {"monthly": not cur, "changed": t.isoformat()}
        if row:
            row.value = val
        else:
            s.add(Setting(key=f"bonus_pref_{who.staff.id}", value=val))
        await s.commit()
    await c.answer("Saqlandi: " + ("bonus har oy beriladi" if not cur else "bonus 6 oyda (dekabr, iyun) beriladi"),
                   show_alert=True)


# ================= 💸 avans =================
class Av(StatesGroup):
    amount = State()


@router.callback_query(F.data == "av:new")
async def av_start(c: CallbackQuery, state: FSMContext) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        if not who.staff:
            return
        _, _, can = await PR.avans_info(s, who.staff, now())
        why = "" if can else await PR.avans_reason(s, who.staff, now())
    if not can:
        await c.answer(why[:190] or "Hozir avans olish mumkin emas.", show_alert=True)
        return
    await state.set_state(Av.amount)
    await state.update_data(can=can)
    await c.answer()
    await c.message.answer(f"💸 Avans: ko'pi bilan {S.fmt_som(can)}. Qancha kerak?")


@router.message(Av.amount)
async def av_amount(m: Message, state: FSMContext, bot: Bot) -> None:
    d = await state.get_data()
    a = _amount(m.text)
    if not a or a > d["can"]:
        await m.answer(f"1 dan {S.fmt_som(d['can'])} gacha summa yozing.")
        return
    await state.clear()
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        _, _, can = await PR.avans_info(s, who.staff, now())     # qayta tekshiruv (oraliqda boshqa so'rov bo'lgan bo'lsa)
        if a > can:
            await m.answer(f"Hozir ko'pi bilan {S.fmt_som(can)} so'rash mumkin." if can else
                           "Hozir avans so'rab bo'lmaydi: " + await PR.avans_reason(s, who.staff, now()))
            return
        p = Payout(staff_id=who.staff.id, month=PR.current_month(now()), kind="avans", amount=a)
        s.add(p)
        await s.flush()
        await S.audit(s, who.staff, "avans_sorov", amount=a)
        await s.commit()
        from app.bot.finance import free_cash, SPEND_SHARE
        from app.bot.vault import boss_balance
        free = await free_cash(s)
        bb = await boss_balance(s)
        from app.bot.vault import card_balance, money_line
        cb, ml = await card_balance(s), await money_line(s)
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
        pid, name = p.id, who.staff.full_name
    await m.answer("✅ Avans so'rovi rahbarga yuborildi.")
    lock = ""
    if free is not None:
        allowed = int(max(0, free) * SPEND_SHARE)
        lock = f"\nKassa qulfi: {S.fmt_som(allowed)} gacha" + (" ✅" if a <= allowed else " — ⚠️ oshadi")
    kb = IM(inline_keyboard=[[IB(text="✅ Tasdiqlash", callback_data=f"avy:{pid}"), IB(text="❌ Rad", callback_data=f"avn:{pid}")]])
    for b in bosses:
        await send(bot, b, f"💸 <b>Avans so'rovi</b>\n{name}: {S.fmt_som(a)}{lock}"
                   + (f"\n{ml}" + (" — ⚠️ jamisi ham yetmaydi" if a > bb + (cb or 0) else "") if bb is not None else
                      "\n⚠️ Kassa hali ochilmagan (💼 Kassa → 🧮 Pulni sanab kiritish)"), reply_markup=kb)


class Ag(StatesGroup):
    amount = State()


@router.callback_query(F.data.startswith("avg:"))
async def av_give_ask(c: CallbackQuery, state: FSMContext) -> None:
    """Rahbar o'zi avans beradi (masalan, botga o'tilgan birinchi oy yoki alohida holat)."""
    sid = int(c.data.split(":")[1])
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        if not (who.staff and who.staff.current_role == "rahbar"):
            await c.answer("Faqat rahbar.", show_alert=True)
            return
        st = await s.get(Staff, sid)
        e, taken, can = await PR.avans_info(s, st, now())
    await state.set_state(Ag.amount)
    await state.update_data(sid=sid)
    await c.answer()
    await c.message.answer(f"💸 <b>{st.full_name}</b>ga avans\nShu oy botdagi hisob: ishlab topilgan {S.fmt_som(e)}, "
                           f"olingan avans {S.fmt_som(taken)}, qoida bo'yicha limit {S.fmt_som(can)}.\n"
                           "Rahbar sifatida limitdan ortiq ham bera olasiz — summa oy oxirida oylikdan ushlanadi.\n"
                           "Summani yozing:")


@router.message(Ag.amount)
async def av_give_amount(m: Message, state: FSMContext) -> None:
    a = _amount(m.text)
    if not a:
        await m.answer("Summani raqam bilan yozing, masalan 500000.")
        return
    d = await state.get_data()
    await state.clear()
    async with Session() as s:
        st = await s.get(Staff, d["sid"])
        from app.bot.finance import free_cash, SPEND_SHARE
        from app.bot.vault import boss_balance
        free = await free_cash(s)
        bb = await boss_balance(s)
        from app.bot.vault import card_balance, money_line
        cb, ml = await card_balance(s), await money_line(s)
    lock = f"\n{ml}" + (" — ⚠️ jamisi ham yetmaydi" if a > bb + (cb or 0) else "") if bb is not None else ""
    if free is not None:
        allowed = int(max(0, free) * SPEND_SHARE)
        lock += f"\nKassa qulfi: {S.fmt_som(allowed)} gacha" + (" ✅" if a <= allowed else " — ⚠️ oshadi")
    await m.answer(f"💸 {st.full_name}: <b>{S.fmt_som(a)}</b> avans berilsinmi?{lock}" + ("\n(PIN so'raladi)" if a >= 1_000_000 else ""),
                   reply_markup=IM(inline_keyboard=[[IB(text="✅ Berildi", callback_data=f"avgy:{d['sid']}:{a}"),
                                                     IB(text="❌ Bekor", callback_data="avgn")]]))


def method_kb(prefix: str) -> IM:
    """Pul qanday berildi: naqd yoki karta."""
    return IM(inline_keyboard=[[IB(text="💵 Naqd (qo'limdan)", callback_data=f"{prefix}:naqd"),
                                IB(text="🏦 Kartaga o'tkazdim", callback_data=f"{prefix}:karta")]])


async def _ask_method(c: CallbackQuery, new_msg: str | None = None) -> None:
    await c.answer()
    if new_msg:                      # ko'p tugmali xabar (oyliklar ro'yxati) buzilmasin — alohida so'raymiz
        await c.message.answer(new_msg, reply_markup=method_kb(c.data))
    else:
        await c.message.edit_reply_markup(reply_markup=method_kb(c.data))


MNAME = {"naqd": "naqd", "karta": "kartaga"}


@router.callback_query(F.data == "avgn")
async def av_give_cancel(c: CallbackQuery) -> None:
    await c.answer("Bekor qilindi")
    await c.message.edit_text("Bekor qilindi.")


@router.callback_query(F.data.startswith("avgy:"))
async def av_give(c: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    from app.bot.pin import need_pin
    parts = c.data.split(":")
    if len(parts) == 3:
        await _ask_method(c)
        return
    _, sid, a, method = parts
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
    if not (who.staff and who.staff.current_role == "rahbar"):
        await c.answer("Faqat rahbar.", show_alert=True)
        return
    from app.bot.vault import boss_can_pay
    async with Session() as s:
        why = await boss_can_pay(s, int(a), method)
    if why:
        await c.answer(why, show_alert=True)
        return
    if await need_pin(c, state, int(a)):
        return
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        st = await s.get(Staff, int(sid))
        p = Payout(staff_id=st.id, month=PR.current_month(now()), kind="avans", amount=int(a), status="berildi",
                   approved_by=who.staff.id, given_at=now().replace(tzinfo=None), method=method)
        s.add(p)
        await s.flush()
        await S.audit(s, who.staff, "avans_berildi_rahbar", staff=st.full_name, amount=int(a))
        await s.commit()
        pid, tg, name = p.id, st.tg_id, st.full_name
    await c.answer("Saqlandi")
    from app.bot.vault import money_line
    async with Session() as s:
        ml = await money_line(s)
    await c.message.edit_text(f"✅ {name}: {S.fmt_som(int(a))} avans {MNAME[method]} berildi. Oy oxirida oylikdan ushlanadi.\n{ml}")
    if tg:
        await send(bot, tg, f"💸 Sizga {S.fmt_som(int(a))} avans {MNAME[method]} berildi. Olgach tasdiqlang:",
                   reply_markup=IM(inline_keyboard=[[IB(text="✅ Oldim", callback_data=f"got:{pid}")]]))


@router.callback_query(F.data.startswith(("avy:", "avn:")))
async def av_decide(c: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    from app.bot.pin import need_pin
    from app.bot.vault import boss_can_pay
    parts = c.data.split(":")
    method = "naqd"
    if parts[0] == "avy":
        if len(parts) == 2:
            await _ask_method(c)
            return
        method = parts[2]
        async with Session() as s:
            p = await s.get(Payout, int(parts[1]))
            why = await boss_can_pay(s, p.amount, method) if p and p.status == "kutilmoqda" else None
        if why:
            await c.answer(why, show_alert=True)
            return
        if await need_pin(c, state, p.amount if p else None):
            return
    r = await decide_advance(bot, c.from_user.id, int(parts[1]), parts[0] == "avy", method)
    if r.get("err"):
        await c.answer(r["err"], show_alert=True)
        return
    await c.message.edit_text(c.message.html_text + r["note"])


async def decide_advance(bot: Bot, tg: int, pid: int, ok: bool, method: str = "naqd") -> dict:
    """Rahbar avans so'rovini tasdiqlaydi (naqd/karta) yoki rad etadi (bot ham, Mini App ham; PINni chaqiruvchi tekshiradi)."""
    from app.bot.vault import boss_can_pay, money_line
    if method not in MNAME:
        return {"err": "To'lov usuli noto'g'ri"}
    async with Session() as s:
        who = await S.who_by_tg(s, tg)
        if not (who.staff and who.staff.current_role == "rahbar"):
            return {"err": "Faqat rahbar."}
        p = await s.get(Payout, pid)
        if not p or p.status != "kutilmoqda":
            return {"err": "Allaqachon hal qilingan."}
        if ok:
            why = await boss_can_pay(s, p.amount, method)
            if why:
                return {"err": why}
            p.status, p.approved_by, p.given_at = "berildi", who.staff.id, now().replace(tzinfo=None)
            p.method = method
        else:
            p.status, p.approved_by = "rad", who.staff.id
        await S.audit(s, who.staff, "avans_qaror", payout=p.id, status=p.status)
        await s.commit()
        st = await s.get(Staff, p.staff_id)
        amt = p.amount
    ml = ""
    if ok:
        async with Session() as s:
            ml = await money_line(s)
    if st.tg_id:
        if ok:
            await send(bot, st.tg_id, f"💸 Avans {S.fmt_som(amt)} {MNAME[method]} berildi. Olgach tasdiqlang:",
                       reply_markup=IM(inline_keyboard=[[IB(text="✅ Oldim", callback_data=f"got:{pid}")]]))
        else:
            await send(bot, st.tg_id, f"💸 Avans so'rovi ({S.fmt_som(amt)}) rad etildi.")
    return {"ok": True, "amount": amt,
            "note": (f"\n\n✅ Tasdiqlandi va {MNAME[method]} berildi\n{ml}" if ok else "\n\n❌ Rad etildi")}


@router.callback_query(F.data.startswith("got:"))
async def got_money(c: CallbackQuery) -> None:
    async with Session() as s:
        p = await s.get(Payout, int(c.data.split(":")[1]))
        p.status, p.received_at = "olindi", now().replace(tzinfo=None)
        await s.commit()
    await c.message.edit_text(c.message.html_text + "\n\n✅ Oldim")


# ================= oyni yopish (so'nggi kun 14:00) =================
async def payroll_job(bot: Bot) -> None:
    """Har soatda tekshiradi: yopilish vaqti o'tgan, lekin hali yopilmagan oy bo'lsa — yopadi
    (bot 14:00 da ishlamay qolgan bo'lsa ham keyinroq yopiladi)."""
    n = now()
    cm = PR.close_moment(n.year, n.month)
    if n.replace(tzinfo=None) < cm:
        return
    from app.bot.golive import is_test
    async with Session() as s:
        if await is_test(s):        # sinov rejimida oy yopilmaydi (summalar haqiqiy emas)
            return
    await close_and_report(bot, f"{n:%Y-%m}")


async def year_prizes(s, month: str, prs: list[Payroll]) -> list[str]:
    """Iyun yopilganda: yillik fonddan yil g'oliblari (15% / 10%; 8 dan ko'p xodimda 12/8/5%)."""
    y = int(month[:4])
    months = [f"{y - 1}-{m:02d}" for m in range(9, 13)] + [f"{y}-{m:02d}" for m in range(1, 7)]
    rows = (await s.execute(select(BonusLedger).where(BonusLedger.month.in_(months),
                                                      BonusLedger.role != "qoldiq"))).scalars().all()
    score: dict[tuple[int, str], list[int]] = {}
    extra: dict[int, int] = {}
    for r in rows:
        if r.role == "yutuq":
            extra[r.staff_id] = extra.get(r.staff_id, 0) + r.points
            continue
        score.setdefault((r.staff_id, r.role), []).append(r.points)
    for (sid, role), v in score.items():          # yutuq ballari o'qituvchilik natijasiga qo'shiladi
        if role == "oqituvchi" and sid in extra:
            v.append(0)
            v[-1] = extra.pop(sid)
    ranked = sorted(((sum(v) / (PR.MX * len(v)), -sum(1 for x in v if x < 0), k) for k, v in score.items()
                     if len(v) >= 8), reverse=True)
    people = len({k[0] for k in score})
    shares = [0.12, 0.08, 0.05] if people > 8 else [0.15, 0.10]
    fund = await _fund(s, "yillik")
    out, used = [], set()
    for res, _, (sid, role) in ranked:
        if len(out) >= len(shares) or sid in used:
            continue
        amt = int(fund * shares[len(out)])
        used.add(sid)
        st = await s.get(Staff, sid)
        pr = next((p for p in prs if p.staff_id == sid), None)
        if pr:
            pr.lines = pr.lines + [[f"🏆 Yil g'olibi ({len(out) + 1}-o'rin)", amt]]
            pr.net += amt
        out.append(f"{len(out) + 1}-o'rin: {st.full_name} ({S.ROLE_TITLES.get(role, role)}, {res * 100:.0f}%) — {S.fmt_som(amt)}")
        from app.bot.funds import fund_move     # mukofot oylik bilan beriladi: yillik fonddan oylik zaxirasiga
        await fund_move(s, "yillik", "oylik", amt, f"Yil g'olibi: {st.full_name}")
    return out


async def close_and_report(bot: Bot, month: str) -> None:
    async with Session() as s:
        done = await s.get(Setting, f"closed_{month}")
        if done:                       # oy bir marta yopiladi (fondlar ikki marta yozilmasin)
            log.warning("Oy %s allaqachon yopilgan", month)
            return
        s.add(Setting(key=f"closed_{month}", value={"at": f"{now():%Y-%m-%d %H:%M}"}))
        prs = await PR.close_month(s, month)
        rep = await profit_report(s, month, final=True)
        if month.endswith("-06"):
            winners = await year_prizes(s, month, prs)
            if winners:
                rep += "\n\n🏆 <b>Yil g'oliblari</b>\n" + "\n".join(winners)
        fines = sum(pr.penalty or 0 for pr in prs)
        if fines:                      # oylikdan ushlangan jarimalar yillik fondga (1-sanadagi taqsimotda)
            rep += f"\n\nUshlangan jarimalar yillik fondga o'tadi: {S.fmt_som(fines)}"
        rep += "\n\n🏦 Ertaga (1-sana) 09:10 da sizdagi pul fondlarga taqsimlanadi."
        await s.commit()
        slips = []
        for pr in prs:
            st = await s.get(Staff, pr.staff_id)
            slips.append((st, pr))
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
    for st, pr in slips:
        if st.tg_id and not PR.has_role(st, "rahbar"):
            await send(bot, st.tg_id, _slip(pr))
    summary = [f"💰 <b>Oyliklar · {month}</b>"]
    kb = []
    for st, pr in slips:
        summary.append(f"• {st.full_name}: <b>{S.fmt_som(pr.net)}</b>")
        if pr.net > 0 and not PR.has_role(st, "rahbar"):
            kb.append([IB(text=f"✅ {st.full_name} — berildi", callback_data=f"pay:{pr.id}")])
    summary.append(f"Jami: {S.fmt_som(sum(pr.net for _, pr in slips))}")
    for b in bosses:
        await send(bot, b, "\n".join(summary), reply_markup=IM(inline_keyboard=kb) if kb else None)
        await send(bot, b, rep)


def _slip(pr: Payroll) -> str:
    lines = [f"💰 <b>Oylik hisob · {pr.month}</b>"] + [f"• {n}: {S.fmt_som(v)}" for n, v in pr.lines]
    lines.append(f"Hisoblandi: {S.fmt_som(pr.gross)}")
    if pr.avans:
        lines.append(f"Avans: −{S.fmt_som(pr.avans)}")
    if pr.bonus:
        lines.append(f"Bonus: +{S.fmt_som(pr.bonus)}")
    if pr.penalty:
        lines.append(f"Jarima: −{S.fmt_som(pr.penalty)}")
    lines.append(f"<b>Qo'lga: {S.fmt_som(pr.net)}</b>")
    return "\n".join(lines)


@router.callback_query(F.data.startswith("pay:"))
async def salary_given(c: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    from app.bot.pin import need_pin
    from app.bot.vault import boss_can_pay
    parts = c.data.split(":")
    if len(parts) == 2:
        async with Session() as s:
            pr = await s.get(Payroll, int(parts[1]))
            st0 = await s.get(Staff, pr.staff_id) if pr else None
        await _ask_method(c, f"💰 {st0.full_name if st0 else ''}: {S.fmt_som(pr.net if pr else 0)} — qanday berdingiz?")
        return
    method = parts[2]
    async with Session() as s:
        pr = await s.get(Payroll, int(parts[1]))
        from_fund = bool(pr and await s.get(Setting, f"dist_{pr.month}"))
        if from_fund:                  # oy taqsimlangan — oylik "Oylik zaxirasi" fondidan
            from app.bot.funds import balance
            fb = await balance(s, "oylik")
            why = None if pr.net <= fb else (f"Oylik zaxirasida pul yetarli emas. Qoldiq: {S.fmt_som(fb)}, "
                                             f"kerak: {S.fmt_som(pr.net)}. Fondlar → ➖ yoki kassadan to'ldiring.")
        else:
            why = await boss_can_pay(s, pr.net, method) if pr else None
    if why:
        await c.answer(why, show_alert=True)
        return
    if await need_pin(c, state, pr.net if pr else None):
        return
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        if not (who.staff and who.staff.current_role == "rahbar"):
            await c.answer("Faqat rahbar.", show_alert=True)
            return
        pr = await s.get(Payroll, int(parts[1]))
        exists = (await s.execute(select(Payout.id).where(Payout.staff_id == pr.staff_id, Payout.month == pr.month,
                                                          Payout.kind == "oylik"))).first()
        if exists:
            await c.answer("Allaqachon berilgan.", show_alert=True)
            return
        fund_paid = bool(await s.get(Setting, f"dist_{pr.month}"))
        p = Payout(staff_id=pr.staff_id, month=pr.month, kind="oylik", amount=pr.net, status="berildi",
                   approved_by=who.staff.id, given_at=now().replace(tzinfo=None), method="fond" if fund_paid else method)
        s.add(p)
        if fund_paid:
            from app.bot.funds import fund_move
            stf = await s.get(Staff, pr.staff_id)
            await fund_move(s, "oylik", None, pr.net, f"Oylik {pr.month}: {stf.full_name} ({MNAME[method]})", who.staff.id)
        await s.flush()
        await S.audit(s, who.staff, "oylik_berildi", staff=pr.staff_id, amount=pr.net)
        await s.commit()
        st = await s.get(Staff, pr.staff_id)
        pid, amt = p.id, pr.net
    await c.answer(f"{st.full_name}: berildi")
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    from app.bot.vault import money_line
    async with Session() as s:
        ml = await money_line(s)
    await c.message.answer(f"✅ {st.full_name}: {pr.month} oyligi {S.fmt_som(amt)} {MNAME[method]} berildi.\n{ml}")
    if st.tg_id:
        await send(bot, st.tg_id, f"💰 {pr.month} oyligi {S.fmt_som(amt)} {MNAME[method]} berildi. Olgach tasdiqlang:",
                   reply_markup=IM(inline_keyboard=[[IB(text="✅ Oldim", callback_data=f"got:{pid}")]]))


async def negative_notice(bot: Bot) -> None:
    """25-sana — yig'ilgan natija manfiy bo'lsa xodimga eslatma."""
    async with Session() as s:
        rows = (await s.execute(select(BonusLedger.staff_id, func.sum(BonusLedger.amount)).where(
            BonusLedger.status == "yigilmoqda").group_by(BonusLedger.staff_id))).all()
        msgs = []
        for sid, total in rows:
            if total and total < 0:
                st = await s.get(Staff, sid)
                if st and st.tg_id:
                    msgs.append((st.tg_id, f"⚠️ Yig'ilgan ballaringiz manfiy: {S.fmt_som(int(total))}. Dekabr/iyun "
                                           "hisobida (oylikning ko'pi bilan 10% i) ushlanadi. Keyingi oylarda bonus ball "
                                           "yig'ib, uni yopishingiz mumkin."))
    for t, text in msgs:
        await send(bot, t, text)


# ================= 📈 foyda taqsimoti hisoboti =================
async def profit_numbers(s, month: str) -> dict:
    """Oy natijasi raqamlarda (hisobot, yillik solishtirish uchun)."""
    start, end = PR.period(month)
    y, m = map(int, month.split("-"))
    tushum = await PR.income(s, start, end)
    teachers = owners = okl = mol = rew = 0
    staff = (await s.execute(select(Staff).where(Staff.active))).scalars().all()
    for st in staff:
        sh, _ = await PR.teacher_share(s, st, start, end)
        if PR.has_role(st, "rahbar"):
            # rahbarning o'qituvchilik ulushi xarajat; egasining daromadi — foyda taqsimotidan
            teachers += sh
            continue
        e, lines = await PR.earned(s, st, start, end)
        teachers += sh
        okl += st.oklad or 0
        mol += sum(v for n, v in lines if n.startswith("Moliya"))
        rew += sum(v for n, v in lines if n.startswith("Xizmat"))
    first = date(y, m, 1)
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    exp_rows = (await s.execute(select(Expense.category, func.sum(Expense.amount)).where(
        Expense.status == "tasdiq", Expense.date >= first, Expense.date < nxt).group_by(Expense.category))).all()
    expenses = sum(int(v) for _, v in exp_rows)
    bonus = int((await s.execute(select(func.coalesce(func.sum(BonusLedger.amount), 0)).where(
        BonusLedger.month == month, BonusLedger.amount > 0, BonusLedger.role != "yutuq"))).scalar())
    pool = round(tushum * PR.BONUS_SHARE)
    before = tushum - teachers - okl - mol - rew - expenses
    after = before - bonus
    pct = after / tushum * 100 if tushum else 0
    return {"tushum": tushum, "teachers": teachers, "okl": okl, "mol": mol, "rew": rew, "expenses": expenses,
            "exp_rows": [(c, int(v)) for c, v in exp_rows], "bonus": bonus, "pool": pool, "before": before,
            "after": after, "pct": pct}


async def profit_report(s, month: str, final: bool = False) -> str:
    n = await profit_numbers(s, month)
    tushum, teachers, okl, mol, rew = n["tushum"], n["teachers"], n["okl"], n["mol"], n["rew"]
    expenses, exp_rows, bonus, before, after, pct = (n["expenses"], n["exp_rows"], n["bonus"], n["before"],
                                                     n["after"], n["pct"])
    y, m = map(int, month.split("-"))
    if final:                 # oy natijasi muhrlanadi — keyin xodim/oklad o'zgarsa ham tarix o'zgarmaydi
        row = await s.get(Setting, f"profit_{month}")
        snap = {k: v for k, v in n.items() if k != "exp_rows"}
        if row:
            row.value = snap
        else:
            s.add(Setting(key=f"profit_{month}", value=snap))
    lines = [f"📈 <b>Foyda taqsimoti · {month}</b>" + ("" if final else " (taxminiy, oy davom etmoqda)"),
             f"Tushum: {S.fmt_som(tushum)}",
             f"− O'qituvchilar ulushi: {S.fmt_som(teachers)}", f"− Okladlar: {S.fmt_som(okl)}",
             f"− Moliya bo'limi: {S.fmt_som(mol)}"] + ([f"− Xizmat rag'bati: {S.fmt_som(rew)}"] if rew else []) + \
            [f"− Xarajatlar: {S.fmt_som(expenses)}"] + [f"   · {c}: {S.fmt_som(int(v))}" for c, v in exp_rows] + \
            [f"Bonusdan oldingi foyda: {S.fmt_som(before)}", f"− Xodimlar bonusi (1%): {S.fmt_som(bonus)}",
             f"<b>Sof foyda: {S.fmt_som(after)} ({pct:.1f}%)</b>"]
    if tushum and pct < PROFIT_MIN * 100:
        lines.append(f"⚠️ Foyda {PROFIT_MIN * 100:.0f}% dan past!")
    if after > 0:
        lines += ["", "<i>Foyda bo'yicha ulushlar (hisob). Haqiqiy pul 1-sanada sizdagi puldan taqsimlanadi:</i>"]
        for k, share in SPLIT.items():
            lines.append(f"{FUND_NAMES[k]} ({share * 100:.0f}%): {S.fmt_som(round(after * share))}")
    elif tushum:
        lines.append("Zarar oyi: sof foyda yo'q — yetmagan pul moliyaviy yostiqdan olinadi.")
    # zararsizlik: 1 o'quvchi o'rtacha qancha qoldiradi
    per = (tushum - teachers) / max(1, (await _active_seats(s)))
    fixed = okl + expenses
    if per > 0:
        lines.append(f"\nZararsizlik nuqtasi: ~{int(fixed / per) + 1} to'lovchi o'rin (hozir {await _active_seats(s)})")
    if final:
        lines += ["", "<b>Fondlar qoldig'i</b>"] + [f"{FUND_NAMES[k]}: {S.fmt_som(await _fund(s, k))}"
                                                     for k in FUND_NAMES]
    return "\n".join(lines)


async def _active_seats(s) -> int:
    from app.db.models import Enrollment
    return int((await s.execute(select(func.count(Enrollment.id)).where(Enrollment.active,
                                                                        Enrollment.discount_kind.not_in(("ijtimoiy", "qarindosh"))))).scalar())


@router.message(F.text == K.B_REPORT)
async def report_view(m: Message) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        if not (who.staff and who.staff.current_role == "rahbar"):
            return
        from app.bot.reports import payers_block, report_kb, today as _today
        payers = await payers_block(s, _today())
        text = await profit_report(s, PR.current_month(now()))
        funds = [f"{FUND_NAMES[k]}: {S.fmt_som(await _fund(s, k))}" for k in FUND_NAMES]
        await s.rollback()
    full = payers + "\n\n" + text + "\n\n<b>Fondlar qoldig'i</b>\n" + "\n".join(funds)
    while len(full) > 3900:                       # uzun ro'yxat bo'lsa — bo'lib yuboriladi
        cut = full.rfind("\n", 0, 3900)
        await m.answer(full[:cut])
        full = full[cut:].lstrip("\n")
    await m.answer(full, reply_markup=report_kb())
