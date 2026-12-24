"""📅 O'quvchi davomat tarixi (rahbar): guruhga qo'shilgandan beri barcha darslar, oylar bo'yicha, tahrirlash bilan.
Har o'zgarish qayta hisoblanadi: davomat/vazifa/baho coinlari, ota-onaga «tuzatildi» xabari, kelmagan bo'lsa
adminga qo'ng'iroq topshirig'i, audit. Yopilgan oy (oylik hisoblangan) — tahrirlanmaydi."""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app import services as S
from app.bot.notify import send
from app.config import settings
from app.db.models import Attendance, Enrollment, Group, Lesson, Staff, Student
from app.db.session import Session

router = Router()
TZ = ZoneInfo(settings.timezone)
MARK_ICON = {"k": "✅", "l": "🕒", "y": "❌", None: "▫️"}
MARK_NAME = {"k": "keldi", "l": "kechikdi", "y": "kelmadi"}
HW_ICON = {"done": "📗", "part": "📙", "none": "📕", None: "·"}
HW_NAME = {"done": "bajardi", "part": "qisman", "none": "bajarmadi"}
GRADE_SHORT = {"alo": "A'lo", "yaxshi": "Yaxshi", "qoniqarli": "Qoniq.", "yomon": "Yomon"}
MONTHS = ["", "yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentyabr", "oktyabr",
          "noyabr", "dekabr"]
_KEEP = object()


def today() -> date:
    return datetime.now(TZ).date()


def ym(d: date) -> str:
    return f"{d:%Y-%m}"


def add_month(month: str, k: int) -> str:
    y, m = map(int, month.split("-"))
    i = y * 12 + (m - 1) + k
    return f"{i // 12}-{i % 12 + 1:02d}"


def month_title(month: str) -> str:
    y, m = map(int, month.split("-"))
    return f"{MONTHS[m]} {y}"


# ---------------------------------------------------------------- ma'lumot
async def history(s, eid: int) -> tuple[Enrollment, list[tuple[Lesson, Attendance | None]]]:
    """Guruh darslari (qo'shilgan kundan bugungacha) + o'quvchining yozuvi (bo'lmasa None)."""
    enr = await s.get(Enrollment, eid, options=[selectinload(Enrollment.student), selectinload(Enrollment.group)])
    q = select(Lesson).where(Lesson.group_id == enr.group_id, Lesson.date >= enr.join_date, Lesson.date <= today())
    if enr.left_date:
        q = q.where(Lesson.date <= enr.left_date)
    lessons = list((await s.execute(q.order_by(Lesson.date))).scalars())
    atts = {a.lesson_id: a for a in (await s.execute(select(Attendance).where(Attendance.enrollment_id == eid))).scalars()}
    # yozuvi bor, lekin sana oralig'idan tashqari darslar ham ko'rinsin (tarix yo'qolmasin)
    have = {les.id for les in lessons}
    extra = [x for x in atts if x not in have]
    if extra:
        lessons += list((await s.execute(select(Lesson).where(Lesson.id.in_(extra)))).scalars())
        lessons.sort(key=lambda x: x.date)
    return enr, [(les, atts.get(les.id)) for les in lessons]


def stats(rows: list[tuple[Lesson, Attendance | None]]) -> dict:
    marks = [a.mark for les, a in rows if a and a.mark and not les.cancelled]
    hws = [a.homework for les, a in rows if a and a.homework]
    n = len(marks)
    return {"n": n, "k": marks.count("k"), "l": marks.count("l"), "y": marks.count("y"),
            "att": round(100 * (n - marks.count("y")) / n) if n else None,
            "hw_n": len(hws), "hw": round(100 * hws.count("done") / len(hws)) if hws else None,
            "missing": sum(1 for les, a in rows if not (a and a.mark) and not les.cancelled)}


def lesson_line(les: Lesson, a: Attendance | None) -> str:
    if les.cancelled:
        return f"🚫 {les.date:%d.%m} — dars bekor" + (f" ({les.cancel_reason})" if les.cancel_reason else "")
    mark = a.mark if a else None
    parts = [f"{MARK_ICON[mark]} {les.date:%d.%m} {MARK_NAME.get(mark, 'belgilanmagan')}"]
    if mark == "y":
        parts.append(f"· sabab: {a.absence_reason}" + (f" ({a.absence_note})" if a.absence_note else "") if a.absence_reason else "· sabab kiritilmagan")
    elif mark:
        if a.homework:
            parts.append(f"· {HW_ICON[a.homework]} vazifa {HW_NAME[a.homework]}")
        if a.grade:
            parts.append(f"· baho: {GRADE_SHORT.get(a.grade, a.grade)}")
    return " ".join(parts)


