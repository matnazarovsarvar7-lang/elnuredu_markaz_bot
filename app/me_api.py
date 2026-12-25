"""Qatnashchi «Ma'lumotlarim»: nima saqlanayotganini ko'rish, ismni to'g'rilash, hammasini o'chirish (Profil ekrani).

POST /o/api/me/data  — {init}: ism, telefonning oxirgi 4 raqami, rozilik sanasi, nechta yozuv saqlangan
POST /o/api/me/name  — {init, name}: ismni o'zgartirish (`onboard.clean_name`)
POST /o/api/me/erase — {init, confirm:true}: botdagi /ochir bilan bir xil (`onboard.erase`); rasmiy natijalar markazda qoladi
Faqat shu odamning o'zi o'z ma'lumotini ko'radi.
"""
from __future__ import annotations

import copy

from aiohttp import web
from sqlalchemy import func, select

from app import online_api as OA
from app.db.models import Setting
from app.logic import onboard as OB
from app.logic import terms as T


async def _me(req: web.Request):
    d, tg = await OA._cab_user(req)
    if not tg:
        return d, 0, OA._err("Telegram orqali oching", 403)
    return d, tg, None


async def data(req: web.Request) -> web.Response:
    d, tg, err = await _me(req)
    if err is not None:
        return err
    async with OA.Session() as s:
        row = await s.get(Setting, OB.key(tg))
        v = (row.value if row else None) or {}
        ag = await T.get(s, tg)
        goal = bool(await s.get(Setting, f"goal:{tg}"))
        photo = bool(await s.get(Setting, f"cphoto:{tg}"))
        prac = (await s.execute(select(func.count()).select_from(Setting).where(
            Setting.key.like(f"prac:{tg}:%")))).scalar() or 0
    phone = str(v.get("phone") or "")
    return web.json_response({
        "ok": True, "name": v.get("name") or "", "phone_tail": phone[-4:] if phone else "",
        "consent": str((ag or v).get("at" if ag else "consent_at") or "")[:10], "has_profile": bool(v),
        "goal": goal, "photo": photo, "practice": prac},
        headers={"Cache-Control": "no-store"})


async def rename(req: web.Request) -> web.Response:
    d, tg, err = await _me(req)
    if err is not None:
        return err
    name = OB.clean_name(str(d.get("name") or ""))
    if not name:
        return OA._err("Ism va familiyani to'liq yozing (kamida 2 so'z, harflar bilan)", 400)
    async with OA.Session() as s:
        row = await s.get(Setting, OB.key(tg))
        if not row:
            return OA._err("Profil topilmadi", 404)
        v = copy.deepcopy(row.value or {})
        v["name"] = name
        row.value = v
        await s.commit()
    return web.json_response({"ok": True, "name": name})


async def erase(req: web.Request) -> web.Response:
    d, tg, err = await _me(req)
    if err is not None:
        return err
    if d.get("confirm") is not True:
        return OA._err("Tasdiqlang", 400)
    async with OA.Session() as s:
        n = await OB.erase(s, tg)
        await s.commit()
    return web.json_response({"ok": True, "deleted": n})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/me/data", data)
    app.router.add_post("/o/api/me/name", rename)
    app.router.add_post("/o/api/me/erase", erase)
