"""Qo'lda coin; dars bekor qilish va qo'shimcha dars; ota-onalar so'rovnomasi; haftalik hisobot; market ombor sanog'i."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.bot.style import xabar
from app.bot.notify import send
from app.config import settings
from app.db.models import (Attendance, CoinTx, Enrollment, ExamResult, Exam, Group, Lesson, Product, Setting, Staff,
                           StockCount, Student, SurveyAnswer)
from app.db.session import Session
from app.logic.calendar import is_lesson_day
from app import services as S
from app import payroll as PR

router = Router()
TZ = ZoneInfo(settings.timezone)
MAKEUP_DAYS = 14
MANUAL_LIMIT = 300            # moliya oyiga shu coingacha o'zi beradi, ortig'i — rahbar tasdig'i


def today() -> date:
    return datetime.now(TZ).date()


def parse_day(text: str, base: date) -> date | None:
    x = re.findall(r"\d+", text or "")
    try:
        d = date(base.year, int(x[1]), int(x[0]))
    except (IndexError, ValueError):
        return None
    return d.replace(year=base.year + 1) if d < base - timedelta(days=60) else d


# ================= 🪙 qo'lda coin =================
class Mc(StatesGroup):
    amount = State()
    reason = State()


@router.callback_query(F.data.startswith("mcn:"))
async def mc_start(c: CallbackQuery, state: FSMContext) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
    if not (who.staff and who.staff.current_role in ("moliya", "rahbar")):
        await c.answer("Ruxsat yo'q.", show_alert=True)
        return
    await state.set_state(Mc.amount)
    await state.update_data(sid=int(c.data.split(":")[1]))
    await c.answer()
    await c.message.answer("🪙 Necha coin? Berish: <code>20</code>, ayirish: <code>-20</code>")


@router.message(Mc.amount)
async def mc_amount(m: Message, state: FSMContext) -> None:
    t = (m.text or "").strip().replace(" ", "")
    if not re.fullmatch(r"[-+]?\d+", t) or int(t) == 0:
        await m.answer("Raqam yozing: 20 yoki -20")
        return
    await state.update_data(amount=int(t))
    await state.set_state(Mc.reason)
    await m.answer("Sababi (majburiy): masalan, tug'ilgan kun, tadbirda faol qatnashdi")


@router.message(Mc.reason)
async def mc_save(m: Message, state: FSMContext, bot: Bot) -> None:
    reason = (m.text or "").strip()[:150]
    if len(reason) < 3:
        await m.answer("Sababni yozing.")
        return
    d = await state.get_data()
    await state.clear()
    month_start = today().replace(day=1)
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        stu = await s.get(Student, d["sid"])
        given = int((await s.execute(select(func.coalesce(func.sum(func.abs(CoinTx.amount)), 0)).where(
            CoinTx.kind == "qolda", CoinTx.by_staff_id == who.staff.id,
            CoinTx.created_at >= datetime.combine(month_start, datetime.min.time())))).scalar())
        boss = who.staff.current_role == "rahbar"
        if boss or given + abs(d["amount"]) <= MANUAL_LIMIT:
            await S.add_coins(s, stu, d["amount"], "qolda", reason, who.staff)
            await S.audit(s, who.staff, "qolda_coin", student=stu.full_name, amount=d["amount"], reason=reason)
            await s.commit()
            fam = await S.parent_tg_ids(s, stu.id)
            await m.answer(f"✅ {stu.full_name}: {d['amount']:+d} coin ({reason}).")
            for t in fam:
                await send(bot, t, xabar("🪙", "Coin", stu.full_name, f"{d['amount']:+d} coin", [f"Sabab: {reason}"]))
            return
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
        name = who.staff.full_name
        key = f"mc_{int(datetime.now().timestamp())}_{stu.id}"
        s.add(Setting(key=key, value={"sid": stu.id, "amount": d["amount"], "reason": reason, "by": who.staff.id}))
        await s.commit()
    await m.answer(f"Oylik chegara ({MANUAL_LIMIT} coin) dan oshdi — rahbar tasdig'iga yuborildi.")
    for b in bosses:
        await send(bot, b, f"🪙 <b>Qo'lda coin (chegaradan ortiq)</b>\n{name} → {stu.full_name}: {d['amount']:+d}\nSabab: {reason}",
                   reply_markup=IM(inline_keyboard=[[IB(text="✅ Tasdiqlash", callback_data=f"mcy:{key}"),
                                                     IB(text="❌ Rad", callback_data=f"mcx:{key}")]]))


@router.callback_query(F.data.startswith(("mcy:", "mcx:")))
async def mc_decide(c: CallbackQuery, bot: Bot) -> None:
    kind, key = c.data.split(":", 1)
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        row = await s.get(Setting, key)
        if not (who.staff and who.staff.current_role == "rahbar") or not row:
            await c.answer("Hal qilingan yoki ruxsat yo'q.", show_alert=True)
            return
        v = row.value
        await s.delete(row)
        fam = []
        if kind == "mcy":
            stu = await s.get(Student, v["sid"])
            giver = await s.get(Staff, v["by"])
            await S.add_coins(s, stu, v["amount"], "qolda", v["reason"], giver)
            await S.audit(s, who.staff, "qolda_coin", student=stu.full_name, amount=v["amount"], approved=True)
            fam = await S.parent_tg_ids(s, stu.id)
            txt = xabar("🪙", "Coin", stu.full_name, f"{v['amount']:+d} coin", [f"Sabab: {v['reason']}"])
        await s.commit()
    await c.message.edit_text(c.message.html_text + ("\n\n✅ Tasdiqlandi" if kind == "mcy" else "\n\n❌ Rad etildi"))
    for t in fam:
        await send(bot, t, txt)


# ================= ❌ dars bekor qilish va 📅 qo'shimcha dars =================
class Lc(StatesGroup):
    day = State()
    reason = State()
    mk_day = State()


async def _my_groups(s, st: Staff) -> list[Group]:
    if st.current_role == "rahbar":
        return list((await s.execute(select(Group).where(Group.active).order_by(Group.name))).scalars())
    return list((await s.execute(select(Group).where(Group.active, Group.teacher_id == st.id))).scalars())


@router.callback_query(F.data == "lc:menu")
async def lc_menu(c: CallbackQuery) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        gs = await _my_groups(s, who.staff)
        need = (await s.execute(select(Lesson, Group.name).join(Group, Group.id == Lesson.group_id).where(
            Lesson.group_id.in_([g.id for g in gs] or [0]), Lesson.cancelled, Lesson.cancel_status == "tasdiq",
            Lesson.makeup_date.is_(None)))).all()
    rows = [[IB(text=f"❌ Bekor qilish: {g.name}", callback_data=f"lcg:{g.id}")] for g in gs]
    rows += [[IB(text=f"📅 O'rniga dars: {n} ({l.date:%d.%m})", callback_data=f"lmk:{l.id}")] for l, n in need]
    await c.answer()
    await c.message.answer("Tanlang. Bekor qilingan dars o'rniga 14 kun ichida qo'shimcha dars o'tilishi shart.",
                           reply_markup=IM(inline_keyboard=rows))


@router.callback_query(F.data.startswith("lcg:"))
async def lc_group(c: CallbackQuery, state: FSMContext) -> None:
    gid = int(c.data.split(":")[1])
    t = today()
    async with Session() as s:
        g = await s.get(Group, gid)
    days = [t + timedelta(i) for i in range(0, 15) if is_lesson_day(t + timedelta(i), g.days)][:5]
    await state.set_state(Lc.day)
    await state.update_data(gid=gid)
    await c.message.edit_text(f"«{g.name}»: qaysi dars bekor qilinadi?", reply_markup=IM(inline_keyboard=[
        [IB(text=f"{d:%d.%m}", callback_data=f"lcd:{d.isoformat()}")] for d in days]))


@router.callback_query(Lc.day, F.data.startswith("lcd:"))
async def lc_day(c: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(day=c.data.split(":")[1])
    await state.set_state(Lc.reason)
    await c.message.edit_text("Sababi (kasallik, oilaviy holat va h.k.):")


async def _own_group(s, who, gid: int):
    """Guruh shu xodimniki (yoki rahbar) bo'lsagina qaytaradi."""
    g = await s.get(Group, gid)
    st = who.staff if who else None
    if not g or not st or not g.active:
        return None
    if st.current_role == "rahbar" or st.id in (g.teacher_id, g.assistant_id):
        return g
    return None