async def _boss(s, tg: int):
    st = (await S.who_by_tg(s, tg)).staff
    return st if st and st.current_role == "rahbar" else None


def _locked(s_closed: bool) -> str:
    return "🔒 " if s_closed else ""


# ---------------------------------------------------------------- ekranlar
async def view_month(tg: int, eid: int, month: str | None = None) -> tuple[str, IM] | str:
    async with Session() as s:
        if not await _boss(s, tg):
            return "Faqat rahbar."
        enr, rows = await history(s, eid)
        from app.bot.fixes import month_closed
        months = sorted({ym(les.date) for les, _ in rows}) or [ym(today())]
        month = month if month in months else months[-1]
        closed = await month_closed(s, date(int(month[:4]), int(month[5:]), 1))
        y_, m_ = int(month[:4]), int(month[5:])
        att_on = await S.att_pay_on(s, eid, y_, m_)
        ms_pay = await S.month_status(s, enr, y_, m_) if enr.group else None
        fee_full = await S.enrollment_fee(s, enr, y_, m_)
        cnt = await S.att_count(s, enr, y_, m_) if att_on else None
        again = S.net_amount(enr, fee_full, min(cnt["att"] + cnt["future"], cnt["n"]), cnt["n"]) if cnt and cnt["n"] else 0
    st = stats(rows)
    mrows = [(les, a) for les, a in rows if ym(les.date) == month]
    head = [f"📅 <b>{enr.student.full_name}</b> · {enr.group.name}",
            f"Qo'shilgan: {enr.join_date:%d.%m.%Y}" + (f" · ketgan: {enr.left_date:%d.%m.%Y}" if enr.left_date else "")]
    if st["n"]:
        head.append(f"<b>Butun tarix:</b> {st['n']} dars · ✅ {st['k']} · 🕒 {st['l']} · ❌ {st['y']} · "
                    f"davomat <b>{st['att']}%</b>" + (f" · vazifa {st['hw']}% ({st['hw_n']} ta)" if st["hw"] is not None else ""))
    if st["missing"]:
        head.append(f"⚠️ Davomati belgilanmagan darslar: {st['missing']} ta")
    ms = stats(mrows)
    head.append(f"\n<b>{month_title(month)}</b>" + (" 🔒 oy yopilgan — tuzatish mumkin: o'qituvchi/admin bonusiga farq keyingi oyga qo'shiladi" if closed else "")
                + (f" · davomat {ms['att']}%" if ms["att"] is not None else ""))
    head += [lesson_line(les, a) for les, a in reversed(mrows)] or ["Bu oyda dars yo'q."]
    if ms_pay is not None:
        if att_on and ms_pay.by_att:
            a_, n_, f_ = ms_pay.by_att
            net = S.net_amount(enr, fee_full)                 # dars narxi chegirma ayirilgan oylikdan
            head.append(f"\n💵 <b>Bu oy to'lovi: faqat kelgan kunlari uchun</b> — {a_} ta kelgan"
                        + (f" + {f_} ta qolgan" if f_ else "") + f" dars × "
                        f"{S.fmt_som(round(net / n_)) if n_ else '—'} = <b>{S.fmt_som(ms_pay.payable)}</b> "
                        + (f"(chegirma bilan oylik {S.fmt_som(net)}, chegirmasiz {S.fmt_som(fee_full)})" if net != fee_full
                           else f"(to'liq oy {S.fmt_som(fee_full)})") + (f" · to'langan {S.fmt_som(ms_pay.paid)}" if ms_pay.paid else "")
                        + "\n<i>🔒 Summa qotirilgan — o'zi o'zgarmaydi.</i>"
                        + (f"\n<i>🏖 Tatilga tushgan {ms_pay.hol_days} ta dars hisobga kirmadi.</i>" if ms_pay.hol_days else "")
                        + (f"\n🔄 Hozirgi davomat bilan qayta hisoblansa: <b>{S.fmt_som(again)}</b>" if again != ms_pay.payable else ""))
        elif ms_pay.forgiven:
            head.append("\n💵 Bu oy to'lovdan kechilgan — 0 so'm.")
        else:
            head.append(f"\n💵 Bu oy to'lovi: {S.fmt_som(ms_pay.payable)}" + (" (qo'lda belgilangan)" if ms_pay.manual else "") + (f" · to'langan {S.fmt_som(ms_pay.paid)}" if ms_pay.paid else ""))
    special = att_on or bool(ms_pay and ms_pay.manual)
    kb = [[IB(text="↩️ Odatdagi hisobga qaytarish" if special else "💵 Faqat kelgan kunlari uchun hisoblash",
              callback_data=f"ahp:{eid}:{month}:{0 if special else 1}")]]
    if att_on and ms_pay and ms_pay.by_att and again != ms_pay.payable:
        kb.insert(0, [IB(text=f"🔄 Qayta hisoblash: {S.fmt_som(again)}", callback_data=f"ahp:{eid}:{month}:1")])
    for les, a in reversed(mrows):
        if not les.cancelled:
            kb.append([IB(text=f"{_locked(closed)}✏️ {les.date:%d.%m} · {MARK_NAME.get(a.mark if a else None, 'belgilanmagan')}",
                          callback_data=f"ahe:{eid}:{les.id}")])
    i = months.index(month)
    nav = []
    if i > 0:
        nav.append(IB(text=f"◀️ {MONTHS[int(months[i - 1][5:])]}", callback_data=f"aht:{eid}:{months[i - 1]}"))
    if i < len(months) - 1:
        nav.append(IB(text=f"{MONTHS[int(months[i + 1][5:])]} ▶️", callback_data=f"aht:{eid}:{months[i + 1]}"))
    if nav:
        kb.append(nav)
    return "\n".join(head), IM(inline_keyboard=kb)


