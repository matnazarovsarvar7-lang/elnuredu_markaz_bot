"""Nazoratlar Mini App'da (o'qish): shu haftadagi nazoratlar va testlar holati — botdagi «📝 Nazoratlar» bilan bir xil ma'lumot.
Test tuzish/yuklash/so'rash (rasm, fayl) botda qoladi.

POST /o/api/st/exams — {init}: rejadagi nazoratlar (+ ko'chirish mumkin kunlar) + testlar holati (telefon yo'q)
POST /o/api/st/exam/move — {init, id, day}: nazorat kunini o'zgartirish — botdagi `exams.move_exam` (bugunga qo'yib bo'lmaydi)
"""
from __future__ import annotations

from aiohttp import web
from sqlalchemy import select

from app import online_api as OA
from app import services as S
from app.bot import exams as EX
from app.bot import tests_flow as TF
from app.db.models import Group, Test
from app.staff_api import role_of

WHO = ("oqituvchi", "yordamchi", "rahbar")


async def exams(req: web.Request) -> web.Response:
    d, tg = await OA._cab_user(req)
    if not tg:
        return OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        st = (await S.who_by_tg(s, tg)).staff
        if not st or role_of(st) not in WHO:
            return OA._err("Bu bo'lim o'qituvchi va rahbar uchun", 403)
        role = role_of(st)
        from datetime import timedelta
        eff = EX.eff_week(EX.now().date())
        plan = await EX._my_exams(s, st, role, lo=eff)                                     # faqat joriy/yangi hafta va keyingilari
        old = await EX._my_exams(s, st, role, lo=eff - timedelta(days=84), hi=eff)         # o'tgan haftalar — tarix (12 hafta)
        q = (select(Test, Group.name).join(Group, Group.id == Test.group_id).where(Group.active)
             .order_by(Test.id.desc()).limit(15))
        from datetime import datetime
        fl = await S.billing_floor(s) or EX.LAUNCH_MONTH
        q = q.where(Test.created_at >= datetime(fl[0], fl[1], 1))
        if role != "rahbar":
            gids = [g.id for g in await S.teacher_groups(s, st, role)]
            q = q.where(Test.group_id.in_(gids or [0]))
        tests = (await s.execute(q)).all()
        n_req = len(await TF.pending_requests(s)) if role == "rahbar" else 0
        plan_out = []
        for e, g in plan:
            days = []
            if e.status == "reja" and await EX._may_manage(s, st, e, g):
                days = [{"d": d.isoformat(), "t": EX.fmt_day(d)} for d in await EX.move_options(s, e, g)]
            plan_out.append({"id": e.id, "day": EX.fmt_day(e.date), "group": g.name, "monthly": bool(e.monthly),
                             "status": EX.STATUS[e.status], "days": days})
        hist: dict = {}
        for e, g in old:
            hist.setdefault(e.week, []).append({"day": EX.fmt_day(e.date), "group": g.name, "monthly": bool(e.monthly),
                                                "status": EX.STATUS[e.status], "st": e.status})
        history = [{"week": f"{w:%d.%m}–{w + timedelta(days=5):%d.%m}", "items": hist[w],
                    "done": sum(1 for i in hist[w] if i["st"] == "otdi"), "miss": sum(1 for i in hist[w] if i["st"] == "otkazilmadi")}
                   for w in sorted(hist, reverse=True)]
        week_label = f"{eff:%d.%m}–{eff + timedelta(days=5):%d.%m}"
    return web.json_response({
        "ok": True, "role": role, "requests": n_req, "plan": plan_out, "history": history, "week": week_label,
        "tests": [{"id": t.id, "group": gn, "topic": (t.topic or "")[:60], "status": TF.ST.get(t.status, t.status)}
                  for t, gn in tests]}, headers={"Cache-Control": "no-store"})


async def move(req: web.Request) -> web.Response:
    from datetime import date
    d, tg = await OA._cab_user(req)
    if not tg:
        return OA._err("Telegram orqali oching", 403)
    try:
        eid, day = int(d.get("id")), date.fromisoformat(str(d.get("day")))
    except (TypeError, ValueError):
        return OA._err("So'rov noto'g'ri", 400)
    r = await EX.move_exam(req.app["bot"], tg, eid, day)
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "new": EX.fmt_day(r["new"])})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/st/exams", exams)
    app.router.add_post("/o/api/st/exam/move", move)
