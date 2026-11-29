"""Dars rejasi Mini App ichida: bekor qilish, qo'shimcha dars, davomatni tuzatish.

Hammasi botdagi bilan bir xil servislar: `extra.request_cancel`, `extra.decide_cancel`, `extra.set_makeup`,
`fixes.fix_attendance` (rol, audit, ball, ota-onaga xabar shu yerda tekshiriladi).

POST /o/api/st/plan         — {init}: guruhlar (keyingi dars kunlari), qo'shimcha dars kutayotganlar, so'rovlar, tuzatish mumkin darslar
POST /o/api/st/cancel       — {init, g, day, reason}
POST /o/api/st/cancel/decide— {init, l, ok}  (faqat rahbar)
POST /o/api/st/makeup       — {init, l, day, time}
POST /o/api/st/fix/open     — {init, l}
POST /o/api/st/fix/save     — {init, l, marks:{enrollment_id: k|l|y}}
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from aiohttp import web
from sqlalchemy import select

from app import family_api as F
from app import online_api as OA
from app import services as S
from app.db.models import Group, Lesson
from app.logic.calendar import is_lesson_day
from app.staff_api import role_of

WHO = ("oqituvchi", "yordamchi", "rahbar")


async def _who(req: web.Request):
    d, tg = await OA._cab_user(req)
    if not tg:
        return d, 0, None, OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
        st = who.staff
        if not st or role_of(st) not in WHO:
            return d, tg, None, OA._err("Bu amal o'qituvchi uchun", 403)
        return d, tg, role_of(st), None


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


async def plan(req: web.Request) -> web.Response:
    from app.bot.fixes import lesson_fix_error
    d, tg, role, err = await _who(req)
    if err is not None:
        return err
    t = F._today()
    async with OA.Session() as s:
        st = (await S.who_by_tg(s, tg)).staff
        groups = await S.teacher_groups(s, st, role)
        gids = [g.id for g in groups] or [0]
        names = {g.id: g.name for g in groups}
        gl = [{"g": g.id, "name": g.name,
               "days": [f"{x.isoformat()}" for x in (t + timedelta(i) for i in range(0, 15))
                        if is_lesson_day(x, g.days)][:5]} for g in groups]
        need = (await s.execute(select(Lesson).where(Lesson.group_id.in_(gids), Lesson.cancelled,
                                                     Lesson.cancel_status == "tasdiq", Lesson.makeup_date.is_(None),
                                                     Lesson.date >= t - timedelta(days=14)))).scalars().all()
        wait = (await s.execute(select(Lesson).where(Lesson.group_id.in_(gids), Lesson.cancel_status == "sorov"))).scalars().all()
        recent = (await s.execute(select(Lesson).where(Lesson.group_id.in_(gids), Lesson.confirmed_at.is_not(None),
                                                       Lesson.date >= t - timedelta(days=7), Lesson.date <= t)
                                  .order_by(Lesson.date.desc()))).scalars().all()
        fix = []
        for l in recent:
            if await lesson_fix_error(s, st, l) is None:
                fix.append({"l": l.id, "name": names.get(l.group_id, ""), "date": f"{l.date:%d.%m}"})
        return web.json_response({
            "ok": True, "boss": role == "rahbar", "groups": gl,
            "need": [{"l": l.id, "name": names.get(l.group_id, ""), "date": f"{l.date:%d.%m}",
                      "last": (l.date + timedelta(days=14)).isoformat()} for l in need],
            "wait": [{"l": l.id, "name": names.get(l.group_id, ""), "date": f"{l.date:%d.%m}",
                      "reason": l.cancel_reason or ""} for l in wait],
            "fix": fix[:12]}, headers={"Cache-Control": "no-store"})


async def cancel(req: web.Request) -> web.Response:
    from app.bot.extra import request_cancel
    d, tg, role, err = await _who(req)
    if err is not None:
        return err
    gid = _int(d.get("g"))
    try:
        day = date.fromisoformat(str(d.get("day")))
    except ValueError:
        return OA._err("Sanani tanlang", 400)
    if gid is None:
        return OA._err("Guruhni tanlang", 400)
    r = await request_cancel(req.app["bot"], tg, gid, day, str(d.get("reason") or ""))
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "boss": r["boss"], "group": r["group"]})


async def cancel_decide(req: web.Request) -> web.Response:
    from app.bot.extra import decide_cancel
    d, tg, role, err = await _who(req)
    if err is not None:
        return err
    lid = _int(d.get("l"))
    if lid is None:
        return OA._err("Dars topilmadi", 404)
    r = await decide_cancel(req.app["bot"], tg, lid, bool(d.get("ok")))
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "approved": r["approved"]})


async def makeup(req: web.Request) -> web.Response:
    from app.bot.extra import set_makeup
    d, tg, role, err = await _who(req)
    if err is not None:
        return err
    lid = _int(d.get("l"))
    try:
        day = date.fromisoformat(str(d.get("day")))
    except ValueError:
        return OA._err("Sanani tanlang", 400)
    tm = str(d.get("time") or "").strip()
    if tm and not re.fullmatch(r"\d{1,2}:\d{2}", tm):
        return OA._err("Vaqt: 15:00", 400)
    if lid is None:
        return OA._err("Dars topilmadi", 404)
    r = await set_makeup(req.app["bot"], tg, lid, day, tm or None)
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "group": r["group"]})


async def fix_open(req: web.Request) -> web.Response:
    from app.bot.fixes import _att_rows, lesson_fix_error
    d, tg, role, err = await _who(req)
    if err is not None:
        return err
    lid = _int(d.get("l"))
    async with OA.Session() as s:
        les = await s.get(Lesson, lid) if lid is not None else None
        if not les:
            return OA._err("Dars topilmadi", 404)
        st = (await S.who_by_tg(s, tg)).staff
        e = await lesson_fix_error(s, st, les)
        if e:
            return OA._err(e, 403)
        rows = await _att_rows(s, lid)
        g = await s.get(Group, les.group_id)
    if not rows:
        return OA._err("Bu darsda davomat yo'q", 409)
    return web.json_response({"ok": True, "group": g.name, "date": f"{les.date:%d.%m}",
                              "rows": [{"e": e, "name": n, "m": m or "k"} for e, n, m, _ in rows]},
                             headers={"Cache-Control": "no-store"})


async def fix_save(req: web.Request) -> web.Response:
    from app.bot.fixes import fix_attendance
    d, tg, role, err = await _who(req)
    if err is not None:
        return err
    lid, raw = _int(d.get("l")), d.get("marks")
    if lid is None or not isinstance(raw, dict):
        return OA._err("Belgilar yo'q", 400)
    try:
        draft = {int(k): str(v) for k, v in raw.items()}
    except ValueError:
        return OA._err("Belgilar noto'g'ri", 400)
    r = await fix_attendance(req.app["bot"], tg, lid, draft)
    if r.get("err"):
        return OA._err(r["err"], 403)
    if r.get("none"):
        return web.json_response({"ok": True, "changed": 0})
    return web.json_response({"ok": True, "changed": len(r["changed"])})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/st/plan", plan)
    app.router.add_post("/o/api/st/cancel", cancel)
    app.router.add_post("/o/api/st/cancel/decide", cancel_decide)
    app.router.add_post("/o/api/st/makeup", makeup)
    app.router.add_post("/o/api/st/fix/open", fix_open)
    app.router.add_post("/o/api/st/fix/save", fix_save)