async def request_cancel(bot: Bot, tg: int, gid: int, day: date, reason: str) -> dict:
    """Dars bekor qilish so'rovi (bot va Mini App uchun umumiy). Qaytadi: {"err"} yoki {"ok","boss","group"}."""
    reason = (reason or "").strip()[:200]
    if len(reason) < 3:
        return {"err": "Sababini yozing."}
    if day < today() or day > today() + timedelta(days=14):
        return {"err": "Sana bugundan 14 kun ichida bo'lsin."}
    async with Session() as s:
        who = await S.who_by_tg(s, tg)
        g = await _own_group(s, who, gid)
        if not g:
            return {"err": "Bu guruh sizniki emas."}
        if not is_lesson_day(day, g.days):
            return {"err": "Bu kunda dars yo'q."}
        les = await S.get_or_create_lesson(s, gid, day)
        if les.cancelled or les.cancel_status == "sorov":
            return {"err": "Bu dars uchun so'rov allaqachon bor."}
        if les.confirmed_at:
            return {"err": "Dars o'tib bo'lgan."}
        les.cancel_reason, les.cancel_status = reason, "sorov"
        boss = who.staff.current_role == "rahbar"
        await s.commit()
        lid = les.id
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
        gname, tname = g.name, who.staff.full_name
        by = who.staff.id
    if boss:
        await _approve(bot, lid, by)
        return {"ok": True, "boss": True, "group": gname, "lid": lid}
    for b in bosses:
        await send(bot, b, f"❌ <b>Dars bekor qilish so'rovi</b>\n{tname} · {gname} · {day:%d.%m}\nSabab: {reason}",
                   reply_markup=IM(inline_keyboard=[[IB(text="✅ Tasdiqlash", callback_data=f"lcy:{lid}"),
                                                     IB(text="❌ Rad", callback_data=f"lcn:{lid}")]]))
    return {"ok": True, "boss": False, "group": gname, "lid": lid}


