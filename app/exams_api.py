"""Nazoratlar Mini App'da (o'qish): shu haftadagi nazoratlar va testlar holati — botdagi «📝 Nazoratlar» bilan bir xil ma'lumot.
Test tuzish/yuklash/so'rash (rasm, fayl) botda qoladi.

POST /o/api/st/exams — {init}: rejadagi nazoratlar + testlar holati (telefon yo'q)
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
        plan = await EX._my_exams(s, st, role)
        q = select(Test, Group.name).join(Group, Group.id == Test.group_id).order_by(Test.id.desc()).limit(15)
        if role != "rahbar":
            gids = [g.id for g in await S.teacher_groups(s, st, role)]
            q = q.where(Test.group_id.in_(gids or [0]))
        tests = (await s.execute(q)).all()
        n_req = len(await TF.pending_requests(s)) if role == "rahbar" else 0
    return web.json_response({
        "ok": True, "role": role, "requests": n_req,
        "plan": [{"id": e.id, "day": EX.fmt_day(e.date), "group": g.name, "monthly": bool(e.monthly),
                  "status": EX.STATUS[e.status]} for e, g in plan],
        "tests": [{"id": t.id, "group": gn, "topic": (t.topic or "")[:60], "status": TF.ST.get(t.status, t.status)}
                  for t, gn in tests]}, headers={"Cache-Control": "no-store"})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/st/exams", exams)
