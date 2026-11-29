"""Rahbar hisoboti Mini App ichida (faqat o'qish): tushum, chiqim, davomat, yangi o'quvchilar, qarz.

POST /o/api/boss/org    — {init}: xodimlar va guruhlar ro'yxati (faqat o'qish; telefon va oylik yo'q)
POST /o/api/boss/report — {init, p: bugun|hafta|oy|otgan}. Pul hisobi botdagi hisobot bilan bir xil funksiyalardan
(`reports.collect`, `reports.totals`). Ro'yxatda shaxsiy ma'lumot yo'q, faqat jami raqamlar.
"""
from __future__ import annotations

from datetime import date, timedelta

from aiohttp import web
from sqlalchemy import func, select

from app import family_api as F
from app import online_api as OA
from app import services as S
from app.db.models import Attendance, Enrollment, Group, Lesson, Staff
from app.staff_api import role_of

PERIODS = {"bugun": "Bugun", "hafta": "Oxirgi 7 kun", "oy": "Shu oy", "otgan": "O'tgan oy"}


def bounds(p: str, t: date) -> tuple[date, date]:
    if p == "bugun":
        return t, t
    if p == "hafta":
        return t - timedelta(days=6), t
    if p == "otgan":
        last = t.replace(day=1) - timedelta(days=1)
        return last.replace(day=1), last
    return t.replace(day=1), t


async def report(req: web.Request) -> web.Response:
    from app.bot.reports import collect, totals
    d, tg = await OA._cab_user(req)
    if not tg:
        return OA._err("Telegram orqali oching", 403)
    p = str(d.get("p") or "oy")
    if p not in PERIODS:
        return OA._err("Davr noto'g'ri", 400)
    t = F._today()
    d1, d2 = bounds(p, t)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
        if not who.staff or role_of(who.staff) != "rahbar":
            return OA._err("Faqat rahbar", 403)
        tot = totals(await collect(s, d1, d2))
        marks = dict((await s.execute(
            select(Attendance.mark, func.count(Attendance.id)).join(Lesson, Lesson.id == Attendance.lesson_id)
            .where(Lesson.date >= d1, Lesson.date <= d2, Attendance.mark.is_not(None))
            .group_by(Attendance.mark))).all())
        n = sum(marks.values())
        pct = round(100 * (marks.get("k", 0) + marks.get("l", 0)) / n) if n else None
        held = (await s.execute(select(func.count(Lesson.id)).where(
            Lesson.date >= d1, Lesson.date <= d2, Lesson.confirmed_at.is_not(None)))).scalar() or 0
        cancelled = (await s.execute(select(func.count(Lesson.id)).where(
            Lesson.date >= d1, Lesson.date <= d2, Lesson.cancelled))).scalar() or 0
        new = (await s.execute(select(func.count(Enrollment.id)).where(
            Enrollment.registered_at >= d1, Enrollment.registered_at <= d2))).scalar() or 0
        debt = sum(x.debt for x in await S.student_debtors(s, t.year, t.month))
        await s.commit()
    return web.json_response({
        "ok": True, "p": p, "label": PERIODS[p], "from": f"{d1:%d.%m.%Y}", "to": f"{d2:%d.%m.%Y}",
        "money": {k: tot[k] for k in ("tushum", "naqd", "karta", "xizmat", "xarajat", "oylik", "chiqim", "sof", "kutilmoqda")},
        "att": {"pct": pct, "marks": n, "absent": marks.get("y", 0)},
        "lessons": {"held": held, "cancelled": cancelled}, "new": new, "debt": debt},
        headers={"Cache-Control": "no-store"})


async def org(req: web.Request) -> web.Response:
    d, tg = await OA._cab_user(req)
    if not tg:
        return OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
        if not who.staff or role_of(who.staff) != "rahbar":
            return OA._err("Faqat rahbar", 403)
        staff = list((await s.execute(select(Staff).where(Staff.active).order_by(Staff.full_name))).scalars())
        names = {x.id: x.full_name for x in staff}
        groups = list((await s.execute(select(Group).where(Group.active).order_by(Group.name))).scalars())
        cnt = dict((await s.execute(select(Enrollment.group_id, func.count(Enrollment.id))
                                    .where(Enrollment.active).group_by(Enrollment.group_id))).all())
        mine: dict[int, int] = {}
        for g in groups:
            for sid in (g.teacher_id, g.assistant_id):
                if sid:
                    mine[sid] = mine.get(sid, 0) + 1
        return web.json_response({
            "ok": True,
            "staff": [{"name": x.full_name, "roles": [S.ROLE_TITLES.get(r, r) for r in x.role_list()],
                       "groups": mine.get(x.id, 0), "app": bool(x.tg_id)} for x in staff],
            "groups": [{"name": g.name, "days": F.DAYS.get(g.days, ""), "time": f"{g.start_time:%H:%M}" if g.start_time else "",
                        "room": g.room or "", "teacher": names.get(g.teacher_id, ""), "assistant": names.get(g.assistant_id, ""),
                        "n": cnt.get(g.id, 0)} for g in groups]}, headers={"Cache-Control": "no-store"})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/boss/report", report)
    app.router.add_post("/o/api/boss/org", org)