@router.message(Lc.reason)
async def lc_reason(m: Message, state: FSMContext, bot: Bot) -> None:
    d = await state.get_data()
    await state.clear()
    day = date.fromisoformat(d["day"])
    r = await request_cancel(bot, m.from_user.id, d["gid"], day, m.text or "")
    if r.get("err"):
        await m.answer(r["err"])
    elif r["boss"]:
        await m.answer(f"✅ «{r['group']}» {day:%d.%m} darsi bekor qilindi. O'rniga 14 kun ichida qo'shimcha dars belgilang.")
    else:
        await m.answer("✅ So'rov rahbarga yuborildi.")


async def _approve(bot: Bot, lid: int, by: int) -> None:
    async with Session() as s:
        les = await s.get(Lesson, lid)
        g = await s.get(Group, les.group_id)
        les.cancelled, les.cancel_status = True, "tasdiq"
        # oyiga 1 tadan ortiq bekor — har biri uchun −2
        first = les.date.replace(day=1)
        n = (await s.execute(select(func.count(Lesson.id)).join(Group, Group.id == Lesson.group_id).where(
            Group.teacher_id == g.teacher_id, Lesson.cancel_status == "tasdiq", Lesson.date >= first))).scalar()
        if n > 1 and g.teacher_id:
            pr = PR.penalty_row(g.teacher_id, -2, "oqituvchi", today(),
                                f"Oyiga 1 dan ortiq dars bekor qilindi: {g.name} {les.date:%d.%m}")
            if pr:
                s.add(pr)
        await S.audit(s, await s.get(Staff, by), "dars_bekor", group=g.name, date=les.date.isoformat())
        await s.commit()
        fam = set()
        for e in await S.group_roster(s, g.id, les.date):
            fam.update(await S.parent_tg_ids(s, e.student_id))
        t = await s.get(Staff, g.teacher_id) if g.teacher_id else None
        info = (g.name, les.date, les.cancel_reason, t.tg_id if t else None, n)
    gname, d, why, ttg, n = info
    for x in fam:
        await send(bot, x, xabar("📅", "Dars bo'lmaydi", gname, f"{d:%d.%m}", [f"Sabab: {why}"], "O'rniga qo'shimcha dars kuni alohida xabar qilinadi."))
    if ttg:
        await send(bot, ttg, f"✅ «{gname}» {d:%d.%m} darsi bekor qilindi. 14 kun ichida o'rniga dars belgilang: "
                             "📋 Bugungi darslar → «📅 qo'shimcha dars»." + ("\n⚠️ Bu oy 1 tadan ortiq bekor — −2 ball." if n > 1 else ""))


