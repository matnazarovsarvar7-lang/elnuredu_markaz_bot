"""Story ulashish API (kabinet 6-bosqich).

POST /o/api/story/link — {init, z, v, hs, hn}: imzoli rasm havolasi (taxminan 10 daqiqa) va o'sish kartasi ochiq-yo'qligi
POST /o/api/story/send — {init, z, v, hs, hn}: rasmni qatnashchining shaxsiy chatiga yuboradi (zaxira yo'l)
GET  /o/story.png      — z, u, v, hs, hn, e, t: imzoli havola bo'yicha rasm

Faqat natijaning egasi (MocSeat.tg_id) va faqat attestatsiya bo'lmagan imtihon. Rasmda o'rin va qatnashchilar soni yo'q.
"""
from __future__ import annotations

import asyncio

from aiohttp import web
from aiogram.types import BufferedInputFile
from sqlalchemy import select

from app import online_api as OA
from app.config import settings
from app.db.models import Moc, MocSeat, Setting
from app.logic import goal as G
from app.logic import story as ST


async def _data(s, tg: int, zid: int, v: str, hs: int, hn: int, bot):
    """(rasm ma'lumoti, o'sish ochiqmi) yoki (None, xato matni, status)."""
    from app.bot.cabinet import _uname
    z = await s.get(MocSeat, zid)
    if not z or not z.tg_id or z.tg_id != tg:
        return None, "Bu natija sizga tegishli emas", 403
    moc = await s.get(Moc, z.moc_id)
    if not moc or moc.status != "yakun" or not z.result:
        return None, "Natija hali e'lon qilinmagan", 425
    if (moc.meta or {}).get("attest"):
        return None, "Attestatsiya natijasi ulashilmaydi", 403
    rows = (await s.execute(select(MocSeat, Moc).join(Moc, Moc.id == MocSeat.moc_id)
                            .where(MocSeat.tg_id == tg, Moc.status == "yakun")
                            .order_by(Moc.date, MocSeat.id))).all()
    totals = [float((x.result or {}).get("total", 0)) for x, m in rows
              if x.result and m.kind != "olimp" and not (m.meta or {}).get("attest")]
    gr = ST.growth(totals)
    if v == "growth" and not gr:
        return None, "O'sish kartasi ikkinchi natijadan keyin ochiladi", 409
    res = z.result
    total, level = float(res.get("total", 0)), res.get("level") or ""
    grow = await s.get(Setting, f"goal:{tg}")
    sub = await s.get(Setting, "subjects_active")
    goal = G.clean_goal((grow.value if grow else None) or {}, G.with_way(G.active_subjects(sub.value if sub else None), await s.get(Setting, f"lrn:{tg}")), False)
    names = G.level_names()
    if goal and goal["exam"] == "milliy":
        gl = goal["level"]
    else:                                              # maqsad yo'q: joriy darajadan bir pog'ona yuqori
        cur = names.index(level) if level in names else -1
        gl = names[min(cur + 1, len(names) - 1)]
    uname = await _uname(bot)
    d = {"name": "Qatnashchi" if hn else (z.name or "Qatnashchi"), "title": moc.title, "date": f"{moc.date:%d.%m.%Y}",
         "level": level, "total": None if hs else total, "path": G.path(total, gl), "growth": gr,
         "bot": uname, "url": f"https://t.me/{uname}?start=i{tg}" if uname else "https://t.me"}
    return d, bool(gr), 200


def _flags(d) -> tuple[str, int, int]:
    v = d.get("v") if d.get("v") in ST.VARIANTS else "result"
    return v, int(bool(d.get("hs"))), int(bool(d.get("hn")))


async def link(req: web.Request) -> web.Response:
    d, tg = await OA._cab_user(req)
    if not tg:
        return OA._err("Telegram orqali oching", 403)
    try:
        zid = int(d.get("z"))
    except (TypeError, ValueError):
        return OA._err("Natija topilmadi", 404)
    v, hs, hn = _flags(d)
    async with OA.Session() as s:
        data, can_growth, st = await _data(s, tg, zid, v, hs, hn, req.app["bot"])
    if not data:
        return OA._err(can_growth, st)
    url = ""
    if settings.print_host:
        sg = ST.sign(tg, zid, v, hs, hn)
        url = (f"https://{settings.print_host}/o/story.png?z={zid}&u={tg}&v={v}&hs={hs}&hn={hn}&e={sg['e']}&t={sg['t']}")
    return web.json_response({"ok": True, "url": url, "growth": can_growth})


async def image(req: web.Request) -> web.Response:
    q = req.query
    try:
        zid, tg, hs, hn = int(q.get("z")), int(q.get("u")), int(q.get("hs", "0")), int(q.get("hn", "0"))
    except (TypeError, ValueError):
        return OA._err("So'rov noto'g'ri", 400)
    v = q.get("v", "")
    if not ST.verify(tg, zid, v, hs, hn, q.get("e"), q.get("t")):
        return OA._err("Havola eskirgan yoki noto'g'ri", 403)
    async with OA.Session() as s:
        data, _, st = await _data(s, tg, zid, v, hs, hn, req.app["bot"])
    if not data:
        return OA._err(_, st)
    png = await asyncio.to_thread(ST.render, v, data)
    return web.Response(body=png, content_type="image/png", headers={"Cache-Control": "private, no-store"})


async def send(req: web.Request) -> web.Response:
    d, tg = await OA._cab_user(req)
    if not tg:
        return OA._err("Telegram orqali oching", 403)
    try:
        zid = int(d.get("z"))
    except (TypeError, ValueError):
        return OA._err("Natija topilmadi", 404)
    v, hs, hn = _flags(d)
    async with OA.Session() as s:
        data, msg, st = await _data(s, tg, zid, v, hs, hn, req.app["bot"])
    if not data:
        return OA._err(msg, st)
    png = await asyncio.to_thread(ST.render, v, data)
    try:
        await req.app["bot"].send_photo(tg, BufferedInputFile(png, "elnur_story.png"),
                                        caption="📤 Story uchun rasm tayyor. Saqlab, Telegram yoki Instagram storyga joylang.")
    except Exception:
        return OA._err("Rasmni yuborib bo'lmadi. Botni ishga tushirib (/start), qayta urinib ko'ring", 409)
    return web.json_response({"ok": True})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/story/link", link)
    app.router.add_post("/o/api/story/send", send)
    app.router.add_get("/o/story.png", image)
