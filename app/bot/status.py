"""O'quvchini muzlatish, qaytarish, guruhdan chiqarish; guruhni to'xtatish (yoz); ketish xavfi."""
from __future__ import annotations

import re
from calendar import monthrange
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.bot.notify import send
from app.config import settings
from app.db.models import Attendance, Enrollment, Freeze, Group, Lesson, Payment, Staff, Student
from app.db.session import Session
from app.logic.calendar import is_lesson_day, lesson_dates
from app import services as S

router = Router()
TZ = ZoneInfo(settings.timezone)
FREEZE_ROLES = ("rahbar", "admin", "moliya", "oqituvchi")
LEAVE_ROLES = ("rahbar", "admin", "moliya")
LEAVE_REASONS = {"imtihon": "Sertifikat imtihoniga topshirdi (natija kutilmoqda)", "kochdi": "Ko'chib ketdi", "narx": "Narx qimmat", "vaqt": "Vaqt to'g'ri kelmadi",
                 "markaz": "Boshqa markazga o'tdi", "tugatdi": "Kursni muvaffaqiyatli tugatdi", "maqsad": "Maqsadiga erishdi", "natija": "Natijadan norozi",
                 "ustoz": "O'qituvchidan norozi", "boshqa": "Boshqa sabab"}
UNHAPPY = {"natija", "ustoz"}
OUTCOME_WAIT = {"imtihon", "tugatdi"}         # shu sabab bilan ketsa — «natija kutilmoqda» ro'yxatiga tushadi


def today() -> date:
    return datetime.now(TZ).date()


def month_end(d: date) -> date:
    return d.replace(day=monthrange(d.year, d.month)[1])


def parse_day(text: str, base: date) -> date | None:
    x = re.findall(r"\d+", text or "")
    try:
        d = date(base.year, int(x[1]), int(x[0]))
    except (IndexError, ValueError):
        return None
    if d < base - timedelta(days=60):
        d = d.replace(year=base.year + 1)
    return d


async def _role(tg: int) -> tuple[Staff | None, str]:
    async with Session() as s:
        who = await S.who_by_tg(s, tg)
    return who.staff, (who.staff.current_role if who.staff else "")


async def _family(s, student_id: int) -> list[int]:
    return await S.parent_tg_ids(s, student_id)


async def _sync_student_status(s, stu: Student) -> None:
    enrs = (await s.execute(select(Enrollment).where(Enrollment.student_id == stu.id, Enrollment.active))).scalars().all()
    if not enrs:
        stu.status = "ketgan"
        return
    t = today()
    frozen = [e for e in enrs if await S.is_frozen(s, await s.get(Enrollment, e.id, options=[selectinload(Enrollment.group)]), t)]
    stu.status = "muzlatilgan" if len(frozen) == len(enrs) else "faol"


ADMIN_ROLES = ("rahbar", "admin", "moliya")


def can_unfreeze(staff: Staff | None, g: Group) -> bool:
    """Muzlatishdan ochish: rahbar/admin/moliya — hamma guruhda; o'qituvchi va yordamchi — faqat o'z guruhida.
    (To'lov qarorini baribir faqat moliya va rahbar chiqaradi — fz_decide.)"""
    if not staff:
        return False
    role = staff.current_role
    if role in ADMIN_ROLES:
        return True
    return role in ("oqituvchi", "yordamchi") and staff.id in (g.teacher_id, g.assistant_id)


async def return_from_freeze(s, e: Enrollment, on: date, by: Staff | None, fid: int | None = None) -> dict | None:
    """O'quvchi-guruh muzlatishini `on` dan OLDINGI kunda tugatadi (shu kundan qatnashadi). Qaytarilgan muzlatish yo'q bo'lsa — None.
    Oy ichida qaytsa, to'lov qayta hisobi «kutilmoqda» — FAQAT moliya/rahbar hal qiladi (qaror chiqquncha to'lov o'zgarmaydi).
    Chaqiruvchi commit qiladi; xabarlarni notify_return yuboradi."""
    q = select(Freeze).where(Freeze.enrollment_id == e.id, Freeze.end >= on)
    q = q.where(Freeze.id == fid) if fid else q.where(Freeze.start <= on)
    fs = list((await s.execute(q)).scalars())
    if not fs:
        return None
    new_end, ask, deleted = on - timedelta(days=1), [], 0
    for f in fs:
        if new_end < f.start:
            await s.delete(f)                               # hali boshlanmagan yoki shu kuni boshlangan — bekor
            deleted += 1
        else:
            f.end = new_end
            if new_end != month_end(new_end):
                f.recalc = "kutilmoqda"
                ask.append(f.id)
    await s.flush()
    stu = e.student if "student" in e.__dict__ else await s.get(Student, e.student_id)
    grp = e.group if "group" in e.__dict__ else await s.get(Group, e.group_id)
    await _sync_student_status(s, stu)
    await S.audit(s, by, "muzlatish_tugadi", student=stu.full_name, group=grp.name, date=f"{on:%d.%m}")
    return {"eid": e.id, "sid": stu.id, "name": stu.full_name, "group": grp.name, "gid": grp.id, "on": on, "ask": ask}


async def notify_return(bot: Bot, infos: list[dict], by_name: str = "") -> None:
    """Qaytarilganlar haqida: oila, rahbar/moliya/admin; to'lov qarori so'rovi — moliya va rahbarga."""
    for i in infos:
        async with Session() as s:
            fam = await _family(s, i["sid"])
            staff = [x.tg_id for r in ADMIN_ROLES for x in await S.staff_with_role(s, r) if x.tg_id]
        for x in fam:
            await send(bot, x, f"▶️ {i['name']} «{i['group']}» guruhida darslar davom etadi ({i['on']:%d.%m} dan).")
        note = (f"▶️ <b>Muzlatishdan qaytdi</b>\n{i['name']} · {i['group']} — {i['on']:%d.%m.%Y} dan darsga qatnashmoqda"
                + (f" ({by_name} belgiladi)" if by_name else "") + ".")
        for x in dict.fromkeys(staff):
            await send(bot, x, note)
        for fid in i["ask"]:
            await _ask_finance(bot, fid, extra="▶️ O'quvchi muzlatishdan qaytdi — muddat qisqardi.", to_boss=True)