async def decide_cancel(bot: Bot, tg: int, lid: int, ok: bool) -> dict:
    """Rahbar bekor qilish so'rovini hal qiladi (bot va Mini App uchun umumiy)."""
    async with Session() as s:
        who = await S.who_by_tg(s, tg)
        if not (who and who.staff and who.staff.current_role == "rahbar"):
            return {"err": "Faqat rahbar."}
        les = await s.get(Lesson, lid)
        if not les or les.cancel_status != "sorov":
            return {"err": "Hal qilingan."}
        g = await s.get(Group, les.group_id)
        t = await s.get(Staff, g.teacher_id) if g.teacher_id else None
        if not ok:
            les.cancel_status = "rad"
            await S.audit(s, who.staff, "dars_bekor_rad", group=g.name, date=les.date.isoformat())
            await s.commit()
        gname, d = g.name, les.date
        by = who.staff.id
        ttg = t.tg_id if t else None
    if ok:
        await _approve(bot, lid, by)
    elif ttg:
        await send(bot, ttg, f"❌ «{gname}» {d:%d.%m} darsini bekor qilish rad etildi — dars o'tiladi.")
    return {"ok": True, "approved": ok}


@router.callback_query(F.data.startswith(("lcy:", "lcn:")))
async def lc_decide(c: CallbackQuery, bot: Bot) -> None:
    kind, lid = c.data.split(":")
    r = await decide_cancel(bot, c.from_user.id, int(lid), kind == "lcy")
    if r.get("err"):
        await c.answer(r["err"], show_alert=True)
        return
    await c.message.edit_text(c.message.html_text + ("\n\n✅ Tasdiqlandi" if kind == "lcy" else "\n\n❌ Rad etildi"))


