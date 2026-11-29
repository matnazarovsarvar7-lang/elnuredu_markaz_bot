"""O'qituvchi davomati Mini App ichida (botdagi «📋 Bugungi darslar» bilan bir xil mantiq).

POST /o/api/st/att/open — {init, g}: bugungi dars ro'yxati (o'quvchi ismi va belgisi; telefon yo'q)
POST /o/api/st/att/save — {init, g, marks:{enrollment_id: k|l|y}}: `handlers.submit_attendance` (coin, audit, adminga xabar)

Faqat o'z guruhi (rahbar — hammasi), faqat bugungi dars, faqat bir marta (keyin tuzatish botda).
"""
from __future__ import annotations

from aiohttp import web
from sqlalchemy import select

from app import family_api as F
from app import online_api as OA
from app import services as S
from app.db.models import Attendance, Group, Lesson
from app.staff_api import role_of

WHO = ("oqituvchi", "yordamchi", "rahbar")


async def _ctx(req: web.Request):
    """(data, tg, staff, group, err) — guruh shu xodimniki va bugun darsi bor bo'lsagina."""
    d, tg = await OA._cab_user(req)
    if not tg:
        return d, 0, None, None, OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
        st = who.staff
        if not st or role_of(st) not in WHO:
            return d, tg, None, None, OA._err("Bu amal o'qituvchi uchun", 403)
        try:
            gid = int(d.get("g"))
        except (TypeError, ValueError):
            return d, tg, None, None, OA._err("Guruh topilmadi", 404)
        mine = S.todays_groups(await S.teacher_groups(s, st, role_of(st)), F._today())
        g = next((x for x in mine if x.id == gid), None)
        if not g:
            return d, tg, None, None, OA._err("Bu guruhda bugun sizning darsingiz yo'q", 403)
    return d, tg, st, g, None


async def att_open(req: web.Request) -> web.Response:
    d, tg, st, g, err = await _ctx(req)
    if err is not None:
        return err
    t = F._today()
    async with OA.Session() as s:
        les = (await s.execute(select(Lesson).where(Lesson.group_id == g.id, Lesson.date == t))).scalar_one_or_none()
        roster = await S.group_roster(s, g.id, t)
        marks = {}
        if les:
            marks = {a.enrollment_id: a.mark for a in (await s.execute(
                select(Attendance).where(Attendance.lesson_id == les.id))).scalars() if a.mark}
        done = bool(les and les.confirmed_at)
        return web.json_response({
            "ok": True, "group": g.name, "date": f"{t:%d.%m.%Y}", "done": done,
            "cancelled": bool(les and les.cancelled), "ended": bool(les and les.ended_at),
            "rows": [{"e": e.id, "name": e.student.full_name, "m": marks.get(e.id, "k")} for e in roster]},
            headers={"Cache-Control": "no-store"})


async def att_save(req: web.Request) -> web.Response:
    from app.bot.handlers import submit_attendance
    d, tg, st, g, err = await _ctx(req)
    if err is not None:
        return err
    t = F._today()
    raw = d.get("marks")
    if not isinstance(raw, dict):
        return OA._err("Belgilar yo'q", 400)
    async with OA.Session() as s:
        les = await S.get_or_create_lesson(s, g.id, t)
        await s.commit()
        if les.cancelled:
            return OA._err("Bu dars bekor qilingan", 409)
        if les.confirmed_at:
            return OA._err("Davomat allaqachon olingan. Tuzatish botda.", 409)
        roster = {e.id for e in await S.group_roster(s, g.id, t)}
        lid = les.id
    marks = {}
    try:
        for k, v in raw.items():
            if int(k) in roster and v in ("k", "l", "y"):
                marks[int(k)] = v
    except (TypeError, ValueError):
        return OA._err("Belgilar noto'g'ri", 400)
    for e in roster:                      # belgilanmaganlar — «keldi» (botdagi standart)
        marks.setdefault(e, "k")
    if not marks:
        return OA._err("Guruhda faol o'quvchi yo'q", 409)
    r = await submit_attendance(req.app["bot"], tg, lid, marks)
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "counts": r["counts"]})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/st/att/open", att_open)
    app.router.add_post("/o/api/st/att/save", att_save)