# ================= o'quvchi-guruh menyusi (o'quvchi kartasidan) =================
@router.callback_query(F.data.startswith("en:"))
async def enr_menu(c: CallbackQuery) -> None:
    eid = int(c.data.split(":")[1])
    st, role = await _role(c.from_user.id)
    async with Session() as s:
        e = await s.get(Enrollment, eid, options=[selectinload(Enrollment.group), selectinload(Enrollment.student)])
        fr = [f for f in await S.freezes_for(s, e) if f.enrollment_id == eid and f.end >= today()]
    lines = [f"<b>{e.student.full_name}</b> · {e.group.name}", f"Qo'shilgan: {e.join_date:%d.%m.%Y}"]
    rows = []
    if fr:
        f = fr[-1]
        lines.append(f"❄️ Muzlatilgan: {f.start:%d.%m} – {f.end:%d.%m} ({f.reason or ''})")
        if role in FREEZE_ROLES or role == "yordamchi":
            rows.append([IB(text="▶️ Muzlatishdan qaytdi", callback_data=f"fzr:{f.id}")])
    elif role in FREEZE_ROLES:
        rows.append([IB(text="❄️ Muzlatish", callback_data=f"fz:{eid}")])
    if role in LEAVE_ROLES:
        rows.append([IB(text="🔀 Boshqa guruhga ko'chirish", callback_data=f"mv:{eid}")])
        rows.append([IB(text="✏️ Xato guruhga yozilgan — tuzatish", callback_data=f"rgfx:{eid}")])
        rows.append([IB(text="🎓 Muvaffaqiyatli tugatdi", callback_data=f"lvr:{eid}:tugatdi")])
        rows.append([IB(text="🚪 Guruhdan chiqarish", callback_data=f"lvq:{eid}")])
    rows.append([IB(text="👤 O'quvchi kartasi", callback_data=f"st:{e.student_id}")])
    await c.message.edit_text("\n".join(lines), reply_markup=IM(inline_keyboard=rows))


# ================= ❄️ muzlatish =================
class Fz(StatesGroup):
    start = State()
    end = State()
    reason = State()


@router.callback_query(F.data.startswith("fz:"))
async def fz_start(c: CallbackQuery, state: FSMContext) -> None:
    t = today()
    await state.clear()
    await state.set_state(Fz.start)
    await state.update_data(eid=int(c.data.split(":")[1]))
    kb = [[IB(text=f"Bugundan ({t:%d.%m})", callback_data=f"fzs:{t.isoformat()}"),
           IB(text=f"Ertadan ({t + timedelta(1):%d.%m})", callback_data=f"fzs:{(t + timedelta(1)).isoformat()}")]]
    await c.message.edit_text("❄️ Qaysi kundan muzlatiladi? Boshqa sana: <i>20.11</i>", reply_markup=IM(inline_keyboard=kb))


async def _ask_end(msg: Message, state: FSMContext, start: date) -> None:
    await state.update_data(start=start.isoformat())
    await state.set_state(Fz.end)
    me = month_end(start)
    opts = [("Oy oxirigacha", me), ("2 hafta", start + timedelta(days=13)), ("1 oy", start + timedelta(days=30))]
    kb = [[IB(text=f"{lbl} ({d:%d.%m})", callback_data=f"fze:{d.isoformat()}")] for lbl, d in opts]
    await msg.answer("Qaysi kungacha (shu kun ham kiradi)? Boshqa sana: <i>10.12</i>\n"
                     "Muddat: kamida 4 dars, ko'pi bilan 1 oy.", reply_markup=IM(inline_keyboard=kb))


@router.callback_query(Fz.start, F.data.startswith("fzs:"))
async def fz_start_btn(c: CallbackQuery, state: FSMContext) -> None:
    await c.answer()
    await _ask_end(c.message, state, date.fromisoformat(c.data.split(":")[1]))


@router.message(Fz.start)
async def fz_start_text(m: Message, state: FSMContext) -> None:
    d = parse_day(m.text, today())
    if not d or d < today() - timedelta(days=7):
        await m.answer("Sanani kun.oy ko'rinishida yozing (ko'pi bilan 7 kun oldingi): 20.11")
        return
    await _ask_end(m, state, d)


async def _set_end(msg: Message, state: FSMContext, end: date) -> None:
    d = await state.get_data()
    start = date.fromisoformat(d["start"])
    async with Session() as s:
        e = await s.get(Enrollment, d["eid"], options=[selectinload(Enrollment.group)])
        days = [x for x in (start + timedelta(i) for i in range((end - start).days + 1)) if is_lesson_day(x, e.group.days)]
    if end < start or (end - start).days > 31:
        await msg.answer("Muddat 1 oydan oshmasligi kerak. Boshqa sana yozing:")
        return
    if len(days) < 4:
        await msg.answer(f"Bu oraliqda {len(days)} ta dars bor — kamida 4 ta dars bo'lishi kerak. Boshqa sana yozing:")
        return
    await state.update_data(end=end.isoformat(), n=len(days))
    await state.set_state(Fz.reason)
    await msg.answer(f"{start:%d.%m} – {end:%d.%m}: {len(days)} ta dars.\nSababini yozing (masalan: kasal, safarda):")


@router.callback_query(Fz.end, F.data.startswith("fze:"))
async def fz_end_btn(c: CallbackQuery, state: FSMContext) -> None:
    await c.answer()
    await _set_end(c.message, state, date.fromisoformat(c.data.split(":")[1]))


@router.message(Fz.end)
async def fz_end_text(m: Message, state: FSMContext) -> None:
    d = parse_day(m.text, today())
    if not d:
        await m.answer("Sanani kun.oy ko'rinishida yozing: 10.12")
        return
    await _set_end(m, state, d)


