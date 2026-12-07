"""Takrorlarni oldini olish va tuzatish: bir o'quvchi bir guruhda ikki marta bo'lmaydi.

- `active_enrollment` — o'quvchi shu guruhda faol bo'lsa, o'sha yozuv (qo'shishdan oldin tekshiriladi).
- `merge_enrollments` — bir (o'quvchi, guruh) uchun bir nechta faol yozuv bo'lsa, bittasiga birlashtiradi:
  davomat, to'lov, nazorat natijasi, test, muzlatish yozuvlari ko'chiriladi — hech narsa yo'qolmaydi.
- `find_dup_students` / `merge_students` — bir xil ism + bir xil ota-ona (yoki o'quvchi) raqami bilan ikki marta
  ochilgan o'quvchilarni topadi va bittasiga birlashtiradi.
"""
from __future__ import annotations

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import services as S
from app.db.models import (Achievement, Attendance, CoinTx, Enrollment, ExamResult, Freeze, Murojaat, Order,
                           Parent, Payment, ServiceSale, Student, StudentParent, SurveyAnswer, TestPaper)


async def active_enrollment(s: AsyncSession, student_id: int, group_id: int) -> Enrollment | None:
    return (await s.execute(select(Enrollment).where(
        Enrollment.student_id == student_id, Enrollment.group_id == group_id, Enrollment.active)
        .order_by(Enrollment.id))).scalars().first()


async def _move_enrollment_rows(s: AsyncSession, src: int, dst: int) -> None:
    """src yozuvining barcha bog'liq ma'lumotlarini dst ga ko'chiradi (to'qnashuvda dst dagisi qoladi)."""
    have = set((await s.execute(select(Attendance.lesson_id).where(Attendance.enrollment_id == dst))).scalars())
    if have:
        await s.execute(delete(Attendance).where(Attendance.enrollment_id == src, Attendance.lesson_id.in_(have)))
    await s.execute(update(Attendance).where(Attendance.enrollment_id == src).values(enrollment_id=dst))
    have_ex = set((await s.execute(select(ExamResult.exam_id).where(ExamResult.enrollment_id == dst))).scalars())
    if have_ex:
        await s.execute(delete(ExamResult).where(ExamResult.enrollment_id == src, ExamResult.exam_id.in_(have_ex)))
    await s.execute(update(ExamResult).where(ExamResult.enrollment_id == src).values(enrollment_id=dst))
    for M in (Payment, TestPaper, Freeze):
        await s.execute(update(M).where(M.enrollment_id == src).values(enrollment_id=dst))


async def merge_enrollments(s: AsyncSession, student_id: int | None = None) -> int:
    """Takror faol yozuvlarni birlashtiradi. Qaytaradi: o'chirilgan takrorlar soni."""
    q = select(Enrollment).where(Enrollment.active).order_by(Enrollment.student_id, Enrollment.group_id, Enrollment.id)
    if student_id:
        q = q.where(Enrollment.student_id == student_id)
    seen: dict[tuple[int, int], Enrollment] = {}
    removed = 0
    for e in (await s.execute(q)).scalars().all():
        k = (e.student_id, e.group_id)
        keep = seen.get(k)
        if keep is None:
            seen[k] = e
            continue
        await _move_enrollment_rows(s, e.id, keep.id)
        if e.join_date < keep.join_date:
            keep.join_date = e.join_date
        if keep.price_override is None and e.price_override is not None:
            keep.price_override = e.price_override
        await s.execute(delete(Enrollment).where(Enrollment.id == e.id))
        removed += 1
    await s.flush()
    return removed


async def _phones(s: AsyncSession, st: Student) -> set[str]:
    ph = {x for x in (st.phone,) if x}
    ph |= set((await s.execute(select(Parent.phone).join(StudentParent, StudentParent.parent_id == Parent.id)
                               .where(StudentParent.student_id == st.id))).scalars())
    return {p for p in ph if p}


