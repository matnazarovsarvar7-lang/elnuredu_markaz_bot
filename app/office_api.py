"""Admin va rahbar: yangi arizalar (qiziquvchilar) Mini App ichida.

POST /o/api/off/leads — {init}: ochiq arizalar (yangi, bog'lanildi) + shu oy statistikasi
POST /o/api/off/lead  — {init, id, st}: `leads.set_lead_status` (botdagi tugmalar bilan bir xil)

Telefon faqat admin/rahbarga, bosilsa qo'ng'iroq qilinadigan havola sifatida ko'rinadi.
"""
from __future__ import annotations

from aiohttp import web
from sqlalchemy import func, select

from app import family_api as F
from app import online_api as OA
from app import services as S
from app.db.models import Lead
from app.staff_api import role_of

OPEN = ("yangi", "boglanildi")


async def _office(req: web.Request):
    d, tg = await OA._cab_user(req)
    if not tg:
        return d, 0, OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
    if not who.staff or role_of(who.staff) not in ("admin", "rahbar"):
        return d, 0, OA._err("Bu bo'lim admin va rahbar uchun", 403)
    return d, tg, None


async def leads(req: web.Request) -> web.Response:
    d, tg, err = await _office(req)
    if err is not None:
        return err
    first = F._today().replace(day=1)
    async with OA.Session() as s:
        rows = (await s.execute(select(Lead).where(Lead.status.in_(OPEN)).order_by(Lead.created_at))).scalars().all()
        total = (await s.execute(select(func.count(Lead.id)).where(Lead.created_at >= first))).scalar() or 0
        conv = (await s.execute(select(func.count(Lead.id)).where(Lead.created_at >= first,
                                                                   Lead.status == "oquvchi"))).scalar() or 0
        items = [{"id": x.id, "name": x.child_name, "subject": x.subject or "", "phone": x.phone or "",
                  "st": x.status, "date": f"{x.created_at:%d.%m}" if x.created_at else ""} for x in rows]
    return web.json_response({"ok": True, "items": items, "month_total": total, "month_conv": conv},
                             headers={"Cache-Control": "no-store"})


async def lead(req: web.Request) -> web.Response:
    from app.bot.leads import set_lead_status
    d, tg, err = await _office(req)
    if err is not None:
        return err
    try:
        lid = int(d.get("id"))
    except (TypeError, ValueError):
        return OA._err("Ariza topilmadi", 404)
    r = await set_lead_status(tg, lid, str(d.get("st") or ""))
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/off/leads", leads)
    app.router.add_post("/o/api/off/lead", lead)