@router.message(Fz.reason)
async def fz_save(m: Message, state: FSMContext, bot: Bot) -> None:
    d = await state.get_data()
    reason = (m.text or "").strip()[:200] or "—"
    start, end = date.fromisoformat(d["start"]), date.fromisoformat(d["end"])
    await state.clear()
    # oy oxirigacha bo'lsa — qayta hisob avtomatik; oy ichida qaytsa — moliya tasdiqlaydi
    recalc = "auto" if end == month_end(end) else "kutilmoqda"
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        e = await s.get(Enrollment, d["eid"], options=[selectinload(Enrollment.group), selectinload(Enrollment.student)])
        f = Freeze(enrollment_id=e.id, start=start, end=end, reason=reason, recalc=recalc, by_id=who.staff.id)
        s.add(f)
        await s.flush()
        await _sync_student_status(s, e.student)
        await S.audit(s, who.staff, "muzlatish", student=e.student.full_name, group=e.group.name,
                      date=f"{start:%d.%m}-{end:%d.%m}")
        await s.commit()
        fam = await _family(s, e.student_id)
        teacher = await s.get(Staff, e.group.teacher_id) if e.group.teacher_id else None
        name, gname, fid = e.student.full_name, e.group.name, f.id
    await m.answer(f"❄️ {name} «{gname}» guruhida {start:%d.%m} – {end:%d.%m} muzlatildi ({d['n']} dars). "
                   "Bu davrda eslatma va davomat bo'lmaydi." +
                   ("\nTo'lov avtomatik qayta hisoblandi." if recalc == "auto" else
                    "\nOy ichida qaytgani uchun qayta hisob moliya bo'limiga tasdiqqa yuborildi."))
    for t in fam:
        await send(bot, t, f"❄️ {name} «{gname}» guruhida {start:%d.%m.%Y} – {end:%d.%m.%Y} muzlatildi.")
    if teacher and teacher.tg_id:
        await send(bot, teacher.tg_id, f"❄️ {name} «{gname}» guruhida {start:%d.%m} – {end:%d.%m} muzlatildi.")
    if recalc == "kutilmoqda":
        await _ask_finance(bot, fid)


