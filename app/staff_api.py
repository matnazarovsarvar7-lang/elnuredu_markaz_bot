"""Xodim Mini App bosh ekrani: o'qituvchi, yordamchi o'qituvchi, admin (faqat o'qish).

POST /o/api/staff/home — {init}: joriy roldagi xodim uchun «bugun» ma'lumoti
GET  /o/s              — sahifa

O'qituvchi/yordamchi faqat o'z guruhlarini ko'radi. Admin qarz sonini faqat rahbar ruxsat bergan bo'lsa ko'radi.
Telefon va moliya summalari bu ekranda yo'q.
"""
from __future__ import annotations

from pathlib import Path

from aiohttp import web
from sqlalchemy import func, select

from app import family_api as F
from app import online_api as OA
from app import services as S
from app.config import settings
from app.db.models import Attendance, Lead, Lesson, Setting, Test

SPAGE = Path(__file__).parent / "web" / "staff.html"
ROLES = ("oqituvchi", "yordamchi", "admin")


def role_of(st) -> str:
    roles = st.role_list()
    return st.current_role if st.current_role in roles else (roles[0] if roles else "")


async def teacher_view(s, st, role: str, t) -> dict:
    groups = S.todays_groups(await S.teacher_groups(s, st, role), t)
    items = []
    for g in sorted(groups, key=lambda x: x.start_time or 0):
        n = len(await S.group_roster(s, g.id, t))
        les = (await s.execute(select(Lesson).where(Lesson.group_id == g.id, Lesson.date == t))).scalar_one_or_none()
        marked = bool(les and (await s.execute(select(func.count(Attendance.id)).where(
            Attendance.lesson_id == les.id, Attendance.mark.is_not(None)))).scalar())
        items.append({"name": g.name, "time": f"{g.start_time:%H:%M}" if g.start_time else "", "room": g.room or "",
                      "n": n, "marked": marked, "ended": bool(les and les.ended_at), "cancelled": bool(les and les.cancelled)})
    allg = await S.teacher_groups(s, st, role)
    gids = [g.id for g in allg]
    review = (await s.execute(select(func.count(Test.id)).where(
            Test.status == "korib", (Test.requested_by == st.id) | (Test.group_id.in_(gids or [0]))))).scalar() or 0
    return {"lessons": items, "review": review, "groups": len(allg)}


async def admin_view(s) -> dict:
    leads = (await s.execute(select(func.count(Lead.id)).where(Lead.status == "yangi"))).scalar() or 0
    pays = len(await S.pending_payments(s))
    debts = None
    row = await s.get(Setting, "admin_sees_debts")
    if row and (row.value or {}).get("on"):
        t = F._today()
        debts = len(await S.debtors(s, t.year, t.month))
    return {"leads": leads, "pays": pays, "debts": debts}


async def home(req: web.Request) -> web.Response:
    _, tg = await OA._cab_user(req)
    if not tg:
        return OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
        st = who.staff
        if not st:
            return OA._err("Bu bo'lim markaz xodimlari uchun", 403)
        role = role_of(st)
        if role not in ROLES:
            return OA._err("Bu rol uchun ekran tez orada", 403)
        t = F._today()
        data = await (admin_view(s) if role == "admin" else teacher_view(s, st, role, t))
        titles = {"oqituvchi": "O'qituvchi", "yordamchi": "Yordamchi o'qituvchi", "admin": "Admin"}
        return web.json_response({"ok": True, "role": role, "title": titles[role], "name": st.full_name,
                                  "today": f"{t:%d.%m.%Y}", **data}, headers={"Cache-Control": "no-store"})


async def page(req: web.Request) -> web.Response:
    return web.Response(text=SPAGE.read_text(encoding="utf-8"), content_type="text/html", headers={"Cache-Control": "no-store"})


def staff_url(uname: str = "") -> str:
    return f"https://{settings.print_host}/o/s" + (f"?b={uname}" if uname else "") if settings.print_host else ""


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/staff/home", home)
    app.router.add_get("/o/s", page)