async def view_edit(tg: int, eid: int, lid: int) -> tuple[str, IM] | str:
    async with Session() as s:
        if not await _boss(s, tg):
            return "Faqat rahbar."
        les = await s.get(Lesson, lid)
        enr = await s.get(Enrollment, eid, options=[selectinload(Enrollment.student), selectinload(Enrollment.group)])
        if not les or not enr or enr.group_id != les.group_id:
            return "Dars topilmadi."
        a = (await s.execute(select(Attendance).where(Attendance.lesson_id == lid, Attendance.enrollment_id == eid))).scalar_one_or_none()
    mark = a.mark if a else None
    txt = [f"✏️ <b>{enr.student.full_name}</b> · {enr.group.name} · {les.date:%d.%m.%Y}",
           lesson_line(les, a), "",
           "Tugmani bossangiz o'zgarish darhol saqlanadi: coinlar qayta hisoblanadi, ota-onaga «tuzatildi» xabari boradi."]
    pick = lambda cur, val: ("● " if cur == val else "") # noqa: E731
    kb = [[IB(text=f"{pick(mark, k)}{MARK_ICON[k]} {MARK_NAME[k]}", callback_data=f"ahm:{eid}:{lid}:{k}") for k in ("k", "l", "y")]]
    if mark in ("k", "l"):
        kb.append([IB(text=f"{pick(a.homework, k)}{HW_ICON[k]} vazifa: {HW_NAME[k]}", callback_data=f"ahw:{eid}:{lid}:{k}")
                   for k in ("done", "part", "none")])
        kb.append([IB(text=f"{pick(a.grade, k)}{GRADE_SHORT[k]}", callback_data=f"ahg:{eid}:{lid}:{k}") for k in ("alo", "yaxshi")])
        kb.append([IB(text=f"{pick(a.grade, k)}{GRADE_SHORT[k]}", callback_data=f"ahg:{eid}:{lid}:{k}") for k in ("qoniqarli", "yomon")]
                  + [IB(text="Bahosiz", callback_data=f"ahg:{eid}:{lid}:x")])
    if mark == "y":
        from app.bot.handlers import REASONS
        kb += [[IB(text=f"{pick(a.absence_reason, v)}{v}", callback_data=f"ahr:{eid}:{lid}:{k}")] for k, v in REASONS.items()]
    kb.append([IB(text="⬅️ Tarixga qaytish", callback_data=f"aht:{eid}:{ym(les.date)}")])
    return "\n".join(txt), IM(inline_keyboard=kb)


# ---------------------------------------------------------------- yopilgan oyni tuzatish: keyingi oyga farq
async def _kpi_targets(s, les: Lesson) -> list[tuple[Staff, str]]:
    """Davomat ko'rsatkichi bonus ballariga ta'sir qiladigan xodimlar: guruh o'qituvchisi, yordamchisi, adminlar."""
    from app import payroll as PR
    g = await s.get(Group, les.group_id)
    out: list[tuple[Staff, str]] = []
    for sid, role in ((g.teacher_id, "oqituvchi"), (g.assistant_id, "yordamchi")):
        st = await s.get(Staff, sid) if sid else None
        if st and PR.has_role(st, role):
            out.append((st, role))
    for st in await S.staff_with_role(s, "admin"):
        out.append((st, "admin"))
    return out


