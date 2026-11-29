"""Natijani ota-onaga yuborish (8-bosqich). Shaxsiy ma'lumot xavfsizligi birinchi o'rinda.

POST /o/api/pshare/new    — {init, z, hn}: natija egasi 7 kunlik havola yaratadi (ulashishni o'zi bosadi)
POST /o/api/pshare/list   — {init}: o'zining faol havolalari
POST /o/api/pshare/revoke — {init, i}: havolani darhol bekor qiladi
GET  /o/p/{id}            — ota-ona sahifasi (Telegram shart emas), GET /o/api/pview?i=<id> — ma'lumot

Ota-onaga: ism (yashirish mumkin), imtihon, ball, daraja, bo'limlar %, eng ko'p xato mavzu nomlari.
KO'RINMAYDI: o'rin, qatnashchilar soni, boshqa odamlar, telefon, Telegram ID.
Havola tasodifiy (16 bayt), muddati 7 kun, egasi bekor qila oladi, attestatsiya ulashilmaydi.
"""
from __future__ import annotations

import copy
import re
import secrets
from datetime import datetime, timedelta
from pathlib import Path

from aiohttp import web

from app import online_api as OA
from app.config import settings
from app.db.models import Moc, MocSeat, Setting
from app.logic import result_view as RV

PAGE = Path(__file__).parent / "web" / "parent.html"
TTL_DAYS = 7
MAX_ACTIVE = 5
_ID = re.compile(r"^[0-9a-f]{32}$")


def _lk(i: str) -> str:
    return f"pl:{i}"


def _ik(tg: int) -> str:
    return f"pls:{tg}"


async def _active(s, tg: int) -> list[dict]:
    """Egasining faol havolalari (muddati o'tgan va bekor qilinganlari tozalanadi)."""
    row = await s.get(Setting, _ik(tg))
    ids = list((row.value or {}).get("ids", [])) if row else []
    out, keep = [], []
    now = datetime.now()
    for i in ids:
        lr = await s.get(Setting, _lk(i))
        v = lr.value if lr else None
        if not isinstance(v, dict) or v.get("rev") or datetime.fromisoformat(v["exp"]) < now:
            if lr:
                await s.delete(lr)
            continue
        keep.append(i)
        out.append({"i": i, "z": v["z"], "exp": v["exp"]})
    if keep != ids and row:
        row.value = {"ids": keep}
    return out


async def create(s, tg: int, zid: int, hide_name: bool) -> tuple[str | None, str, int]:
    """(id, xato matni, status)."""
    z = await s.get(MocSeat, zid)
    if not z or not z.tg_id or z.tg_id != tg:
        return None, "Bu natija sizga tegishli emas", 403
    moc = await s.get(Moc, z.moc_id)
    if not moc or moc.status != "yakun" or not z.result:
        return None, "Natija hali e'lon qilinmagan", 425
    if (moc.meta or {}).get("attest"):
        return None, "Attestatsiya natijasi ulashilmaydi", 403
    if len(await _active(s, tg)) >= MAX_ACTIVE:
        return None, f"Bir vaqtda {MAX_ACTIVE} tadan ortiq faol havola bo'lmaydi — eskisini bekor qiling", 409
    i = secrets.token_hex(16)
    s.add(Setting(key=_lk(i), value={"tg": tg, "z": zid, "hn": bool(hide_name),
                                      "exp": (datetime.now() + timedelta(days=TTL_DAYS)).isoformat(timespec="seconds"),
                                      "rev": False}))
    row = await s.get(Setting, _ik(tg))
    ids = copy.deepcopy((row.value or {}).get("ids", [])) if row else []
    ids.append(i)
    if row:
        row.value = {"ids": ids}
    else:
        s.add(Setting(key=_ik(tg), value={"ids": ids}))
    return i, "", 200


async def view_data(s, i: str) -> dict | None:
    """Ota-ona sahifasi uchun eng kam ma'lumot. Yaroqsiz/eskirgan/bekor qilingan — None."""
    if not _ID.match(i or ""):
        return None
    lr = await s.get(Setting, _lk(i))
    v = lr.value if lr else None
    if not isinstance(v, dict) or v.get("rev") or datetime.fromisoformat(v["exp"]) < datetime.now():
        return None
    z = await s.get(MocSeat, v["z"])
    if not z or z.tg_id != v["tg"] or not z.result:                 # egasi o'zgargan bo'lsa ham ochilmaydi
        return None
    moc = await s.get(Moc, z.moc_id)
    if not moc or (moc.meta or {}).get("attest"):
        return None
    res = z.result
    weak, _ = RV.weak_topics(res)
    return {"name": "" if v.get("hn") else (z.name or ""), "title": moc.title, "date": f"{moc.date:%d.%m.%Y}",
            "total": res.get("total", 0), "total_max": res.get("total_max", 0), "level": res.get("level") or "",
            "sections": [{"name": x["name"], "pct": round(100 * (x.get("raw") or 0) / x["raw_max"])}
                         for x in res.get("sections", []) if x.get("raw_max")],
            "weak": [w["name"] for w in weak], "until": f"{datetime.fromisoformat(v['exp']):%d.%m.%Y}"}


def link_url(i: str) -> str:
    return f"https://{settings.print_host}/o/p/{i}" if settings.print_host else ""


async def new(req: web.Request) -> web.Response:
    d, tg = await OA._cab_user(req)
    if not tg:
        return OA._err("Telegram orqali oching", 403)
    if not settings.print_host:
        return OA._err("Havola hozircha mavjud emas", 503)
    try:
        zid = int(d.get("z"))
    except (TypeError, ValueError):
        return OA._err("Natija topilmadi", 404)
    async with OA.Session() as s:
        i, msg, st = await create(s, tg, zid, bool(d.get("hn")))
        if not i:
            return OA._err(msg, st)
        await s.commit()
    return web.json_response({"ok": True, "i": i, "url": link_url(i), "days": TTL_DAYS})


async def lst(req: web.Request) -> web.Response:
    _, tg = await OA._cab_user(req)
    if not tg:
        return OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        items = await _active(s, tg)
        await s.commit()
    return web.json_response({"ok": True, "items": [{**x, "exp": f"{datetime.fromisoformat(x['exp']):%d.%m.%Y}"} for x in items]})


async def revoke(req: web.Request) -> web.Response:
    d, tg = await OA._cab_user(req)
    if not tg:
        return OA._err("Telegram orqali oching", 403)
    i = str(d.get("i", ""))
    async with OA.Session() as s:
        lr = await s.get(Setting, _lk(i)) if _ID.match(i) else None
        if not lr or (lr.value or {}).get("tg") != tg:               # boshqa odamning havolasiga tegib bo'lmaydi
            return OA._err("Havola topilmadi", 404)
        lr.value = {**lr.value, "rev": True}
        await s.commit()
    return web.json_response({"ok": True})


async def page(req: web.Request) -> web.Response:
    return web.Response(text=PAGE.read_text(encoding="utf-8"), content_type="text/html",
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                 "X-Robots-Tag": "noindex, nofollow"})


async def view(req: web.Request) -> web.Response:
    async with OA.Session() as s:
        data = await view_data(s, req.query.get("i", ""))
    if not data:
        return OA._err("Havola eskirgan yoki bekor qilingan", 404)
    return web.json_response({"ok": True, **data}, headers={"Cache-Control": "no-store"})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/pshare/new", new)
    app.router.add_post("/o/api/pshare/list", lst)
    app.router.add_post("/o/api/pshare/revoke", revoke)
    app.router.add_get("/o/p/{i}", page)
    app.router.add_get("/o/api/pview", view)