async def find_dup_students(s: AsyncSession) -> list[list[Student]]:
    """Bir xil ism (x/h, o'/o farqlarsiz) va umumiy telefon raqami bor o'quvchilar guruhlari."""
    studs = (await s.execute(select(Student).order_by(Student.id))).scalars().all()
    by: dict[str, list[Student]] = {}
    for x in studs:
        by.setdefault(S.name_key(x.full_name), []).append(x)
    out = []
    for lst in by.values():
        if len(lst) < 2:
            continue
        ph = {x.id: await _phones(s, x) for x in lst}
        used: set[int] = set()
        for i, a in enumerate(lst):
            if a.id in used:
                continue
            grp = [a] + [b for b in lst[i + 1:] if b.id not in used and ph[a.id] & ph[b.id]]
            if len(grp) > 1:
                used |= {x.id for x in grp}
                out.append(grp)
    return out


async def merge_students(s: AsyncSession, keep_id: int, dup_id: int) -> dict:
    """dup o'quvchini keep ga qo'shadi: guruhlar, to'lov, davomat, tanga, murojaat va h.k. ko'chadi."""
    if keep_id == dup_id:
        return {"moved": 0}
    keep, dup = await s.get(Student, keep_id), await s.get(Student, dup_id)
    if not keep or not dup:
        return {"moved": 0}
    mine = (await s.execute(select(Enrollment).where(Enrollment.student_id == keep_id))).scalars().all()
    for e in (await s.execute(select(Enrollment).where(Enrollment.student_id == dup_id))).scalars().all():
        twin = next((k for k in mine if k.group_id == e.group_id and (k.join_date == e.join_date or (k.active and e.active))), None)
        if twin:                              # shu guruhda allaqachon bor — ma'lumotlari o'shaga qo'shiladi
            await _move_enrollment_rows(s, e.id, twin.id)
            if e.join_date < twin.join_date and twin.active:
                twin.join_date = e.join_date
            await s.execute(delete(Enrollment).where(Enrollment.id == e.id))
        else:
            e.student_id = keep_id
            mine.append(e)
    await s.flush()
    removed = await merge_enrollments(s, keep_id)
    for M in (CoinTx, Order, Murojaat, Achievement, ServiceSale):
        await s.execute(update(M).where(M.student_id == dup_id).values(student_id=keep_id))
    have = set((await s.execute(select(SurveyAnswer.month, SurveyAnswer.group_id)
                                .where(SurveyAnswer.student_id == keep_id))).all())
    for a in (await s.execute(select(SurveyAnswer).where(SurveyAnswer.student_id == dup_id))).scalars().all():
        if (a.month, a.group_id) in have:
            await s.delete(a)
        else:
            a.student_id = keep_id
    kp = set((await s.execute(select(StudentParent.parent_id).where(StudentParent.student_id == keep_id))).scalars())
    for pid in (await s.execute(select(StudentParent.parent_id).where(StudentParent.student_id == dup_id))).scalars().all():
        if pid not in kp:
            s.add(StudentParent(student_id=keep_id, parent_id=pid))
    await s.execute(delete(StudentParent).where(StudentParent.student_id == dup_id))
    keep.coins = (keep.coins or 0) + (dup.coins or 0)
    for f in ("tg_id", "phone", "school", "region", "grade", "birth", "gender"):
        if getattr(keep, f) in (None, "") and getattr(dup, f) not in (None, ""):
            setattr(keep, f, getattr(dup, f))
    if dup.status == "faol":
        keep.status = "faol"
    await s.flush()
    await s.delete(dup)
    await s.flush()
    return {"moved": 1, "enrollments_merged": removed}


async def auto_merge_all(s: AsyncSession) -> dict:
    """Barcha aniq takrorlarni birlashtiradi: avval ko'proq yozuvi bor (yoki eskisi) saqlanadi."""
    n_e = await merge_enrollments(s)
    n_s = 0
    for grp in await find_dup_students(s):
        cnt = {x.id: (await s.execute(select(Enrollment.id).where(Enrollment.student_id == x.id))).scalars().all() for x in grp}
        grp.sort(key=lambda x: (-len(cnt[x.id]), x.id))
        for d in grp[1:]:
            await merge_students(s, grp[0].id, d.id)
            n_s += 1
    return {"enrollments": n_e, "students": n_s}
