"""Rahbar Mini App'da: oylik hisob-kitob (faqat o'qish; berish — botda, PIN bilan) va o'quvchi davomat tarixi + tahrirlash.

POST /o/api/boss/pay — {init, month?}: har xodim hisobi, berilgan/qolgan
POST /o/api/boss/ath — {init, sid, eid?, month?}: o'quvchi guruhlari va tanlangan oy darslari (telefon yo'q)
POST /o/api/boss/ate — {init, eid, lid, mark?, hw?, grade?, reason?}: bot bilan bir xil `att_history.apply_change`
"""
from __future__ import annotations

from aiohttp import web
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app import online_api as OA
from app import payroll as PR
from app import services as S
from app.bot import att_history as AH
from app.bot import boss_pay as BP
from app.db.models import Enrollment, Student
from app.staff_api import role_of


async def _boss(req):
    d, tg = await OA._cab_user(req)
    if not tg:
        return d, None, OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
        if not who.staff or role_of(who.staff) != "rahbar":
            return d, None, OA._err("Faqat rahbar", 403)
    return d, tg, None


async def pay(req: web.Request) -> web.Response:
    d, tg, err = await _boss(req)
    if err is not None:
        return err
    base = PR.current_month(BP.now().replace(tzinfo=None))
    month = str(d.get("month") or base)
    async with OA.Session() as s:
        data = await BP.month_rows(s, month)
    rows = [{"name": r["staff"].full_name, "roles": r["roles"], "lines": [[n, v] for n, v in r["lines"]], "gross": r["gross"],
             "avans": r["avans"], "bonus": r["bonus"], "penalty": r["penalty"], "net": r["net"], "paid": r["paid"],
             "left": r["left"], "estimate": r["estimate"]} for r in data["rows"]]
    months = [PR.prev_month(PR.prev_month(base)), PR.prev_month(base), base]
    return web.json_response({"ok": True, "month": month, "title": BP.month_title(month), "closed": data["closed"],
                              "rows": rows, "total": data["total"], "paid": data["paid"], "left": data["left"],
                              "months": [{"m": m, "t": BP.month_title(m)} for m in months]},
                             headers={"Cache-Control": "no-store"})


async def ath(req: web.Request) -> web.Response:
    d, tg, err = await _boss(req)
    if err is not None:
        return err
    try:
        sid = int(d.get("sid") or 0)
        eid = int(d.get("eid") or 0)
    except (TypeError, ValueError):
        return OA._err("So'rov noto'g'ri", 400)
    async with OA.Session() as s:
        stu = await s.get(Student, sid)
        if not stu:
            return OA._err("O'quvchi topilmadi", 404)
        enrs = list((await s.execute(select(Enrollment).where(Enrollment.student_id == sid).options(selectinload(Enrollment.group))
                                     .order_by(Enrollment.join_date.desc()))).scalars())
        if not enrs:
            return OA._err("Guruhi yo'q", 404)
        eid = eid if any(e.id == eid for e in enrs) else enrs[0].id
        enr, rows = await AH.history(s, eid)
        from app.bot.fixes import month_closed
        months = sorted({AH.ym(l.date) for l, _ in rows}) or [AH.ym(AH.today())]
        month = str(d.get("month") or months[-1])
        month = month if month in months else months[-1]
        closed = await month_closed(s, AH.date(int(month[:4]), int(month[5:]), 1))
    st = AH.stats(rows)
    lessons = [{"lid": l.id, "d": f"{l.date:%d.%m}", "cancelled": bool(l.cancelled), "mark": a.mark if a else None,
                "hw": a.homework if a else None, "grade": a.grade if a else None,
                "reason": a.absence_reason if a else None} for l, a in reversed(rows) if AH.ym(l.date) == month]
    return web.json_response({"ok": True, "name": stu.full_name, "eid": eid, "group": enr.group.name, "month": month,
                              "title": AH.month_title(month), "months": months, "closed": closed, "stats": st, "lessons": lessons,
                              "enrs": [{"eid": e.id, "group": e.group.name} for e in enrs]},
                             headers={"Cache-Control": "no-store"})


async def ate(req: web.Request) -> web.Response:
    d, tg, err = await _boss(req)
    if err is not None:
        return err
    try:
        eid, lid = int(d["eid"]), int(d["lid"])
    except (KeyError, TypeError, ValueError):
        return OA._err("So'rov noto'g'ri", 400)
    kw: dict = {}
    if d.get("mark") in ("k", "l", "y"):
        kw["mark"] = d["mark"]
    if d.get("hw") in ("done", "part", "none"):
        kw["hw"] = d["hw"]
    if "grade" in d and d["grade"] in ("alo", "yaxshi", "qoniqarli", "yomon", "x"):
        kw["grade"] = d["grade"]
    if d.get("reason"):
        kw["reason"] = str(d["reason"])
    from app.bot.handlers import REASONS
    if kw.get("reason") and kw["reason"] not in REASONS:
        return OA._err("Sabab noto'g'ri", 400)
    r = await AH.apply_change(req.app.get("bot"), tg, eid, lid, **kw)
    if r.get("err"):
        return OA._err(r["err"], 400)
    return web.json_response({"ok": True, "notes": r["notes"]})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/boss/pay", pay)
    app.router.add_post("/o/api/boss/ath", ath)
    app.router.add_post("/o/api/boss/ate", ate)
