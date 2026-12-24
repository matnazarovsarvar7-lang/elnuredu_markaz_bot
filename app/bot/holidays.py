"""Rahbar: 🛠 Sozlamalar → 🏖 Dam olish kunlari va 📅 Oylik sanasi.

Dam olish kuni (bitta sana yoki oraliq) — butun markaz uchun:
  • darslar bo'lmaydi (bugungi darslar, davomat eslatmalari, vazifa nazorati — o'tkazib yuboriladi);
  • shu kunlarga rejalashtirilgan nazoratlar avtomatik bekor bo'ladi (o'tkazuvchi va ota-onalarga xabar);
  • jarima va bonus ballari yozilmaydi (`payroll.penalty_row`);
  • onlayn test berish va o'tkazish ochiq qoladi (`services.group_members`);
  • o'quvchi to'lovi va o'qituvchi ulushi o'zgarmaydi (oylik narx dars sonidan qayta hisoblanmaydi).

Oylik sanasi — rahbar tanlagan kun oxirigacha (23:59) tushgan to'lovlar shu oy oyligiga, keyingi kundan
boshlab — keyingi oyga (`payroll.close_moment`). Soat ham berilsa («28 13:00») — oy shu kuni shu soatda yopiladi. Tanlov joriy oydan (sana hali o'tmagan bo'lsa) yoki keyingi oydan amal qiladi.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message
from sqlalchemy import select

from app import payroll as PR
from app import services as S
from app.bot.notify import send
from app.config import settings
from app.db.models import Exam, Group, Setting, Staff
from app.db.session import Session

router = Router()
TZ = ZoneInfo(settings.timezone)
MAX_DAYS = 31


def today() -> date:
    return datetime.now(TZ).date()


def now_local() -> datetime:
    return datetime.now(TZ).replace(tzinfo=None)


class H(StatesGroup):
    text = State()
    day = State()


async def _boss(s, tg: int) -> Staff | None:
    st = (await S.who_by_tg(s, tg)).staff
    return st if st and st.current_role == "rahbar" else None


# =================== dam olish kunlari ===================
def parse_range(text: str, t: date) -> tuple[date, date, str] | str:
    """«31.12», «31.12.2026», «30.12 - 02.01 Yangi yil» → (boshi, oxiri, izoh) yoki xato matni."""
    m = re.match(r"\s*(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?(?:\s*[-–—]\s*(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?)?\s*(.*)$",
                 text or "", re.S)
    if not m:
        return "Sanani kun.oy ko'rinishida yozing: 31.12 yoki 30.12-02.01"

    def mk(d, mo, y, after: date | None = None) -> date:
        if y:
            yy = int(y)
            return date(yy + 2000 if yy < 100 else yy, int(mo), int(d))
        if after:                                   # oraliq oxiri: boshidan oldin chiqsa — keyingi yil (30.12-02.01)
            x = date(after.year, int(mo), int(d))
            return x if x >= after else date(after.year + 1, int(mo), int(d))
        x = date(t.year, int(mo), int(d))
        return x if x >= t - timedelta(days=60) else date(t.year + 1, int(mo), int(d))   # o'tgan sana — keyingi yil
    try:
        a = mk(m[1], m[2], m[3])
        b = mk(m[4], m[5], m[6], after=a) if m[4] else a
    except ValueError:
        return "Bunday sana yo'q. Masalan: 31.12 yoki 30.12-02.01"
    if b < a:
        return "Oxirgi sana boshlanishidan oldin bo'lmasin."
    if (b - a).days + 1 > MAX_DAYS:
        return f"Bir martada ko'pi bilan {MAX_DAYS} kun. Uzoq ta'til uchun guruhni to'xtatishdan foydalaning."
    if b < t:
        return "O'tib ketgan kunlarni dam olish qilib bo'lmaydi."
    return a, b, (m[7] or "").strip()[:80]


def fmt_range(a: date, b: date) -> str:
    return f"{a:%d.%m.%Y}" if a == b else f"{a:%d.%m.%Y} – {b:%d.%m.%Y}"


async def exams_in(s, a: date, b: date) -> list[tuple[Exam, Group]]:
    rows = (await s.execute(select(Exam, Group).join(Group, Group.id == Exam.group_id).where(
        Exam.date >= a, Exam.date <= b, Exam.status == "reja", Group.active).order_by(Exam.date))).all()
    return [(e, g) for e, g in rows]


async def add_holiday(bot: Bot | None, tg: int, a: date, b: date, note: str) -> dict:
    """Dam olish kunini saqlaydi, shu kunlardagi nazoratlarni bekor qiladi va xabar yuboradi."""
    from app.bot.exams import _family_targets, fmt_day
    async with Session() as s:
        st = await _boss(s, tg)
        if not st:
            return {"err": "Faqat rahbar."}
        items = await S.load_holidays(s)
        # yangi oraliq ichida to'liq qoladigan eski yozuvlar o'rnini yangisi oladi (masalan 31.12 → 28.12–03.01)
        items = [x for x in items if not (a.isoformat() <= x["start"] and x["end"] <= b.isoformat())]
        if any(not (b < date.fromisoformat(x["start"]) or a > date.fromisoformat(x["end"])) for x in items):
            return {"err": "Bu kunlar boshqa dam olish kuni bilan ustma-ust tushadi."}
        items.append({"start": a.isoformat(), "end": b.isoformat(), "note": note, "by": st.id})
        items.sort(key=lambda x: x["start"])
        row = await s.get(Setting, S.HOLIDAY_KEY)
        if row:
            row.value = {"items": items}
        else:
            s.add(Setting(key=S.HOLIDAY_KEY, value={"items": items}))
        why = f"Dam olish kuni ({note or fmt_range(a, b)})"
        cancelled, msgs = [], []
        for ex, g in await exams_in(s, a, b):
            ex.status, ex.moved_note = "bekor", f"{why} sababli bekor qilindi"
            cancelled.append(f"{g.name} · {fmt_day(ex.date)}")
            txt = f"📝 «{g.name}» guruhida {ex.date:%d.%m} dagi nazorat bekor qilindi — {why.lower()}."
            for t in await _family_targets(s, g, ex.date):
                msgs.append((t, txt))
            for sid in {ex.conductor_id, g.teacher_id} - {None}:
                x = await s.get(Staff, sid)
                if x and x.tg_id:
                    msgs.append((x.tg_id, txt))
        await S.audit(s, st, "dam_olish_qoshildi", start=a.isoformat(), end=b.isoformat(), note=note,
                      exams=len(cancelled))
        await s.commit()
        await S.load_holidays(s)
        staff = [x.tg_id for x in (await s.execute(select(Staff).where(Staff.active))).scalars()
                 if x.tg_id and x.tg_id != tg]
    if bot:
        head = (f"🏖 <b>Dam olish kuni: {fmt_range(a, b)}</b>" + (f" — {note}" if note else "")
                + "\nBu kunlarda darslar bo'lmaydi. Jarima va bonus ballari yozilmaydi."
                + "\n🌐 Onlayn test berish va o'tkazish mumkin.")
        for x in staff:
            await send(bot, x, head)
        for t, txt in dict.fromkeys(msgs):
            await send(bot, t, txt)
    return {"cancelled": cancelled}


async def remove_holiday(tg: int, idx: int) -> dict:
    async with Session() as s:
        st = await _boss(s, tg)
        if not st:
            return {"err": "Faqat rahbar."}
        items = await S.load_holidays(s)
        if not 0 <= idx < len(items):
            return {"err": "Topilmadi."}
        x = items.pop(idx)
        (await s.get(Setting, S.HOLIDAY_KEY)).value = {"items": items}
        await S.audit(s, st, "dam_olish_olib_tashlandi", start=x["start"], end=x["end"], note=x.get("note"))
        await s.commit()
        await S.load_holidays(s)
    return {"ok": True, "item": x}


def list_view(items: list[dict], t: date) -> tuple[str, IM]:
    rows = [(i, x) for i, x in enumerate(items) if date.fromisoformat(x["end"]) >= t - timedelta(days=30)]
    lines = ["🏖 <b>Dam olish kunlari</b>",
             "Bu kunlarda darslar bo'lmaydi, nazoratlar bekor bo'ladi, jarima va bonus ballari yozilmaydi. "
             "Onlayn test berish mumkin. O'quvchi to'lovi va o'qituvchi ulushi o'zgarmaydi.", ""]
    kb = []
    if rows:
        for i, x in rows:
            a, b = date.fromisoformat(x["start"]), date.fromisoformat(x["end"])
            past = b < t
            lines.append(f"{'▫️' if past else '•'} {fmt_range(a, b)}" + (f" — {x['note']}" if x.get("note") else "")
                         + (" (o'tdi)" if past else ""))
            if not past:
                kb.append([IB(text=f"🗑 {fmt_range(a, b)} ni olib tashlash", callback_data=f"hol:del:{i}")])
    else:
        lines.append("Hozircha dam olish kuni belgilanmagan.")
    kb.insert(0, [IB(text="➕ Dam olish kuni qo'shish", callback_data="hol:add")])
    return "\n".join(lines), IM(inline_keyboard=kb)


@router.callback_query(F.data == "hol:list")
async def hol_list(c: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    async with Session() as s:
        if not await _boss(s, c.from_user.id):
            await c.answer("Faqat rahbar.", show_alert=True)
            return
        items = await S.load_holidays(s)
    text, kb = list_view(items, today())
    await c.answer()
    await c.message.answer(text, reply_markup=kb)


@router.callback_query(F.data == "hol:add")
async def hol_add(c: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(H.text)
    await c.answer()
    await c.message.answer("Dam olish kunini yozing:\n• bitta kun: <code>31.12</code>\n"
                           "• oraliq: <code>30.12-02.01</code>\nOxiriga izoh yozish mumkin: "
                           "<code>30.12-02.01 Yangi yil</code>\nBekor qilish: /start")


@router.message(H.text)
async def hol_text(m: Message, state: FSMContext) -> None:
    r = parse_range(m.text or "", today())
    if isinstance(r, str):
        await m.answer("⚠️ " + r)
        return
    a, b, note = r
    async with Session() as s:
        ex = await exams_in(s, a, b)
    await state.update_data(a=a.isoformat(), b=b.isoformat(), note=note)
    from app.bot.exams import fmt_day
    exl = "\n".join(f"• {g.name} · {fmt_day(e.date)}" for e, g in ex[:20]) + (f"\n…yana {len(ex) - 20} ta" if len(ex) > 20 else "")
    await m.answer(f"🏖 <b>{fmt_range(a, b)}</b>" + (f" — {note}" if note else "") + " dam olish kuni bo'lsinmi?\n\n"
                   "• Darslar bo'lmaydi, davomat so'ralmaydi.\n• Jarima va bonus ballari yozilmaydi.\n"
                   "• O'quvchi to'lovi va o'qituvchi ulushi o'zgarmaydi.\n"
                   + (f"• Shu kunlardagi <b>{len(ex)} ta nazorat bekor bo'ladi</b> (o'tkazuvchi va ota-onalarga xabar boradi):\n{exl}"
                      if ex else "• Shu kunlarda rejalashtirilgan nazorat yo'q.")
                   + "\n\nBarcha xodimlarga xabar yuboriladi.",
                   reply_markup=IM(inline_keyboard=[[IB(text="✅ Ha, saqlash", callback_data="hol:ok"),
                                                     IB(text="⬅️ Yo'q", callback_data="hol:list")]]))


@router.callback_query(F.data == "hol:ok")
async def hol_ok(c: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    d = await state.get_data()
    await state.clear()
    if not d.get("a"):
        await c.answer("Qaytadan boshlang.", show_alert=True)
        return
    a, b = date.fromisoformat(d["a"]), date.fromisoformat(d["b"])
    r = await add_holiday(bot, c.from_user.id, a, b, d.get("note") or "")
    if r.get("err"):
        await c.answer(r["err"], show_alert=True)
        return
    await c.answer("Saqlandi")
    await c.message.edit_text(f"✅ Dam olish kuni saqlandi: {fmt_range(a, b)}" + (f" — {d['note']}" if d.get("note") else "")
                              + (f"\nBekor qilingan nazoratlar: {len(r['cancelled'])} ta." if r["cancelled"] else ""))


@router.callback_query(F.data.startswith("hol:del:"))
async def hol_del(c: CallbackQuery) -> None:
    r = await remove_holiday(c.from_user.id, int(c.data.split(":")[2]))
    if r.get("err"):
        await c.answer(r["err"], show_alert=True)
        return
    x = r["item"]
    await c.answer("Olib tashlandi")
    await c.message.edit_text(f"🗑 {fmt_range(date.fromisoformat(x['start']), date.fromisoformat(x['end']))} endi dam olish "
                              "kuni emas. Darslar odatdagidek. Bekor qilingan nazoratlar qayta tiklanmaydi — "
                              "kerak bo'lsa «📝 Nazoratlar» orqali qo'shing.")


# =================== oylik sanasi ===================
def parse_day_hour(text: str) -> tuple[int, int | None] | None:
    """«28» → (28, None), «28 13:00» → (28, 13). Faqat butun soat (oy har soat boshida yopiladi)."""
    m = re.fullmatch(r"\s*(\d{1,2})(?:\s+(\d{1,2})(?::00)?)?\s*", text or "")
    if not m or not 10 <= int(m[1]) <= 31 or (m[2] and not 8 <= int(m[2]) <= 22):
        return None
    return int(m[1]), int(m[2]) if m[2] else None


async def set_payday(tg: int, day: int | None, hour: int | None = None) -> dict:
    """day=None — eski tartibga qaytish (oyning so'nggi kuni 14:00). Joriy oy uchun tanlangan sana hali o'tmagan bo'lsa
    joriy oydan, aks holda keyingi oydan amal qiladi."""
    n = now_local()
    async with Session() as s:
        st = await _boss(s, tg)
        if not st:
            return {"err": "Faqat rahbar."}
        if day is not None and not 10 <= day <= 31:
            return {"err": "Sana 10 dan 31 gacha bo'lsin."}
        items = await PR.load_payday(s)
        cur = PR.current_month(n)                   # hali yopilmagan oy
        frm = cur
        if f"{n:%Y-%m}" == cur and day is not None:
            from calendar import monthrange
            d_ = min(day, monthrange(n.year, n.month)[1])
            if (datetime(n.year, n.month, d_, 23, 59, 59) if hour is None else datetime(n.year, n.month, d_, hour)) <= n:
                frm = PR.next_month(cur)            # bu oyda tanlangan sana o'tib ketgan — keyingi oydan
        if await s.get(Setting, f"closed_{frm}"):
            frm = PR.next_month(frm)
        items = [x for x in items if x["from"] < frm] + [
            {"from": frm, "day": day or 0, "by": st.id, **({"hour": hour} if day and hour is not None else {})}]
        row = await s.get(Setting, PR.PAYDAY_KEY)
        if row:
            row.value = {"items": items}
        else:
            s.add(Setting(key=PR.PAYDAY_KEY, value={"items": items}))
        await S.audit(s, st, "oylik_sanasi", day=day, hour=hour, from_month=frm)
        await s.commit()
        await PR.load_payday(s)
    y, m = map(int, frm.split("-"))
    return {"from": frm, "label": PR.close_label(y, m)}


def payday_text() -> str:
    n = now_local()
    cur = PR.current_month(n)
    y, m = map(int, cur.split("-"))
    nxt = PR.next_month(cur)
    ny, nm = map(int, nxt.split("-"))
    rule, hour = PR.payday_rule(cur), PR.payday_hour(cur)
    one_off = rule and (rule, hour) != (PR.payday_rule(nxt), PR.payday_hour(nxt))
    at = "kun oxiri" if hour is None else f"soat {hour}:00"
    return ("📅 <b>Oylik sanasi</b>\n"
            f"Hozir: {('faqat shu oy ' if one_off else 'har oyning ') + str(rule) + '-sanasi (' + at + ')' if rule else 'oyning so' + chr(39) + 'nggi kuni 14:00'}.\n\n"
            f"• {cur} oyligi: {PR.close_label(y, m)} yopiladi.\n"
            f"• {nxt} oyligi: {PR.close_label(ny, nm)} yopiladi.\n\n"
            "Shu vaqtgacha tushgan to'lovlar shu oy oyligiga hisoblanadi, keyin tushganlari avtomatik keyingi oyga "
            "o'tadi. Oy yopilgach (kun oxirida bo'lsa — ertasi 09:00, soat tanlansa — darhol) hisob-kitob va «💸 Oylik berish» tayyor bo'ladi.")


def payday_kb() -> IM:
    days = [20, 25, 28, 30]
    return IM(inline_keyboard=[[IB(text=f"{d}-sana", callback_data=f"pday:set:{d}") for d in days],
                               [IB(text="✏️ Boshqa sana", callback_data="pday:ask"),
                                IB(text="↩️ Oy oxiri (eski)", callback_data="pday:set:0")]])


@router.callback_query(F.data == "pday:menu")
async def pday_menu(c: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    async with Session() as s:
        if not await _boss(s, c.from_user.id):
            await c.answer("Faqat rahbar.", show_alert=True)
            return
        await PR.load_payday(s)
    await c.answer()
    await c.message.answer(payday_text(), reply_markup=payday_kb())


@router.callback_query(F.data == "pday:ask")
async def pday_ask(c: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(H.day)
    await c.answer()
    await c.message.answer("Oylik qaysi sanada chiqsin? 10 dan 31 gacha raqam yozing (masalan 25). Soati bilan ham bo'ladi: 28 13:00")


async def _pday_done(msg: Message, tg: int, day: int | None, edit: bool, hour: int | None = None) -> None:
    r = await set_payday(tg, day, hour)
    if r.get("err"):
        await msg.answer("⚠️ " + r["err"])
        return
    text = (f"✅ Saqlandi. {r['from']} oyidan boshlab oylik "
            + (f"har oyning {day}-sanasi " + ("kun oxirida" if hour is None else f"soat {hour}:00 da") if day else "oyning so'nggi kuni 14:00 da")
            + f" yopiladi ({r['from']}: {r['label']}).\n\n" + payday_text())
    if edit:
        await msg.edit_text(text, reply_markup=payday_kb())
    else:
        await msg.answer(text, reply_markup=payday_kb())


@router.callback_query(F.data.startswith("pday:set:"))
async def pday_set(c: CallbackQuery) -> None:
    day = int(c.data.split(":")[2]) or None
    await c.answer()
    await _pday_done(c.message, c.from_user.id, day, True)


@router.message(H.day)
async def pday_text(m: Message, state: FSMContext) -> None:
    r = parse_day_hour(m.text or "")
    if not r:
        await m.answer("10 dan 31 gacha raqam yozing (masalan 25 yoki 28 13:00).")
        return
    await state.clear()
    await _pday_done(m, m.from_user.id, r[0], False, r[1])


# =================== 2026-yil dekabr: rahbar so'ragan bir martalik sozlama ===================
# Dekabr oyligi 28.12 soat 13:00 da yopiladi (faqat dekabr; yanvardan oldingi qoida davom etadi), 28.12–03.01 — tatil.
# Oylik vaqti bot ishga tushganda o'zi qo'yiladi. Tatil esa rahbar tugmasi bilan: u hamma xodimga va nazorati bekor
# bo'lgan guruhlarning ota-onalariga xabar yuboradi.
DEC_KEY = "setup_dec28_2026"
DEC_CLOSE = datetime(2026, 12, 28, 13)
NY_HOLIDAY = (date(2026, 12, 28), date(2027, 1, 3), "Yangi yil ta'tili")


async def apply_dec28(bot: Bot | None) -> bool:
    n = now_local()
    a, b, note = NY_HOLIDAY
    async with Session() as s:
        if await s.get(Setting, DEC_KEY) or n.date() > b:
            return False
        items = await PR.load_payday(s)
        closing = n < DEC_CLOSE and not await s.get(Setting, "closed_2026-12")
        if closing:
            prev = {"day": PR.payday_rule("2026-12") or 0}
            if PR.payday_hour("2026-12") is not None:
                prev["hour"] = PR.payday_hour("2026-12")
            items = [x for x in items if x["from"] != "2026-12"] + [{"from": "2026-12", "day": 28, "hour": 13}]
            if not any(x["from"] == "2027-01" for x in items):
                items.append({"from": "2027-01", **prev})
            items.sort(key=lambda x: x["from"])
            row = await s.get(Setting, PR.PAYDAY_KEY)
            if row:
                row.value = {"items": items}
            else:
                s.add(Setting(key=PR.PAYDAY_KEY, value={"items": items}))
            await S.audit(s, None, "oylik_sanasi", day=28, hour=13, from_month="2026-12")
        s.add(Setting(key=DEC_KEY, value={"at": f"{n:%Y-%m-%d %H:%M}"}))
        hol = await S.load_holidays(s)
        have = any(x["start"] <= a.isoformat() and x["end"] >= b.isoformat() for x in hol)
        n_ex = len(await exams_in(s, a, b))
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
        await s.commit()
        await PR.load_payday(s)
    text = []
    if closing:
        text.append(f"📅 <b>Dekabr oyligi {PR.close_label(2026, 12)} hisoblanadi.</b>\nShungacha kiritilgan to'lovlar dekabr "
                    f"oyligiga, keyingilari yanvarga o'tadi. Yanvar oyligi: {PR.close_label(2027, 1)}.")
    if not have:
        text.append(f"🏖 <b>Tatil: {fmt_range(a, b)}</b> (4-yanvarda dars bor)\n• Kurs to'lovlari o'zgarmaydi, onlayn test ochiq.\n"
                    + (f"• Shu kunlardagi {n_ex} ta nazorat bekor bo'ladi, ota-onalarga xabar boradi.\n" if n_ex else "")
                    + "• Hamma xodimga xabar yuboriladi.\n\nTatilni yoqish uchun tugmani bosing:")
    kb = None if have else IM(inline_keyboard=[[IB(text=f"✅ Tatilni yoqish ({a:%d.%m}–{b:%d.%m})", callback_data="hol:ny")]])
    if bot and text:
        for x in bosses:
            await send(bot, x, "\n\n".join(text), reply_markup=kb)
    return True


@router.callback_query(F.data == "hol:ny")
async def hol_ny(c: CallbackQuery, bot: Bot) -> None:
    a, b, note = NY_HOLIDAY
    if today() > b:
        await c.answer("Tatil muddati o'tib ketgan.", show_alert=True)
        return
    async with Session() as s:
        if any(x["start"] == a.isoformat() and x["end"] == b.isoformat() for x in await S.load_holidays(s)):
            await c.answer("Tatil allaqachon yoqilgan.", show_alert=True)
            return
    await c.answer("Saqlanmoqda…")
    r = await add_holiday(bot, c.from_user.id, a, b, note)
    if r.get("err"):
        await c.message.answer("⚠️ " + r["err"])
        return
    await c.message.edit_text(f"✅ Tatil yoqildi: {fmt_range(a, b)}. 4-yanvarda darslar odatdagidek."
                              + (f"\nBekor qilingan nazoratlar: {len(r['cancelled'])} ta." if r["cancelled"] else ""))
