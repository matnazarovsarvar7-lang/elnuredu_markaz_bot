"""O'tgan kun davomati — Mini App (app/bot/late_att.py servislari).
POST /o/api/st/late/list     — {init}: davomat olinmagan o'tgan darslar (rahbar — hammasi, o'qituvchi — o'ziniki, holati bilan)
POST /o/api/st/late/request  — {init, g, day, reason}: rahbardan ruxsat so'rash
POST /o/api/st/late/decide   — {init, g, day, ok}: rahbar ruxsat/rad (botdagi ✅/❌ bilan bir xil)
POST /o/api/st/late/open     — {init, g, day}: o'quvchilar ro'yxati
POST /o/api/st/late/save     — {init, g, day, marks}: davomatni kiritish"""
from __future__ import annotations

from datetime import date

from aiohttp import web

from app import online_api as OA
from app.bot import late_att as L


async def _ctx(req: web.Request):
    d, tg = await OA._cab_user(req)
    if not tg:
        return d, 0, None, None, OA._err("Telegram orqali oching", 403)
    try:
        gid = int(d.get("g"))
        day = date.fromisoformat(str(d.get("day"))[:10])
    except (TypeError, ValueError):
        return d, tg, None, None, OA._err("Guruh yoki sana noto'g'ri", 400)
    return d, tg, gid, day, None


def _out(r: dict, **kw) -> web.Response:
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({**r, **kw}, headers={"Cache-Control": "no-store"})


async def lst(req: web.Request) -> web.Response:
    d, tg = await OA._cab_user(req)
    if not tg:
        return OA._err("Telegram orqali oching", 403)
    return _out(await L.late_list(tg))


async def request(req: web.Request) -> web.Response:
    d, tg, gid, day, err = await _ctx(req)
    return err if err is not None else _out(await L.request_late(req.app["bot"], tg, gid, day, str(d.get("reason") or "")))


async def decide(req: web.Request) -> web.Response:
    d, tg, gid, day, err = await _ctx(req)
    return err if err is not None else _out(await L.decide_late(req.app["bot"], tg, gid, day, bool(d.get("ok"))))


async def open_(req: web.Request) -> web.Response:
    d, tg, gid, day, err = await _ctx(req)
    return err if err is not None else _out(await L.late_roster(tg, gid, day))


async def save(req: web.Request) -> web.Response:
    d, tg, gid, day, err = await _ctx(req)
    if err is not None:
        return err
    if not isinstance(d.get("marks"), dict):
        return OA._err("Belgilar yo'q", 400)
    return _out(await L.late_save(req.app["bot"], tg, gid, day, d["marks"]))


def add_routes(app: web.Application) -> None:
    for p, fn in (("list", lst), ("request", request), ("decide", decide), ("open", open_), ("save", save)):
        app.router.add_post(f"/o/api/st/late/{p}", fn)
