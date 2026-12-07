"""Xodim Mini App bosh ekrani: o'qituvchi, yordamchi, admin, moliya, rahbar (faqat o'qish).

POST /o/api/staff/home — {init}: joriy roldagi xodim uchun «bugun» ma'lumoti
GET  /o/s              — sahifa

O'qituvchi/yordamchi faqat o'z guruhlarini ko'radi. Admin qarz sonini faqat rahbar ruxsat bergan bo'lsa ko'radi.
Telefon bu ekranda yo'q. Tushum summasi faqat moliya va rahbarga.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from aiohttp import web
from sqlalchemy import func, select

from app import family_api as F
from app import online_api as OA
from app import services as S
from app.config import settings
from app.db.models import CashClose, Enrollment, Staff, CashHandover, Attendance, Expense, Group, Lead, Lesson, Payment, Payout, Student, Test

SPAGE = Path(__file__).parent / "web" / "staff.html"
ROLES = ("oqituvchi", "yordamchi", "admin", "moliya", "rahbar")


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
        ended = bool(les and les.ended_at)
        cancelled = bool(les and les.cancelled)
        late = bool(marked and not ended and not cancelled and g.end_time and
                    datetime.now(ZoneInfo(settings.timezone)).replace(tzinfo=None) > datetime.combine(t, g.end_time))
        items.append({"g": g.id, "name": g.name, "time": f"{g.start_time:%H:%M}" if g.start_time else "", "room": g.room or "",
                      "n": n, "marked": marked, "ended": ended, "cancelled": cancelled, "late": late})
    allg = await S.teacher_groups(s, st, role)
    gids = [g.id for g in allg]
    review = (await s.execute(select(func.count(Test.id)).where(
            Test.status == "korib", (Test.requested_by == st.id) | (Test.group_id.in_(gids or [0]))))).scalar() or 0
    return {"lessons": items, "review": review, "groups": len(allg)}


async def admin_view(s) -> dict:
    leads = (await s.execute(select(func.count(Lead.id)).where(Lead.status == "yangi"))).scalar() or 0
    pays = len(await S.pending_payments(s))
    from datetime import timedelta
    absn = (await s.execute(select(func.count(Attendance.id)).join(Lesson, Lesson.id == Attendance.lesson_id).where(
        Attendance.mark == "y", Attendance.absence_reason.is_(None), Lesson.cancelled.is_not(True),
        Lesson.date >= F._today() - timedelta(days=14)))).scalar() or 0
    return {"leads": leads, "pays": pays, "abs": absn, "debts": None}      # admin qarzdorlar ro'yxatini ko'rmaydi


async def _income(s, t) -> int:
    return (await s.execute(select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.status == "tasdiq", Payment.paid_date == t, Payment.void_of.is_(None), Payment.voided_at.is_(None)))).scalar() or 0


async def _waiting(s) -> dict:
    hos = (await s.execute(select(func.count(CashHandover.id)).where(
        CashHandover.status == "kutilmoqda", CashHandover.to_kind == "rahbar"))).scalar() or 0
    avs = (await s.execute(select(func.count(Payout.id)).where(Payout.status == "kutilmoqda", Payout.kind.in_(("avans", "oylik_sorov"))))).scalar() or 0
    exs = (await s.execute(select(func.count(Expense.id)).where(Expense.status == "kutilmoqda"))).scalar() or 0
    pays = len(await S.pending_payments(s))
    tests = (await s.execute(select(func.count(Test.id)).where(Test.status.in_(("sorov", "qaytarildi"))))).scalar() or 0
    return {"pays": pays, "hos": hos, "avs": avs, "exs": exs, "tests": tests}


async def _today_pays(s, t) -> dict:
    """Bugungi tasdiqlangan to'lovlar: kim kiritgani bilan (Rahbar / Moliya / Admin) va usullar yig'indisi."""
    rows = (await s.execute(
        select(Payment, Student.full_name, Staff.full_name, Staff.roles)
        .join(Enrollment, Enrollment.id == Payment.enrollment_id)
        .join(Student, Student.id == Enrollment.student_id)
        .outerjoin(Staff, Staff.id == Payment.entered_by)
        .where(Payment.status == "tasdiq", Payment.paid_date == t, Payment.void_of.is_(None),
               Payment.voided_at.is_(None)).order_by(Payment.created_at.desc()))).all()
    items, by = [], {}
    for p, sn, an, roles in rows:
        who = "Rahbar" if roles and "rahbar" in str(roles) else ("Moliya" if roles and "moliya" in str(roles)
                                                                 else ("Admin" if an else "—"))
        by[p.method] = by.get(p.method, 0) + p.amount
        items.append({"student": sn, "amount": p.amount, "method": p.method, "by": who,
                      "time": (p.created_at + timedelta(hours=5)).strftime("%H:%M") if p.created_at else ""})
    return {"items": items[:40], "n": len(items), "by_method": by}


async def finance_view(s, t) -> dict:
    w = await _waiting(s)
    from app.bot.cash import expected_cash
    closed = (await s.execute(select(CashClose).where(
        CashClose.date == t, CashClose.status != "boshlang",
        (CashClose.decision.is_(None)) | (CashClose.decision != "qayta")).order_by(CashClose.id.desc()))).scalars().first()
    return {"income": await _income(s, t), "cash": await expected_cash(s), **w, "total": w["pays"] + w["hos"] + w["exs"],
            "debts_open": S.debt_list_state("moliya", t)[0], "debts_from": S.DEBT_FROM_DAY + 1,
            "today_pays": await _today_pays(s, t),
            "cash_closed": ({"given": closed.given or 0, "counted": closed.counted, "diff": closed.diff,
                             "at": (closed.created_at + timedelta(hours=5)).strftime("%H:%M")} if closed else None)}


async def boss_view(s, t) -> dict:
    from app.logic import onboard as OB
    w = await _waiting(s)
    students = (await s.execute(select(func.count(Student.id)).where(Student.status == "faol"))).scalar() or 0
    groups = S.todays_groups(list((await s.execute(select(Group).where(Group.active))).scalars()), t)
    return {**w, "total": sum(w.values()), "students": students, "lessons_today": len(groups),
            "income": await _income(s, t), "funnel": await OB.funnel(s)}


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
        if role == "admin":
            data = await admin_view(s)
        elif role == "moliya":
            data = await finance_view(s, t)
        elif role == "rahbar":
            data = await boss_view(s, t)
        else:
            data = await teacher_view(s, st, role, t)
        titles = {"oqituvchi": "O'qituvchi", "yordamchi": "Yordamchi o'qituvchi", "admin": "Admin", "moliya": "Moliya",
                  "rahbar": "Rahbar"}
        from app.bot.golive import banner_for
        launch = await banner_for(s, role)
        from app import payroll as _PR
        return web.json_response({"ok": True, "role": role, "title": titles[role], "name": st.full_name, "roles": st.role_list(),
                                  "today": f"{t:%d.%m.%Y}", "launch": launch, "grace": _PR.grace_info(t), **data}, headers={"Cache-Control": "no-store"})


async def page(req: web.Request) -> web.Response:
    return web.Response(text=SPAGE.read_text(encoding="utf-8"), content_type="text/html", headers={"Cache-Control": "no-store"})


def staff_url(uname: str = "") -> str:
    return f"https://{settings.print_host}/o/s" + (f"?b={uname}" if uname else "") if settings.print_host else ""


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/staff/home", home)
    app.router.add_get("/o/s", page)