async def _kpi_snapshot(s, les: Lesson) -> dict[tuple[int, str], int]:
    from app import payroll as PR
    month = ym(les.date)
    return {(st.id, role): (await PR.kpi_points(s, st, role, month))[0] for st, role in await _kpi_targets(s, les)}


async def _carry_kpi(bot: Bot, lid: int, before: dict[tuple[int, str], int]) -> list[str]:
    """Tuzatishdan keyingi bonus ballari farqi → keyingi (joriy) oyning «qoldiq» yozuviga (so'm bilan).
    Yopilgan oyning o'z yozuvi o'zgarmaydi; farq ikki marta hisoblanmaydi (har safar oldin/keyin solishtiriladi)."""
    from app import payroll as PR
    from app.db.models import BonusLedger
    notes, tell = [], []
    async with Session() as s:
        les = await s.get(Lesson, lid)
        month = ym(les.date)
        after = await _kpi_snapshot(s, les)
        cur = PR.current_month(datetime.now(TZ).replace(tzinfo=None))
        for (sid, role), pts in after.items():
            delta = pts - before.get((sid, role), pts)
            if not delta:
                continue
            row = (await s.execute(select(BonusLedger).where(BonusLedger.staff_id == sid, BonusLedger.month == month,
                                                             BonusLedger.role == role))).scalars().first()
            if not row or not row.value:
                continue
            amount = delta * row.value
            s.add(BonusLedger(staff_id=sid, month=cur, role="qoldiq", points=0, value=0, amount=amount, status="yigilmoqda"))
            st = await s.get(Staff, sid)
            notes.append(f"{st.full_name}: {month} bonus balli {delta:+d} ({S.fmt_som(amount)}) → {cur} hisobiga")
            if st.tg_id:
                tell.append((st.tg_id, f"✏️ {month} oyi davomati rahbar tomonidan tuzatildi. Bonusingizga {S.fmt_som(amount)} "
                                       f"({delta:+d} ball) farq {cur} oyi hisobiga qo'shildi."))
        await s.commit()
    for tg, text in tell:
        await send(bot, tg, text)
    return notes