@router.callback_query(F.data.startswith("lmk:"))
async def mk_start(c: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(Lc.mk_day)
    await state.update_data(lid=int(c.data.split(":")[1]))
    await c.answer()
    await c.message.answer("📅 Qo'shimcha dars sanasi va vaqti: <i>14.11 15:00</i>")


async def set_makeup(bot: Bot, tg: int, lid: int, day: date, tm: str | None) -> dict:
    """Bekor qilingan dars o'rniga qo'shimcha dars (bot va Mini App uchun umumiy)."""
    async with Session() as s:
        who = await S.who_by_tg(s, tg)
        les = await s.get(Lesson, lid)
        g = await _own_group(s, who, les.group_id) if les else None
        if not g:
            return {"err": "Bu guruh sizniki emas."}
        if not les.cancelled or les.cancel_status != "tasdiq":
            return {"err": "Dars bekor qilinmagan."}
        last = les.date + timedelta(days=MAKEUP_DAYS)
        if day < today() or day > last:
            return {"err": f"Sana bugundan {last:%d.%m} gacha bo'lsin."}
        ex = await S.get_or_create_lesson(s, g.id, day)
        ex.extra, les.makeup_date = True, day
        await S.audit(s, who.staff, "qoshimcha_dars", group=g.name, date=day.isoformat())
        await s.commit()
        fam = set()
        for e in await S.group_roster(s, g.id, day):
            fam.update(await S.parent_tg_ids(s, e.student_id))
        gname, old = g.name, les.date
    when = f" soat {tm}" if tm else ""
    for x in fam:
        await send(bot, x, xabar("📅", "Qo'shimcha dars", gname, f"{day:%d.%m}{when}", note=f"{old:%d.%m} kungi dars o'rniga."))
    return {"ok": True, "group": gname, "old": old, "when": when}


@router.message(Lc.mk_day)
async def mk_save(m: Message, state: FSMContext, bot: Bot) -> None:
    d = await state.get_data()
    day = parse_day(m.text, today())
    tmm = re.search(r"(\d{1,2})[:.](\d{2})\s*$", m.text or "")
    tm = f"{tmm.group(1)}:{tmm.group(2)}" if tmm else None
    if not day:
        await m.answer("Sanani yozing. Masalan: 14.11 15:00")
        return
    r = await set_makeup(bot, m.from_user.id, d["lid"], day, tm)
    if r.get("err"):
        await m.answer(r["err"] + " Masalan: 14.11 15:00")
        return
    await state.clear()
    await m.answer(f"✅ «{r['group']}»: {r['old']:%d.%m} darsi o'rniga {day:%d.%m}{r['when']} qo'shimcha dars.")


async def makeup_job(bot: Bot) -> None:
    """Har kuni 21:10 — 14 kunda o'rniga dars o'tilmagan bo'lsa o'qituvchiga −3."""
    t = today()
    msgs = []
    async with Session() as s:
        rows = (await s.execute(select(Lesson).where(Lesson.cancel_status == "tasdiq", Lesson.makeup_penalized.is_(False),
                                                     Lesson.date <= t - timedelta(days=MAKEUP_DAYS)))).scalars().all()
        for l in rows:
            done = False
            if l.makeup_date:
                ex = (await s.execute(select(Lesson).where(Lesson.group_id == l.group_id, Lesson.date == l.makeup_date))).scalar_one_or_none()
                done = bool(ex and ex.confirmed_at)
            if done:
                l.makeup_penalized = True
                continue
            g = await s.get(Group, l.group_id)
            l.makeup_penalized = True
            if g.teacher_id:
                pr = PR.penalty_row(g.teacher_id, -3, "oqituvchi", t,
                                    f"Bekor dars o'rniga qo'shimcha dars o'tilmadi: {g.name} {l.date:%d.%m}")
                if pr:
                    s.add(pr)
                tch = await s.get(Staff, g.teacher_id)
                if tch.tg_id and pr:
                    msgs.append((tch.tg_id, f"⚠️ «{g.name}» {l.date:%d.%m} darsi o'rniga 14 kunda dars o'tilmadi: −3 ball."))
        await s.commit()
    for x, text in msgs:
        await send(bot, x, text)


# ================= ⭐ ota-onalar so'rovnomasi (har oy 20-sana) =================
SURVEY_KEY = "survey_on"


async def survey_enabled(s) -> bool:
    row = await s.get(Setting, SURVEY_KEY)
    return bool((row.value or {}).get("on", True)) if row else True


async def survey_job(bot: Bot) -> None:
    month = f"{today():%Y-%m}"
    jobs = []
    async with Session() as s:
        if not await survey_enabled(s):          # rahbar so'rovnomani o'chirgan
            return
        enrs = (await s.execute(select(Enrollment).where(Enrollment.active).options(
            selectinload(Enrollment.group), selectinload(Enrollment.student)))).scalars().all()
        for e in enrs:
            if e.student.status != "faol" or (today() - e.join_date).days < 14:
                continue
            done = (await s.execute(select(SurveyAnswer.id).where(SurveyAnswer.month == month,
                                                                  SurveyAnswer.student_id == e.student_id,
                                                                  SurveyAnswer.group_id == e.group_id))).first()
            if done:
                continue
            from app.db.models import Parent, StudentParent
            pids = (await s.execute(select(Parent.tg_id).join(StudentParent, StudentParent.parent_id == Parent.id).where(
                StudentParent.student_id == e.student_id, Parent.tg_id.is_not(None)))).scalars().all()
            for p in pids[:1]:
                jobs.append((p, e.student.full_name, e.group.name, e.student_id, e.group_id))
    for tg, name, gname, sid, gid in jobs:
        kb = IM(inline_keyboard=[[IB(text=str(n), callback_data=f"sv1:{sid}:{gid}:{n}") for n in range(1, 6)],
                                 [IB(text=str(n), callback_data=f"sv1:{sid}:{gid}:{n}") for n in range(6, 11)]])
        await send(bot, tg, f"⭐ <b>Qisqa so'rovnoma</b>\n{name} · «{gname}»\nUstozning ishidan qanchalik mamnunsiz? "
                            "(1 — umuman emas, 10 — juda mamnun). Javobingiz ustozga ism-familiyasiz ko'rsatiladi.",
                   reply_markup=kb)


class Sv(StatesGroup):
    comment = State()


@router.callback_query(F.data.startswith("sv1:"))
async def survey_answer(c: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    _, sid, gid, n = c.data.split(":")
    month = f"{today():%Y-%m}"
    async with Session() as s:
        g = await s.get(Group, int(gid))
        row = (await s.execute(select(SurveyAnswer).where(SurveyAnswer.month == month, SurveyAnswer.student_id == int(sid),
                                                          SurveyAnswer.group_id == int(gid)))).scalar_one_or_none()
        if not row:
            row = SurveyAnswer(month=month, student_id=int(sid), group_id=int(gid), teacher_id=g.teacher_id, score=int(n))
            s.add(row)
        row.score = int(n)
        await s.commit()
        rid = row.id
    await c.message.edit_text(f"Rahmat! Bahoyingiz: {n}/10.")
    if int(n) <= 6:
        await state.set_state(Sv.comment)
        await state.update_data(rid=rid)
        await c.message.answer("Nima yaxshilanishi kerak? Qisqa yozing (rahbarga boradi):")


@router.message(Sv.comment)
async def survey_comment(m: Message, state: FSMContext, bot: Bot) -> None:
    d = await state.get_data()
    await state.clear()
    async with Session() as s:
        row = await s.get(SurveyAnswer, d["rid"])
        row.comment = (m.text or "").strip()[:1000]
        g = await s.get(Group, row.group_id)
        stu = await s.get(Student, row.student_id)
        await s.commit()
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
    await m.answer("Rahmat, fikringiz rahbarga yetkazildi.")
    kb = IM(inline_keyboard=[[IB(text="✉️ Ota-onaga javob yozish", callback_data=f"svr:{row.id}")]])
    for b in bosses:
        await send(bot, b, f"⭐ <b>Past baho ({row.score}/10)</b> · {g.name}\n{stu.full_name} ota-onasi: «{row.comment}»",
                   reply_markup=kb)


# ---------- so'rovnoma bo'yicha yozishma: rahbar ⇄ ota-ona (bot orqali, telefon raqamsiz) ----------
class SvR(StatesGroup):
    boss = State()
    parent = State()


async def _survey_parents(s, student_id: int) -> list[int]:
    from app.db.models import Parent, StudentParent
    return list(dict.fromkeys((await s.execute(select(Parent.tg_id).join(
        StudentParent, StudentParent.parent_id == Parent.id).where(
        StudentParent.student_id == student_id, Parent.tg_id.is_not(None)))).scalars()))


@router.callback_query(F.data.startswith("svr:"))
async def survey_reply_start(c: CallbackQuery, state: FSMContext) -> None:
    rid = int(c.data.split(":")[1])
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        row = await s.get(SurveyAnswer, rid)
        stu = await s.get(Student, row.student_id) if row else None
    if not (who.staff and who.staff.current_role == "rahbar"):
        await c.answer("Faqat rahbar.", show_alert=True)
        return
    if not row:
        await c.answer("Topilmadi.", show_alert=True)
        return
    await state.set_state(SvR.boss)
    await state.update_data(rid=rid)
    await c.answer()
    await c.message.answer(f"✉️ {stu.full_name} ota-onasiga javobingizni yozing (bot orqali boradi, sizning raqamingiz "
                           "ko'rinmaydi). Bekor qilish: /start")


@router.message(SvR.boss)
async def survey_reply_send(m: Message, state: FSMContext, bot: Bot) -> None:
    text = (m.text or "").strip()[:2000]
    if len(text) < 2:
        await m.answer("Javob matnini yozing.")
        return
    d = await state.get_data()
    await state.clear()
    async with Session() as s:
        row = await s.get(SurveyAnswer, d["rid"])
        g = await s.get(Group, row.group_id)
        stu = await s.get(Student, row.student_id)
        targets = await _survey_parents(s, row.student_id)
        who = await S.who_by_tg(s, m.from_user.id)
        await S.audit(s, who.staff, "sorovnoma_javob", student=stu.full_name, group=g.name, text=text[:300])
        await s.commit()
    kb = IM(inline_keyboard=[[IB(text="✍️ Rahbarga javob yozish", callback_data=f"svp:{row.id}")]])
    sent = 0
    for t in targets:
        sent += bool(await send(bot, t, f"📩 <b>Markaz rahbaridan javob</b>\n{stu.full_name} · «{g.name}» bo'yicha "
                                        f"fikringizga:\n\n{text}", reply_markup=kb))
    await m.answer(f"✅ Javob yuborildi ({sent} ta ota-onaga)." if sent else
                   "⚠️ Ota-ona botga ulanmagan yoki botni bloklagan — javob bormadi. Telefon orqali bog'laning.")


@router.callback_query(F.data.startswith("svp:"))
async def survey_parent_start(c: CallbackQuery, state: FSMContext) -> None:
    rid = int(c.data.split(":")[1])
    async with Session() as s:
        row = await s.get(SurveyAnswer, rid)
        ok = bool(row and c.from_user.id in await _survey_parents(s, row.student_id))
    if not ok:
        await c.answer("Topilmadi.", show_alert=True)
        return
    await state.set_state(SvR.parent)
    await state.update_data(rid=rid)
    await c.answer()
    await c.message.answer("Javobingizni yozing — rahbarga boradi:")


@router.message(SvR.parent)
async def survey_parent_send(m: Message, state: FSMContext, bot: Bot) -> None:
    text = (m.text or "").strip()[:2000]
    if len(text) < 2:
        await m.answer("Javob matnini yozing.")
        return
    d = await state.get_data()
    await state.clear()
    async with Session() as s:
        row = await s.get(SurveyAnswer, d["rid"])
        if not row or m.from_user.id not in await _survey_parents(s, row.student_id):
            return
        g = await s.get(Group, row.group_id)
        stu = await s.get(Student, row.student_id)
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
    await m.answer("Rahmat, javobingiz rahbarga yetkazildi.")
    kb = IM(inline_keyboard=[[IB(text="✉️ Ota-onaga javob yozish", callback_data=f"svr:{row.id}")]])
    for b in bosses:
        await send(bot, b, f"💬 <b>Ota-ona javobi</b> · {g.name}\n{stu.full_name} ota-onasi: «{text}»", reply_markup=kb)


async def survey_avg(s, teacher_id: int, month: str) -> tuple[float | None, int]:
    r = (await s.execute(select(func.avg(SurveyAnswer.score), func.count(SurveyAnswer.id)).where(
        SurveyAnswer.teacher_id == teacher_id, SurveyAnswer.month == month))).one()
    return (float(r[0]) if r[0] is not None else None), int(r[1])


# ================= 📬 haftalik hisobot (shanba 18:00) =================
async def weekly_report(bot: Bot) -> None:
    t = today()
    mon = t - timedelta(days=t.weekday())
    jobs = []
    async with Session() as s:
        studs = (await s.execute(select(Student).where(Student.status == "faol"))).scalars().all()
        for stu in studs:
            fam = await S.parent_tg_ids(s, stu.id)
            if not fam:
                continue
            rows = (await s.execute(select(Attendance, Lesson, Group.name).join(Lesson, Lesson.id == Attendance.lesson_id)
                                    .join(Enrollment, Enrollment.id == Attendance.enrollment_id)
                                    .join(Group, Group.id == Lesson.group_id)
                                    .where(Enrollment.student_id == stu.id, Lesson.date >= mon, Lesson.date <= t))).all()
            if not rows:
                continue
            came = sum(1 for a, _, _ in rows if a.mark in ("k", "l"))
            late = sum(1 for a, _, _ in rows if a.mark == "l")
            hw = [a.homework for a, _, _ in rows if a.homework]
            grades = [S.GRADE_NAMES.get(a.grade, a.grade) for a, _, _ in rows if a.grade]
            coins = int((await s.execute(select(func.coalesce(func.sum(CoinTx.amount), 0)).where(
                CoinTx.student_id == stu.id, CoinTx.created_at >= datetime.combine(mon, datetime.min.time())))).scalar())
            exams = (await s.execute(select(ExamResult.percent, Exam.date).join(Exam, Exam.id == ExamResult.exam_id)
                                     .join(Enrollment, Enrollment.id == ExamResult.enrollment_id)
                                     .where(Enrollment.student_id == stu.id, Exam.date >= mon,
                                            ExamResult.percent.is_not(None)))).all()
            debt = (await S.student_debt(s, stu.id, t.year, t.month)).debt
            lines = [f"📬 <b>Haftalik hisobot · {stu.full_name}</b> ({mon:%d.%m}–{t:%d.%m})",
                     f"Darslar: {came}/{len(rows)} keldi" + (f", {late} marta kechikdi" if late else ""),
                     f"Uy vazifasi: {sum(1 for x in hw if x == 'done')}/{len(hw)} bajarildi" if hw else "Uy vazifasi: tekshirilmagan"]
            if grades:
                lines.append("Baholar: " + ", ".join(grades))
            if exams:
                lines.append("Nazorat: " + ", ".join(f"{p:.0f}% ({d:%d.%m})" for p, d in exams))
            lines.append(f"Coin: {coins:+d} (jami {stu.coins})")
            if debt and t.day > 5:
                lines.append(f"To'lov: {S.fmt_som(debt)} qarz")
            for x in fam:
                jobs.append((x, "\n".join(lines)))
    for x, text in jobs:
        await send(bot, x, text)


# ================= 📦 market ombor sanog'i (oyning oxirgi kuni) =================
class Sc(StatesGroup):
    count = State()


async def stock_reminder(bot: Bot) -> None:
    t = today()
    if (t + timedelta(days=1)).month == t.month:
        return
    async with Session() as s:
        has = (await s.execute(select(Product.id).where(Product.active))).first()
        to = [x.tg_id for x in await S.staff_with_role(s, "moliya") if x.tg_id]
    if has:
        for x in to:
            await send(bot, x, "📦 Oy oxiri: market omborini sanang.",
                       reply_markup=IM(inline_keyboard=[[IB(text="📦 Sanoqni boshlash", callback_data="stk")]]))


@router.callback_query(F.data == "stk")
async def stock_start(c: CallbackQuery, state: FSMContext) -> None:
    async with Session() as s:
        prods = (await s.execute(select(Product).where(Product.active).order_by(Product.name))).scalars().all()
    if not prods:
        await c.answer("Sovg'alar yo'q.", show_alert=True)
        return
    await state.set_state(Sc.count)
    await state.update_data(ids=[p.id for p in prods], i=0, res={})
    await c.answer()
    await c.message.answer(f"📦 Har bir sovg'adan nechta borligini yozing.\n1/{len(prods)}. <b>{prods[0].name}</b>:")


@router.message(Sc.count)
async def stock_count(m: Message, state: FSMContext, bot: Bot) -> None:
    if not (m.text or "").strip().isdigit():
        await m.answer("Sonini yozing: 12")
        return
    d = await state.get_data()
    res = d["res"]
    res[str(d["ids"][d["i"]])] = int(m.text)
    i = d["i"] + 1
    async with Session() as s:
        if i < len(d["ids"]):
            p = await s.get(Product, d["ids"][i])
            await state.update_data(res=res, i=i)
            await m.answer(f"{i + 1}/{len(d['ids'])}. <b>{p.name}</b>:")
            return
        who = await S.who_by_tg(s, m.from_user.id)
        diffs = []
        for pid, cnt in res.items():
            p = await s.get(Product, int(pid))
            s.add(StockCount(product_id=p.id, expected=p.stock, counted=cnt, by_id=who.staff.id))
            if cnt != p.stock:
                diffs.append(f"• {p.name}: bazada {p.stock}, sanaldi {cnt} ({cnt - p.stock:+d})")
            p.stock = cnt
        await S.audit(s, who.staff, "ombor_sanoq", diffs=len(diffs))
        await s.commit()
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
    await state.clear()
    await m.answer("✅ Sanoq saqlandi." + (" Farqlar rahbarga yuborildi." if diffs else " Hammasi mos."))
    if diffs:
        for b in bosses:
            await send(bot, b, "📦 <b>Ombor sanog'ida farq</b>\n" + "\n".join(diffs))