async def _ask_finance(bot: Bot, fid: int, extra: str = "", to_boss: bool = False) -> None:
    async with Session() as s:
        f = await s.get(Freeze, fid)
        e = await s.get(Enrollment, f.enrollment_id, options=[selectinload(Enrollment.group), selectinload(Enrollment.student)])
        y, mth = f.start.year, f.start.month
        full = await S.month_status(s, e, y, mth)            # hozircha (tasdiqsiz) — to'liq
        info = (e.student.full_name, e.group.name, f.start, f.end, f.reason)
        f.recalc = "tasdiq"
        reduced = await S.month_status(s, e, y, mth)
        await s.rollback()
        fin = [x.tg_id for x in await S.staff_with_role(s, "moliya") if x.tg_id] or \
              [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
        if to_boss:
            fin = list(dict.fromkeys(fin + [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]))
    name, gname, fs, fe, why = info
    text = (extra + "\n\n" if extra else "") + (f"🧾 <b>Qayta hisob</b>\n{name} · {gname}\nMuzlatish: {fs:%d.%m} – {fe:%d.%m} "
            f"({why})\n{mth:02d}-oy to'lovi: {S.fmt_som(full.payable)} → <b>{S.fmt_som(reduced.payable)}</b>\n"
            "Tasdiqlansa — muzlatilgan davr uchun to'lov olinmaydi (summa kamayadi). Rad etilsa — to'liq summa qoladi.\n"
            "Buni faqat moliya va rahbar hal qiladi.")
    kb = IM(inline_keyboard=[[IB(text="✅ Tasdiqlash", callback_data=f"fzok:{fid}"),
                              IB(text="❌ Rad etish", callback_data=f"fzno:{fid}")]])
    for t in fin:
        await send(bot, t, text, reply_markup=kb)


@router.callback_query(F.data.startswith(("fzok:", "fzno:")))
async def fz_decide(c: CallbackQuery) -> None:
    kind, fid = c.data.split(":")
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        if not (who.staff and who.staff.current_role in ("moliya", "rahbar")):
            await c.answer("Ruxsat yo'q.", show_alert=True)
            return
        f = await s.get(Freeze, int(fid))
        if f.recalc != "kutilmoqda":
            await c.answer("Allaqachon hal qilingan.", show_alert=True)
            return
        f.recalc = "tasdiq" if kind == "fzok" else "rad"
        await S.audit(s, who.staff, "qayta_hisob", freeze=f.id, result=f.recalc)
        await s.commit()
    await c.message.edit_text(c.message.html_text + ("\n\n✅ Tasdiqlandi" if kind == "fzok" else "\n\n❌ Rad etildi"))


@router.callback_query(F.data.startswith("fzr:"))
async def fz_return(c: CallbackQuery, bot: Bot) -> None:
    t = today()
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        f = await s.get(Freeze, int(c.data.split(":")[1]))
        if not who.staff or not f or not f.enrollment_id:
            await c.answer("Ruxsat yo'q yoki allaqachon hal qilingan.", show_alert=True)
            return
        e = await s.get(Enrollment, f.enrollment_id, options=[selectinload(Enrollment.group), selectinload(Enrollment.student)])
        if not can_unfreeze(who.staff, e.group):
            await c.answer("Bu guruh o'quvchisini faqat o'z o'qituvchisi, rahbar yoki moliya muzlatishdan ochadi.", show_alert=True)
            return
        info = await return_from_freeze(s, e, t, who.staff, fid=f.id)
        if info is None:
            await c.answer("Allaqachon hal qilingan.", show_alert=True)
            return
        await s.commit()
        by = who.staff.full_name
    await c.message.edit_text(f"▶️ {info['name']} «{info['group']}» guruhiga bugundan qaytdi." +
                              ("\nOy ichida qaytgani uchun to'lov qarori moliya va rahbarga yuborildi." if info["ask"] else ""))
    await notify_return(bot, [info], by)


# ================= 🚪 guruhdan chiqarish =================
# ================= 🔀 boshqa guruhga ko'chirish =================
def _d2s(d: date) -> str:
    return f"{d:%Y%m%d}"


def _s2d(x: str) -> date:
    return date(int(x[:4]), int(x[4:6]), int(x[6:]))


def _next_lessons(g: Group, start: date, n: int = 3) -> list[date]:
    out, y, mth = [], start.year, start.month
    for _ in range(3):
        out += [d for d in lesson_dates(y, mth, g.days) if d >= start]
        if len(out) >= n:
            break
        y, mth = (y + 1, 1) if mth == 12 else (y, mth + 1)
    return out[:n]


def _g_label(g: Group) -> str:
    """Guruh tugmasi: nom · kunlar · soat (bir xil nomli guruhlarni adashtirmaslik uchun)."""
    tm = f" · {g.start_time:%H:%M}" if g.start_time else ""
    return f"{g.name} · {g.days}{tm}"


@router.callback_query(F.data.startswith("mv:"))
async def mv_groups(c: CallbackQuery) -> None:
    eid = int(c.data.split(":")[1])
    async with Session() as s:
        e = await s.get(Enrollment, eid, options=[selectinload(Enrollment.student), selectinload(Enrollment.group)])
        busy = set((await s.execute(select(Enrollment.group_id).where(
            Enrollment.student_id == e.student_id, Enrollment.active))).scalars())
        gs = (await s.execute(select(Group).where(Group.active).order_by(Group.name))).scalars().all()
    gs = [g for g in gs if g.id not in busy]
    if not gs:
        await c.answer("Ko'chirish mumkin bo'lgan boshqa guruh yo'q.", show_alert=True)
        return
    await c.answer()
    kb = [[IB(text=_g_label(g), callback_data=f"mvg:{eid}:{g.id}")] for g in gs]
    kb.append([IB(text="⬅️ Orqaga", callback_data=f"en:{eid}")])
    await c.message.edit_text(f"🔀 <b>{e.student.full_name}</b> «{e.group.name}» guruhidan qaysi guruhga o'tadi?",
                              reply_markup=IM(inline_keyboard=kb))


@router.callback_query(F.data.startswith("mvg:"))
async def mv_pick_group(c: CallbackQuery) -> None:
    """Yangi guruh tanlandi — birinchi dars sanasi o'zi qo'yiladi (eng yaqin dars), darrov tasdiq ekrani."""
    _, eid, gid = c.data.split(":")
    async with Session() as s:
        g = await s.get(Group, int(gid))
    opts = _next_lessons(g, today())
    if not opts:
        await c.answer("Bu guruhda yaqin dars topilmadi.", show_alert=True)
        return
    await _mv_show_confirm(c, int(eid), int(gid), opts[0])


@router.callback_query(F.data.startswith("mvk:"))
async def mv_date(c: CallbackQuery) -> None:
    """«Boshqa kun» — birinchi dars sanasini qo'lda tanlash."""
    _, eid, gid = c.data.split(":")
    async with Session() as s:
        g = await s.get(Group, int(gid))
    t = today()
    opts = _next_lessons(g, t)
    kb = [[IB(text=f"{d:%d.%m} ({'bugun' if d == t else 'dars'})", callback_data=f"mvd:{eid}:{gid}:{_d2s(d)}")] for d in opts]
    kb.append([IB(text="⬅️ Orqaga", callback_data=f"mvg:{eid}:{gid}")])
    await c.answer()
    await c.message.edit_text(f"📅 «{g.name}» guruhida birinchi darsi qaysi kun?\n"
                              "Eski guruhda shu kundan oldingi darslar hisoblanadi.",
                              reply_markup=IM(inline_keyboard=kb))


def _mv_last_day(d: date) -> date:
    """Eski guruhdagi oxirgi hisob kuni: yangi guruh bugun boshlansa — kecha, keyinroq boshlansa — bugun."""
    t = today()
    return d - timedelta(days=1) if d <= t else t


async def _mv_calc(s, e: Enrollment, last: date) -> tuple[int, int, int, list[tuple[str, int]]]:
    """(eski guruh hisobi oxirgi oyda, to'langan, qarz, ko'chiriladigan [(oy, summa)])."""
    mkey = f"{last:%Y-%m}"
    paid = await S.paid_for_month(s, e.id, mkey)
    fl = await S.billing_floor(s) or S.NOSHOW_FROM         # hisob-kitob 1-dekabrdan: oldingi oylar eski guruh qarzi emas
    if last < e.join_date or (last.year, last.month) < fl:
        payable = 0
    else:
        e.left_date = last
        payable = (await S.month_status(s, e, last.year, last.month)).payable
        e.left_date = None
    moves = []
    if paid > payable:
        moves.append((mkey, paid - payable))
    later = (await s.execute(select(Payment.month, Payment.amount).where(
        Payment.enrollment_id == e.id, Payment.status == "tasdiq", Payment.month > mkey))).all()
    agg: dict[str, int] = {}
    for mo, a in later:
        agg[mo] = agg.get(mo, 0) + a
    moves += [(mo, a) for mo, a in sorted(agg.items()) if a > 0]
    return payable, paid, max(0, payable - paid), moves


@router.callback_query(F.data.startswith("mvd:"))
async def mv_confirm(c: CallbackQuery) -> None:
    _, eid, gid, ds = c.data.split(":")
    await _mv_show_confirm(c, int(eid), int(gid), _s2d(ds))


async def _mv_show_confirm(c: CallbackQuery, eid: int, gid: int, d: date) -> None:
    ds = _d2s(d)
    async with Session() as s:
        e = await s.get(Enrollment, eid, options=[selectinload(Enrollment.student), selectinload(Enrollment.group)])
        g = await s.get(Group, gid)
        last = _mv_last_day(d)
        payable, paid, debt, moves = await _mv_calc(s, e, last)
        name, old_name, new_name = e.student.full_name, e.group.name, g.name
        disc = e.discount_kind != "none"
        override = e.price_override
        total_txt = ""
        if (last.year, last.month) == (d.year, d.month):          # o'sha oyning ichida: ikki guruh ulushi va jami
            e.left_date = last
            new = Enrollment(student=e.student, group=g, join_date=d, registered_at=d, tier=await S.transfer_tier(s, e, g.id),
                             discount_kind=e.discount_kind, discount_percent=e.discount_percent,
                             discount_amount=e.discount_amount)
            new_due = (await S.month_status(s, new, d.year, d.month)).payable
            total_txt = (f"\nShu oy: eski guruh {S.fmt_som(payable)} + yangi guruh {S.fmt_som(new_due)} = "
                         f"<b>{S.fmt_som(payable + new_due)}</b> (o'qigan kunlari bo'yicha; oylik narxdan oshmaydi).")
        await s.rollback()
    lines = [f"🔀 <b>{name}</b>", f"«{old_name}» → «{new_name}», {d:%d.%m.%Y} dan",
             f"\nEski guruh: oxirgi hisob kuni {last:%d.%m}; {last:%m}-oy hisobi {S.fmt_som(payable)}, to'langan {S.fmt_som(paid)}."]
    if moves:
        lines.append("Yangi guruhga o'tkaziladigan to'lov: " + ", ".join(f"{mo} — {S.fmt_som(a)}" for mo, a in moves))
    if debt:
        lines.append(f"Eski guruh bo'yicha qarz qoladi: <b>{S.fmt_som(debt)}</b>")
    if total_txt:
        lines.append(total_txt)
    lines.append("Yangi guruhda to'lov birinchi darsidan hisoblanadi.")
    if disc:
        lines.append("Chegirma yangi guruhga ham o'tadi.")
    if override:
        lines.append("⚠️ Eski guruhdagi istisno narx yangi guruhga o'tmaydi — oddiy narx bo'ladi.")
    await c.answer()
    await c.message.edit_text("\n".join(lines), reply_markup=IM(inline_keyboard=[
        [IB(text="✅ Ko'chirish", callback_data=f"mvy:{eid}:{gid}:{ds}")],
        [IB(text="📅 Boshqa kun", callback_data=f"mvk:{eid}:{gid}"), IB(text="⬅️ Boshqa guruh", callback_data=f"mv:{eid}")],
        [IB(text="❌ Bekor", callback_data=f"en:{eid}")]]))


@router.callback_query(F.data.startswith("mvy:"))
async def mv_save(c: CallbackQuery, bot: Bot) -> None:
    import uuid
    _, eid, gid, ds = c.data.split(":")
    d, t = _s2d(ds), today()
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        if not (who.staff and who.staff.current_role in LEAVE_ROLES):
            await c.answer("Ruxsat yo'q.", show_alert=True)
            return
        e = await s.get(Enrollment, int(eid), options=[selectinload(Enrollment.student), selectinload(Enrollment.group)])
        g = await s.get(Group, int(gid))
        dup = (await s.execute(select(Enrollment.id).where(Enrollment.student_id == e.student_id,
                                                           Enrollment.group_id == g.id, Enrollment.active))).first()
        if not e.active or dup:
            await c.answer("Allaqachon ko'chirilgan.", show_alert=True)
            return
        last = _mv_last_day(d)
        _, _, _, moves = await _mv_calc(s, e, last)
        new = (await s.execute(select(Enrollment).where(Enrollment.student_id == e.student_id, Enrollment.group_id == g.id,
                                                        Enrollment.join_date == d))).scalar_one_or_none()
        if new:                        # shu kuni shu guruhdan chiqqan bo'lsa — o'sha yozuv qayta ochiladi
            new.active, new.left_date = True, None
            new.tier, new.discount_kind, new.discount_percent = await S.transfer_tier(s, e, g.id), e.discount_kind, e.discount_percent
            new.discount_amount = e.discount_amount
        else:
            new = Enrollment(student_id=e.student_id, group_id=g.id, join_date=d, registered_at=t, tier=await S.transfer_tier(s, e, g.id),
                             discount_kind=e.discount_kind, discount_percent=e.discount_percent,
                             discount_amount=e.discount_amount)
            s.add(new)
        e.left_date = last
        e.active = False
        await s.flush()
        batch = str(uuid.uuid4())
        for mo, a in moves:
            for enr_id, amt in ((e.id, -a), (new.id, a)):
                s.add(Payment(enrollment_id=enr_id, month=mo, amount=amt, method="kochirish", status="tasdiq",
                              paid_date=t, batch=batch, entered_by=who.staff.id, confirmed_by=who.staff.id))
        await _sync_student_status(s, e.student)
        await S.audit(s, who.staff, "kochirildi", student=e.student.full_name, old=e.group.name, new=g.name,
                      date=f"{d:%Y-%m-%d}", moved=sum(a for _, a in moves))
        await s.commit()
        fam = await _family(s, e.student_id)
        teachers = {x for x in (e.group.teacher_id, g.teacher_id) if x}
        t_ids = [st.tg_id for st in [await s.get(Staff, x) for x in teachers] if st and st.tg_id]
        name, old_name, new_name, sid = e.student.full_name, e.group.name, g.name, e.student_id
        when = f", soat {g.start_time:%H:%M}" if g.start_time else ""
    await c.answer("Ko'chirildi")
    await c.message.edit_text(f"✅ {name} «{old_name}» → «{new_name}» guruhiga ko'chirildi ({d:%d.%m.%Y} dan).",
                              reply_markup=IM(inline_keyboard=[[IB(text="👤 Kartasi", callback_data=f"st:{sid}")]]))
    for x in fam:
        await send(bot, x, f"🔀 {name} {d:%d.%m} dan «{new_name}» guruhida o'qiydi{when}. "
                           "To'langan pul yangi guruh hisobiga o'tkazildi.")
    for x in t_ids:
        await send(bot, x, f"🔀 {name}: «{old_name}» → «{new_name}» ({d:%d.%m} dan).")


@router.callback_query(F.data.startswith("lvq:"))
async def leave_reason(c: CallbackQuery) -> None:
    eid = c.data.split(":")[1]
    kb = [[IB(text=v, callback_data=f"lvr:{eid}:{k}")] for k, v in LEAVE_REASONS.items()]
    await c.message.edit_text("🚪 Nima sababdan ketmoqda?", reply_markup=IM(inline_keyboard=kb))


@router.callback_query(F.data.startswith("lvr:"))
async def leave_confirm(c: CallbackQuery) -> None:
    _, eid, code = c.data.split(":")
    t = today()
    async with Session() as s:
        e = await s.get(Enrollment, int(eid), options=[selectinload(Enrollment.group), selectinload(Enrollment.student)])
        name, gname = e.student.full_name, e.group.name
        e.left_date = t
        st = await S.month_status(s, e, t.year, t.month)
        pre = await S.prepaid_after(s, e.id, f"{t:%Y-%m}")
        await s.rollback()
    diff = st.paid - st.payable
    pre_sum = sum(pre.values())
    pre_txt = (f"\n📆 Oldindan to'langan keyingi oylar: {S.fmt_som(pre_sum)} ("
               + ", ".join(f"{m}: {S.fmt_som(a)}" for m, a in sorted(pre.items())) + ") — to'liq qaytariladi.") if pre_sum else ""
    money = (f"Bu oy: hisob {S.fmt_som(st.payable)} (oxirgi dars {t:%d.%m} gacha), to'langan {S.fmt_som(st.paid)}.{pre_txt}\n"
             + (f"↩️ Qaytariladigan pul: <b>{S.fmt_som(max(0, diff) + pre_sum)}</b> — rahbar tasdig'iga boradi.\n" if (diff > 0 or pre_sum) else "")
             + (f"⚠️ Qarz: <b>{S.fmt_som(-diff)}</b>\n\n<b>Qarzni to'laydimi?</b>" if diff < 0 else ("" if (diff > 0 or pre_sum) else "Hisob teng.")))
    if diff < 0:                               # qarz bor — qanday hal bo'lishini so'raymiz
        kb = [[IB(text="💵 Hozir to'laydi", callback_data=f"lvy:{eid}:{code}:p")],
              [IB(text="📅 Keyinroq to'laydi (qarzdor bo'lib qoladi)", callback_data=f"lvy:{eid}:{code}:l")],
              [IB(text="🤝 Qarz kechiriladi (rahbar qarori)", callback_data=f"lvy:{eid}:{code}:k")],
              [IB(text="❌ Bekor", callback_data=f"en:{eid}")]]
    else:
        kb = [[IB(text="✅ Tasdiqlash", callback_data=f"lvy:{eid}:{code}"), IB(text="❌ Bekor", callback_data=f"en:{eid}")]]
    await c.message.edit_text(f"🚪 <b>{name}</b> «{gname}» guruhidan chiqariladi.\n"
                              f"Sabab: {LEAVE_REASONS[code]}\n{money}", reply_markup=IM(inline_keyboard=kb))


@router.callback_query(F.data.startswith("lvy:"))
async def leave_save(c: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    parts = c.data.split(":")
    eid, code = parts[1], parts[2]
    how = parts[3] if len(parts) > 3 else ""          # p — hozir to'laydi, l — keyin, k — kechiriladi
    t = today()
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        if not (who.staff and who.staff.current_role in LEAVE_ROLES):
            await c.answer("Ruxsat yo'q.", show_alert=True)
            return
        e = await s.get(Enrollment, int(eid), options=[selectinload(Enrollment.group), selectinload(Enrollment.student)])
        if not e.active:
            await c.answer("Allaqachon chiqarilgan.", show_alert=True)
            return
        e.left_date = t
        st = await S.month_status(s, e, t.year, t.month)
        e.active = False
        debt = max(0, st.payable - st.paid)
        boss = who.staff.current_role == "rahbar"
        if debt and how:
            e.leave_debt = debt
            e.leave_debt_status = ("kechirildi" if how == "k" and boss else "kutilmoqda")
        if code in OUTCOME_WAIT:
            e.outcome = "kutilmoqda"
        await _sync_student_status(s, e.student)
        await S.audit(s, who.staff, "ketdi", student=e.student.full_name, group=e.group.name,
                      reason=LEAVE_REASONS[code])
        await s.commit()
        fam = await _family(s, e.student_id)
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
        teacher = await s.get(Staff, e.group.teacher_id) if e.group.teacher_id else None
        pre_sum = sum((await S.prepaid_after(s, e.id, f"{t:%Y-%m}")).values())
        name, gname, refund = e.student.full_name, e.group.name, max(0, st.paid - st.payable) + pre_sum
        sid = e.student_id
        fins = [x.tg_id for x in await S.staff_with_role(s, "moliya") if x.tg_id]
        actor = who.staff.full_name
    debt_txt = {"p": f"\n💵 Qarz {S.fmt_som(debt)} — hozir to'lanadi.",
                "l": f"\n📅 Qarz {S.fmt_som(debt)} — keyinroq to'laydi. «📒 Qarzdorlar» ro'yxatida turadi.",
                "k": (f"\n🤝 Qarz {S.fmt_som(debt)} kechirildi." if boss else
                      f"\n🤝 Qarzni kechirish ({S.fmt_som(debt)}) rahbar tasdig'iga yuborildi; tasdiqlanguncha qarz turadi.")
                }.get(how, "") if debt else ""
    after = ([[IB(text="🎓 Natijani hozir belgilash", callback_data=f"ocs:{eid}")]] if code in OUTCOME_WAIT else [])
    await c.message.edit_text(f"✅ {name} «{gname}» guruhidan chiqarildi ({t:%d.%m.%Y}). Coinlari va tarixi saqlanadi."
                              + debt_txt + ("\n🎓 Natija kutilmoqda ro'yxatiga qo'shildi (/natijalar)." if after else ""),
                              reply_markup=IM(inline_keyboard=after) if after else None)
    for x in fam:
        await send(bot, x, f"{name} «{gname}» guruhidagi o'qishini yakunladi. Biz bilan o'qiganingiz uchun rahmat! "
                           "Har doim qaytishingizni kutamiz."
                   + (f"\n\nHisob-kitob: {S.fmt_som(debt)} to'lov qolgan. Iltimos, imkon qadar tezroq to'lang."
                      if debt and how == "l" else ""))
    if debt and how == "l":
        for f in set(fins) | set(bosses):
            if f != c.from_user.id:
                await send(bot, f, f"📅 {name} «{gname}» guruhidan ketdi, qarzini keyinroq to'laydi: "
                                   f"<b>{S.fmt_som(debt)}</b>. «📒 Qarzdorlar» ro'yxatida turadi.")
    if debt and how == "p":
        if await _can_pay(c.from_user.id):
            from app.bot.payments import _open_student
            await _open_student(c.message, state, sid, edit=False)
        else:
            for f in fins:
                await send(bot, f, f"💵 {name} guruhdan ketdi va qarzini hozir to'laydi: <b>{S.fmt_som(debt)}</b>. "
                                   "«💵 To'lov kiritish» orqali kiriting.")
    if debt and how == "k" and not boss:
        for b in bosses:
            await send(bot, b, f"🤝 <b>Qarzni kechirish so'rovi</b> ({actor})\n{name} · {gname} guruhidan ketdi.\n"
                               f"Qarz: <b>{S.fmt_som(debt)}</b>. Kechirilsinmi?",
                       reply_markup=IM(inline_keyboard=[[IB(text="✅ Kechirilsin", callback_data=f"lvk:{eid}:y"),
                                                         IB(text="❌ Yo'q, to'lasin", callback_data=f"lvk:{eid}:n")]]))
    if teacher and teacher.tg_id:
        await send(bot, teacher.tg_id, f"🚪 {name} «{gname}» guruhidan ketdi. Sabab: {LEAVE_REASONS[code]}.")
    for b in bosses:
        if refund > 0:
            await send(bot, b, f"↩️ <b>Pul qaytarish</b>\n{name} · {gname}\nO'tilmagan darslar uchun: "
                               f"<b>{S.fmt_som(refund)}</b>",
                       reply_markup=IM(inline_keyboard=[[IB(text="✅ Qaytarildi deb belgilash", callback_data=f"rf:{eid}:{refund}"),
                                                         IB(text="❌ Qaytarilmaydi", callback_data="rf:0:0")]]))
        if code in UNHAPPY and teacher:
            await send(bot, b, f"⚠️ {name} «{gname}» guruhidan <b>{LEAVE_REASONS[code].lower()}</b> sababli ketdi.\n"
                               f"O'qituvchi ({teacher.full_name}) ga −5 jarima bali yozilsinmi?",
                       reply_markup=IM(inline_keyboard=[[IB(text="Ha, −5", callback_data=f"lvp:{teacher.id}:{eid}"),
                                                         IB(text="Yo'q", callback_data="lvp:0:0")]]))


async def _can_pay(tg: int) -> bool:
    async with Session() as s:
        who = await S.who_by_tg(s, tg)
    return bool(who.staff and who.staff.current_role in ("moliya", "rahbar"))


@router.callback_query(F.data.startswith("lvk:"))
async def leave_forgive(c: CallbackQuery) -> None:
    """Rahbar: ketgan o'quvchining qarzini kechirish yoki to'latish."""
    _, eid, yes = c.data.split(":")
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        if not (who.staff and who.staff.current_role == "rahbar"):
            await c.answer("Faqat rahbar.", show_alert=True)
            return
        e = await s.get(Enrollment, int(eid))
        if e.leave_debt_status != "kutilmoqda":
            await c.answer("Allaqachon hal qilingan.", show_alert=True)
            return
        if yes == "y":
            e.leave_debt_status = "kechirildi"
        await S.audit(s, who.staff, "qarz_kechirish", enrollment=e.id, amount=e.leave_debt, decision=yes)
        await s.commit()
    await c.answer()
    await c.message.edit_text(c.message.html_text + ("\n\n✅ Kechirildi." if yes == "y" else
                                                     "\n\n❌ Kechirilmadi — qarzdorlar ro'yxatida turadi."))


@router.callback_query(F.data.startswith("rf:"))
async def refund(c: CallbackQuery, state: FSMContext) -> None:
    """Pul qaytarish: qayerdan qaytarilganini so'raydi — hisob to'g'ri kassadan kamaysin."""
    from app.bot.pin import need_pin
    parts = c.data.split(":")
    if parts[1] == "0":
        await c.message.edit_text(c.message.html_text + "\n\n❌ Qaytarilmaydi.")
        return
    eid, amount = int(parts[1]), int(parts[2])
    if len(parts) == 3:
        await c.answer()
        await c.message.edit_reply_markup(reply_markup=IM(inline_keyboard=[
            [IB(text="📥 Moliya qaytardi (o'quvchilar pulidan)", callback_data=f"rf:{eid}:{amount}:m")],
            [IB(text="👤 O'zim qaytardim (naqd)", callback_data=f"rf:{eid}:{amount}:r")],
            [IB(text="🏦 Kartadan o'tkazdim", callback_data=f"rf:{eid}:{amount}:k")],
            [IB(text="❌ Qaytarilmaydi", callback_data="rf:0:0")]]))
        return
    src = parts[3]
    from app.bot.cash import BOSS_REFUND, expected_cash
    from app.bot.vault import boss_can_pay, money_line
    async with Session() as s:
        if src == "m":
            exp = await expected_cash(s)
            why = None if exp is None or amount <= exp else f"Moliyada o'quvchilar puli faqat {S.fmt_som(exp)}."
        else:
            why = await boss_can_pay(s, amount, "naqd" if src == "r" else "karta")
    if why:
        await c.answer(why, show_alert=True)
        return
    if await need_pin(c, state, amount):
        return
    t = today()
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        left = amount                                   # avval oldindan to'langan keyingi oylardan, qolgani joriy oydan
        for m, a in sorted((await S.prepaid_after(s, eid, f"{t:%Y-%m}")).items()):
            if left <= 0:
                break
            part = min(a, left)
            s.add(Payment(enrollment_id=eid, month=m, amount=-part, method="karta" if src == "k" else "naqd",
                          status="tasdiq", paid_date=t, entered_by=who.staff.id, confirmed_by=who.staff.id,
                          void_reason=BOSS_REFUND if src == "r" else "qaytarish"))
            left -= part
        if left > 0:
            s.add(Payment(enrollment_id=eid, month=f"{t:%Y-%m}", amount=-left, method="karta" if src == "k" else "naqd",
                          status="tasdiq", paid_date=t, entered_by=who.staff.id, confirmed_by=who.staff.id,
                          void_reason=BOSS_REFUND if src == "r" else "qaytarish"))
        await S.audit(s, who.staff, "qaytarish", enrollment=eid, amount=amount, source=src)
        await s.commit()
        ml = await money_line(s)
    where = {"m": "moliya o'quvchilar pulidan", "r": "qo'lingizdagi naqddan", "k": "kartadan"}[src]
    await c.message.edit_text(c.message.html_text + f"\n\n✅ Qaytarildi ({where}).\n{ml}")


@router.callback_query(F.data.startswith("lvp:"))
async def leave_penalty(c: CallbackQuery) -> None:
    _, sid, eid = c.data.split(":")
    if sid == "0":
        await c.message.edit_text(c.message.html_text + "\n\nJarimasiz.")
        return
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        e = await s.get(Enrollment, int(eid), options=[selectinload(Enrollment.student), selectinload(Enrollment.group)])
        from app import payroll as _PR
        pr = _PR.penalty_row(int(sid), -5, "oqituvchi", today(),
                             f"O'quvchi norozilik bilan ketdi: {e.student.full_name} ({e.group.name})")
        if pr:
            s.add(pr)
        await S.audit(s, who.staff, "ketish_jarima", student=e.student.full_name)
        await s.commit()
    await c.message.edit_text(c.message.html_text + ("\n\n−5 ball yozildi." if pr else
                              f"\n\n{_PR.PENALTY_FREE_UNTIL:%d.%m} gacha jarima ball hisoblanmaydi — yozilmadi."))


# ================= ⏸ guruhni to'xtatish (yoz, uzrli sabab) — faqat rahbar =================
class Gp(StatesGroup):
    start = State()
    end = State()
    reason = State()


@router.callback_query(F.data.startswith("gpz:"))
async def gp_start(c: CallbackQuery, state: FSMContext) -> None:
    st, role = await _role(c.from_user.id)
    if role != "rahbar":
        await c.answer("Guruhni faqat rahbar to'xtatadi.", show_alert=True)
        return
    await state.clear()
    await state.set_state(Gp.start)
    await state.update_data(gid=int(c.data.split(":")[1]))
    await c.message.answer("⏸ Guruh qaysi kundan to'xtatiladi? (masalan yozgi ta'til: <i>1.07</i>)")


@router.message(Gp.start)
async def gp_s(m: Message, state: FSMContext) -> None:
    d = parse_day(m.text, today())
    if not d:
        await m.answer("Sanani kun.oy ko'rinishida yozing: 1.07")
        return
    await state.update_data(start=d.isoformat())
    await state.set_state(Gp.end)
    await m.answer("Qaysi kungacha (shu kun ham kiradi)? Masalan: <i>31.08</i>")


@router.message(Gp.end)
async def gp_e(m: Message, state: FSMContext) -> None:
    d = parse_day(m.text, today())
    data = await state.get_data()
    if not d or d < date.fromisoformat(data["start"]):
        await m.answer("Tugash sanasi boshlanishidan keyin bo'lsin: 31.08")
        return
    await state.update_data(end=d.isoformat())
    await state.set_state(Gp.reason)
    await m.answer("Sababi (masalan: yozgi ta'til, o'qituvchi kasal):")


@router.message(Gp.reason)
async def gp_save(m: Message, state: FSMContext, bot: Bot) -> None:
    d = await state.get_data()
    await state.clear()
    start, end = date.fromisoformat(d["start"]), date.fromisoformat(d["end"])
    reason = (m.text or "").strip()[:200]
    targets: dict[int, None] = {}
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        g = await s.get(Group, d["gid"])
        s.add(Freeze(group_id=g.id, start=start, end=end, reason=reason, recalc="auto", by_id=who.staff.id))
        await S.audit(s, who.staff, "guruh_toxtadi", group=g.name, date=f"{start:%d.%m}-{end:%d.%m}", reason=reason)
        await s.commit()
        for e in (await s.execute(select(Enrollment).where(Enrollment.group_id == g.id, Enrollment.active))).scalars():
            for t in await _family(s, e.student_id):
                targets[t] = None
        gname = g.name
    await m.answer(f"⏸ «{gname}» {start:%d.%m.%Y} – {end:%d.%m.%Y} to'xtatildi. Bu davr uchun to'lov olinmaydi, "
                   "eslatmalar, davomat va nazoratlar bo'lmaydi.")
    for t in targets:
        await send(bot, t, f"⏸ «{gname}» guruhida darslar {start:%d.%m.%Y} – {end:%d.%m.%Y} bo'lmaydi ({reason}). "
                           "Bu davr uchun to'lov olinmaydi.")


# ================= ketish xavfi (har kuni 20:40) =================
async def risk_job(bot: Bot) -> None:
    t = today()
    alerts = []
    async with Session() as s:
        les = (await s.execute(select(Lesson).where(Lesson.date == t, Lesson.confirmed_at.is_not(None)))).scalars().all()
        for l in les:
            g = await s.get(Group, l.group_id)
            absent = (await s.execute(select(Attendance).where(Attendance.lesson_id == l.id,
                                                               Attendance.mark == "y"))).scalars().all()
            for a in absent:
                marks = (await s.execute(select(Attendance.mark).join(Lesson, Lesson.id == Attendance.lesson_id)
                                         .where(Attendance.enrollment_id == a.enrollment_id, Lesson.date <= t)
                                         .order_by(Lesson.date.desc()).limit(4))).scalars().all()
                streak = 0
                for mk in marks:
                    if mk != "y":
                        break
                    streak += 1
                if streak in (2, 3):
                    e = await s.get(Enrollment, a.enrollment_id, options=[selectinload(Enrollment.student)])
                    alerts.append((e.student.full_name, g.name, streak))
        to = {x.tg_id for r in ("rahbar", "admin") for x in await S.staff_with_role(s, r) if x.tg_id}
    if not alerts:
        return
    lines = [f"• {n} · {g} — {k} dars ketma-ket" + (" (avtomatik muzlatildi)" if k == 3 else "")
             for n, g, k in alerts]
    for x in to:
        await send(bot, x, "⚠️ <b>Ketish xavfi</b>\n" + "\n".join(lines))