# ---------------------------------------------------------------- o'zgartirish (to'liq qayta hisob bilan)
async def apply_change(bot: Bot, tg: int, eid: int, lid: int, *, mark: str | None = None, hw: str | None = None,
                       grade=_KEEP, reason: str | None = None) -> dict:
    """Bitta o'quvchining bitta darsini o'zgartiradi. {"err"} yoki {"ok": True, "notes": [...]}."""
    from app.bot import fixes as FX
    from app.bot.handlers import REASONS
    notes: list[str] = []
    async with Session() as s:
        st = await _boss(s, tg)
        if not st:
            return {"err": "Faqat rahbar."}
        les = await s.get(Lesson, lid)
        enr = await s.get(Enrollment, eid, options=[selectinload(Enrollment.student)])
        if not les or not enr or enr.group_id != les.group_id:
            return {"err": "Dars topilmadi."}
        err = await FX.lesson_fix_error(s, st, les, allow_closed=True)
        if err:
            return {"err": err}
        closed = await FX.month_closed(s, les.date) and les.date != today()
        before = await _kpi_snapshot(s, les) if closed else {}
        att = (await s.execute(select(Attendance).where(Attendance.lesson_id == lid, Attendance.enrollment_id == eid))).scalar_one_or_none()
        if not att:                                           # o'quvchi o'sha dars yozuvida yo'q edi — yozuv ochiladi
            att = Attendance(lesson_id=lid, enrollment_id=eid, mark=None)
            s.add(att)
            await s.commit()
        old = (att.mark, att.homework, att.grade, att.absence_reason)
        student_name, gname, ldate, parent_ids = enr.student.full_name, "", les.date, await S.parent_tg_ids(s, enr.student_id)
        gname = (await s.get(Group, les.group_id)).name
    if mark and mark != old[0]:
        r = await FX.fix_attendance(bot, tg, lid, {eid: mark}, allow_closed=True)     # coin qaytarish, ota-ona xabari, admin qo'ng'irog'i
        if r.get("err"):
            return r
        notes.append(f"davomat: {MARK_NAME.get(old[0], 'belgilanmagan')} → {MARK_NAME[mark]}")
    async with Session() as s:
        st = await _boss(s, tg)
        les = await s.get(Lesson, lid)
        att = (await s.execute(select(Attendance).where(Attendance.lesson_id == lid, Attendance.enrollment_id == eid))).scalar_one()
        if (hw is not None or grade is not _KEEP) and att.mark not in ("k", "l"):
            return {"err": "Kelmagan (yoki belgilanmagan) o'quvchiga vazifa va baho qo'yilmaydi. Avval davomatni belgilang."}
        if hw is not None and hw != att.homework:
            await S.save_homework(s, les, {eid: hw}, st)
            notes.append(f"vazifa: {HW_NAME.get(old[1], '—')} → {HW_NAME[hw]}")
        if grade is not _KEEP:
            g = None if grade == "x" else grade
            if g != att.grade:
                await S.save_grades(s, les, {eid: g}, st)
                notes.append(f"baho: {GRADE_SHORT.get(old[2], '—')} → {GRADE_SHORT.get(g, 'bahosiz')}")
        if reason and att.mark == "y" and REASONS.get(reason) != att.absence_reason:
            att.absence_reason = REASONS[reason]
            notes.append(f"sabab: {REASONS[reason]}")
        if notes:
            await S.audit(s, st, "davomat_tarix_tahrir", student=student_name, group=gname, date=f"{ldate}",
                          before={"mark": old[0], "hw": old[1], "grade": old[2], "reason": old[3]}, changes=notes)
        await s.commit()
    if notes and closed:
        notes += await _carry_kpi(bot, les.id, before)
    if notes and not (mark and mark != old[0]):            # davomat o'zgarmagan — ota-onaga alohida xabar (u fix_attendance'da ketgan)
        for t in parent_ids:
            await send(bot, t, f"✏️ <b>Yozuv tuzatildi</b>\n{gname} · {ldate:%d.%m}\n{student_name}: " + "; ".join(notes))
    return {"ok": True, "notes": notes}


async def _after(c: CallbackQuery, bot: Bot, eid: int, lid: int, **kw) -> None:
    r = await apply_change(bot, c.from_user.id, eid, lid, **kw)
    if r.get("err"):
        await c.answer(r["err"], show_alert=True)
        return
    await c.answer("Saqlandi, qayta hisoblandi" if r["notes"] else "O'zgarish yo'q")
    v = await view_edit(c.from_user.id, eid, lid)
    if not isinstance(v, str):
        await c.message.edit_text(v[0], reply_markup=v[1])


# ---------------------------------------------------------------- tugmalar
@router.callback_query(F.data.startswith("ahs:"))
async def open_student(c: CallbackQuery) -> None:
    sid = int(c.data.split(":")[1])
    async with Session() as s:
        if not await _boss(s, c.from_user.id):
            await c.answer("Faqat rahbar.", show_alert=True)
            return
        stu = await s.get(Student, sid)
        enrs = list((await s.execute(select(Enrollment).where(Enrollment.student_id == sid).options(selectinload(Enrollment.group))
                                     .order_by(Enrollment.join_date.desc()))).scalars())
    if not enrs:
        await c.answer("Guruhi yo'q.", show_alert=True)
        return
    await c.answer()
    if len(enrs) == 1:
        v = await view_month(c.from_user.id, enrs[0].id)
        await c.message.answer(v[0], reply_markup=v[1]) if not isinstance(v, str) else await c.message.answer(v)
        return
    await c.message.answer(f"📅 <b>{stu.full_name}</b> — qaysi guruh tarixi?", reply_markup=IM(inline_keyboard=[
        [IB(text=f"{e.group.name}" + ("" if e.active else " (chiqqan)"), callback_data=f"aht:{e.id}:0")] for e in enrs]))


@router.callback_query(F.data.startswith("aht:"))
async def month_view(c: CallbackQuery) -> None:
    _, eid, month = c.data.split(":")
    v = await view_month(c.from_user.id, int(eid), month if month != "0" else None)
    if isinstance(v, str):
        await c.answer(v, show_alert=True)
        return
    await c.answer()
    try:
        await c.message.edit_text(v[0], reply_markup=v[1])
    except Exception:
        await c.message.answer(v[0], reply_markup=v[1])


