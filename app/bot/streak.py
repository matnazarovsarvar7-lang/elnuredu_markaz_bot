"""Ketma-ket kelmaslik nazorati.
• 2 dars ketma-ket kelmadi → moliya va rahbarga ogohlantirish.
• 3 dars ketma-ket kelmadi → o'sha kundan o'quvchi-guruh avtomatik MUZLATILADI (davomat va eslatmalar to'xtaydi),
  to'lov hisobiga ta'siri esa «kutilmoqda» — rahbar/moliya «qayta hisob bo'ladimi?» ni hal qiladi (status.fz_decide).
Har bir bosqich bir marta (Setting kaliti bilan) ishlaydi; davomat tuzatilsa va ketma-ketlik buzilsa — hech narsa qilinmaydi."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.bot.style import xabar
from app import services as S
from app.bot.notify import send
from app.config import settings
from app.db.models import Attendance, Enrollment, Freeze, Lesson, Setting, Staff, Student
from app.db.session import Session

TZ = ZoneInfo(settings.timezone)
FREEZE_DAYS = 30            # taxminiy muddat; rahbar «Muzlatishdan qaytdi» bilan istalgan payt qisqartiradi


def today() -> date:
    return datetime.now(TZ).date()


async def absence_streak(s, eid: int, upto: date | None = None) -> list[Lesson]:
    """Oxirgi ketma-ket «kelmadi» darslar (yangidan eskiga). Belgilanmagan dars yoki bekor dars ketma-ketlikni uzmaydi/qo'shmaydi."""
    upto = upto or today()
    enr = await s.get(Enrollment, eid)
    rows = (await s.execute(select(Lesson, Attendance.mark).join(Attendance, (Attendance.lesson_id == Lesson.id)
                                                                 & (Attendance.enrollment_id == eid), isouter=True)
                            .where(Lesson.group_id == enr.group_id, Lesson.date <= upto, Lesson.date >= enr.join_date,
                                   Lesson.cancelled.is_(False), Lesson.confirmed_at.is_not(None)).order_by(Lesson.date.desc()).limit(8))).all()
    out = []
    for les, mark in rows:
        if mark != "y":
            break
        out.append(les)
    return out


async def _flag(s, key: str) -> bool:
    """True — yangi (oldin ishlamagan); belgilab qo'yadi."""
    if await s.get(Setting, key):
        return False
    s.add(Setting(key=key, value={"at": datetime.now(TZ).strftime("%Y-%m-%d %H:%M")}))
    return True


async def check(bot: Bot, enrollment_ids: list[int]) -> None:
    for eid in dict.fromkeys(enrollment_ids):
        try:
            await _check_one(bot, eid)
        except Exception:          # davomatni saqlashni hech qachon buzmasin
            import logging
            logging.getLogger(__name__).exception("streak check failed (enrollment %s)", eid)


async def _check_one(bot: Bot, eid: int) -> None:
    async with Session() as s:
        e = await s.get(Enrollment, eid, options=[selectinload(Enrollment.student), selectinload(Enrollment.group)])
        if not e or not e.active:
            return
        run = await absence_streak(s, eid)
        n = len(run)
        if n < 2:
            return
        last = run[0]
        name, gname = e.student.full_name, e.group.name
        stu = await s.get(Student, e.student_id, options=[selectinload(Student.parents)], populate_existing=True)
        phones = ", ".join(p.phone for p in stu.parents) or stu.phone or "raqam yo'q"
        boss = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
        fin = [x.tg_id for x in await S.staff_with_role(s, "moliya") if x.tg_id]
        admins = [x.tg_id for x in await S.staff_with_role(s, "admin") if x.tg_id]
        teacher = await s.get(Staff, e.group.teacher_id) if e.group.teacher_id else None
        if n == 2:
            if not await _flag(s, f"abs2_{eid}_{run[1].date}"):
                return
            await s.commit()
            text = (f"⚠️ <b>2 dars ketma-ket kelmadi</b>\n{name} · {gname}\n"
                    f"Darslar: {run[1].date:%d.%m}, {last.date:%d.%m}\nTel: {phones}\n"
                    "Keyingi darsga ham kelmasa — o'sha kundan avtomatik muzlatiladi.")
            for t in {*boss, *fin}:
                await send(bot, t, text)
            return
        # n >= 3: muzlatish (3-kelmagan dars kunidan). Sinov rejimida muzlatilmaydi — haqiqiy o'quvchilarga ta'sir qilmasin.
        from app.bot.golive import is_test
        if await is_test(s):
            return
        third = sorted(run, key=lambda x: x.date)[2]          # ketma-ketlikdagi 3-kelmagan dars
        if not await _flag(s, f"abs3_{eid}_{third.date}"):
            return
        if await S.is_frozen(s, e, third.date):
            await s.commit()
            return
        start = third.date
        f = Freeze(enrollment_id=eid, start=start, end=start + timedelta(days=FREEZE_DAYS),
                   reason="3 dars ketma-ket kelmadi (avtomatik)", recalc="kutilmoqda")
        s.add(f)
        await s.flush()
        from app.bot.status import _sync_student_status
        await _sync_student_status(s, e.student)
        await S.audit(s, None, "muzlatish", student=name, group=gname, date=f"{start:%d.%m}-", auto=True)
        fam = await S.parent_tg_ids(s, e.student_id)
        fid = f.id
        await s.commit()
    note = (f"❄️ <b>Avtomatik muzlatildi</b>\n{name} · {gname}\n3 dars ketma-ket kelmadi — {start:%d.%m.%Y} dan muzlatildi "
            f"(davomat va eslatmalar to'xtadi).\nTel: {phones}\n\n"
            "❓ <b>Shu davr uchun qayta hisob (to'lovni kamaytirish) bo'ladimi?</b>\nQaror chiqquncha to'lov o'zgarmaydi.")
    from app.bot.status import _ask_finance
    await _ask_finance(bot, fid, extra=note, to_boss=True)
    for t in admins:
        await send(bot, t, f"❄️ {name} · {gname} — 3 dars ketma-ket kelmagani uchun muzlatildi. Qo'ng'iroq qilib sababini aniqlang: {phones}")
    if teacher and teacher.tg_id:
        await send(bot, teacher.tg_id, f"❄️ {name} «{gname}» — 3 dars ketma-ket kelmagani uchun muzlatildi.")
    for t in fam:
        await send(bot, t, xabar("❄️", "O'rin vaqtincha muzlatildi", f"{name} · {gname}", lines=["Sabab: 3 dars ketma-ket kelmadi."],
                                note="Qaytmoqchi bo'lsangiz, markaz bilan bog'laning."))