@router.callback_query(F.data.startswith("ahe:"))
async def edit_view(c: CallbackQuery) -> None:
    _, eid, lid = c.data.split(":")
    v = await view_edit(c.from_user.id, int(eid), int(lid))
    if isinstance(v, str):
        await c.answer(v, show_alert=True)
        return
    from app.bot.fixes import lesson_fix_error
    async with Session() as s:
        err = await lesson_fix_error(s, await _boss(s, c.from_user.id), await s.get(Lesson, int(lid)), allow_closed=True)
    if err:
        await c.answer(err, show_alert=True)
        return
    await c.answer()
    await c.message.edit_text(v[0], reply_markup=v[1])


@router.callback_query(F.data.startswith("ahm:"))
async def set_mark(c: CallbackQuery, bot: Bot) -> None:
    _, eid, lid, k = c.data.split(":")
    await _after(c, bot, int(eid), int(lid), mark=k)


@router.callback_query(F.data.startswith("ahw:"))
async def set_hw(c: CallbackQuery, bot: Bot) -> None:
    _, eid, lid, k = c.data.split(":")
    await _after(c, bot, int(eid), int(lid), hw=k)


@router.callback_query(F.data.startswith("ahg:"))
async def set_grade(c: CallbackQuery, bot: Bot) -> None:
    _, eid, lid, k = c.data.split(":")
    await _after(c, bot, int(eid), int(lid), grade=k)


@router.callback_query(F.data.startswith("ahr:"))
async def set_reason(c: CallbackQuery, bot: Bot) -> None:
    _, eid, lid, k = c.data.split(":")
    await _after(c, bot, int(eid), int(lid), reason=k)


async def lock_old(bot: Bot | None) -> int:
    """Ishga tushganda: ilgari yoqilgan «kelgan kunlari» summalari o'zgarmay qotiriladi va rahbarga ro'yxat boradi (bir marta)."""
    async with Session() as s:
        items = await S.lock_old_att(s)
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
        await s.commit()
    if items and bot:
        from app.bot.notify import send
        for i in range(0, len(items), 30):
            part = items[i:i + 30]
            text = ("🔒 <b>«Kelgan kunlari uchun» yoqilgan o'quvchilar</b>\nSummalari o'zgarmadi va qotirildi. "
                    "Tatil darslarisiz hisobga o'tkazish uchun o'quvchini oching va «🔄 Qayta hisoblash» ni bosing.\n\n"
                    + "\n".join(f"• {x['name']} · {x['group']} ({x['month']}): <b>{S.fmt_som(x['now'])}</b>"
                                + (f" → qayta hisoblansa {S.fmt_som(x['new'])}" if x["new"] != x["now"] else "") for x in part))
            kb = IM(inline_keyboard=[[IB(text=x["name"], callback_data=f"aht:{x['eid']}:{x['month']}")]
                                     for x in part if x["new"] != x["now"]])
            for b in bosses:
                await send(bot, b, text, reply_markup=kb if kb.inline_keyboard else None)
    return len(items)


@router.callback_query(F.data.startswith("ahn:"))
async def att_pay_now_old(c: CallbackQuery) -> None:
    """Eski xabarlardagi «Faqat hozirgacha kelgani» tugmasi: olib tashlangan (faol o'quvchida keyin qarz chiqarardi)."""
    await c.answer("Bu tugma olib tashlangan: faol o'quvchida qolgan darslar ham hisoblanadi. "
                   "Boshqa summa kerak bo'lsa — «✏️ Summani tahrirlash».", show_alert=True)


@router.callback_query(F.data.startswith("ahp:"))
async def att_pay_toggle(c: CallbackQuery) -> None:
    """Shu oy to'lovini faqat kelgan kunlari bo'yicha hisoblash (yoki odatdagiga qaytarish) — rahbar."""
    _, eid, month, on = c.data.split(":")
    y_, m_ = int(month[:4]), int(month[5:])
    async with Session() as s:
        st = await _boss(s, c.from_user.id)
        if not st:
            await c.answer("Faqat rahbar.", show_alert=True)
            return
        enr = (await s.execute(select(Enrollment).where(Enrollment.id == int(eid))
                               .options(selectinload(Enrollment.group), selectinload(Enrollment.student)))).scalar_one()
        await S.set_att_pay(s, st, enr, y_, m_, on == "1")
        await s.commit()
    await c.answer("Saqlandi: faqat kelgan kunlari uchun" if on == "1" else "Odatdagi hisobga qaytdi")
    v = await view_month(c.from_user.id, int(eid), month)
    if not isinstance(v, str):
        await c.message.edit_text(v[0], reply_markup=v[1])
