"""Rahbar tasdiqlari Mini App ichida: to'lovlarni ko'rish (chek rasmi bilan), tasdiqlash yoki rad etish.

POST /o/api/boss/pending — {init}: kutilayotgan to'lovlar (faqat rahbar)
POST /o/api/boss/decide  — {init, p, ok}: bot tugmasi bilan bir xil mantiq (`payments.decide_payment`)
GET  /o/api/boss/receipt — p, u, e, t: imzoli (10 daqiqa) chek rasmi

Qarorni faqat rahbar qabul qiladi; takroriy bosish «allaqachon ko'rib chiqilgan» deb qaytariladi.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import time

from aiohttp import web

from app import online_api as OA
from app import services as S
from app.config import settings

TTL = 600


def _sig(tg: int, pid: int, exp: int) -> str:
    return hmac.new((settings.bot_token or "x").encode(), f"rcpt:{tg}:{pid}:{exp}".encode(), hashlib.sha256).hexdigest()[:24]


def receipt_url(tg: int, pid: int, now: float | None = None) -> str:
    if not settings.print_host:
        return ""
    exp = int((now or time.time()) + TTL)
    return f"https://{settings.print_host}/o/api/boss/receipt?p={pid}&u={tg}&e={exp}&t={_sig(tg, pid, exp)}"


async def _boss(req: web.Request):
    d, tg = await OA._cab_user(req)
    if not tg:
        return d, 0, OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
    if not (who.staff and "rahbar" in who.staff.role_list()):
        return d, 0, OA._err("Faqat rahbar", 403)
    return d, tg, None


async def pending(req: web.Request) -> web.Response:
    from app.bot.payments import _batch_view
    d, tg, err = await _boss(req)
    if err is not None:
        return err
    out, seen = [], set()
    async with OA.Session() as s:
        for p in await S.pending_payments(s):
            key = p.batch or p.id
            if key in seen:
                continue
            seen.add(key)
            name, pays, items, _ = await _batch_view(s, p)
            head = next((x for x in pays if x.receipt_file_id), pays[0])
            shared = ""
            if head.receipt_hash:
                uses = await S.receipt_uses(s, head.receipt_hash)
                if len(uses) > 1:
                    shared = "Bitta chek: " + ", ".join(f"{n} {S.fmt_som(a)}" for _, n, a in uses)
            out.append({"p": p.id, "name": name, "total": sum(x.amount for x in pays), "method": p.method,
                        "month": p.month, "date": f"{head.paid_date:%d.%m.%Y}",
                        "items": [{"g": g, "a": a} for g, a in items], "shared": shared,
                        "receipt": receipt_url(tg, head.id) if head.receipt_file_id else ""})
    return web.json_response({"ok": True, "items": out}, headers={"Cache-Control": "no-store"})


async def decide(req: web.Request) -> web.Response:
    from app.bot.payments import decide_payment
    d, tg, err = await _boss(req)
    if err is not None:
        return err
    try:
        pid = int(d.get("p"))
    except (TypeError, ValueError):
        return OA._err("To'lov topilmadi", 404)
    r = await decide_payment(req.app["bot"], tg, pid, bool(d.get("ok")))
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "approved": bool(r["ok"])})


async def receipt(req: web.Request) -> web.Response:
    from app.db.models import Payment
    q = req.query
    try:
        pid, tg, exp = int(q.get("p")), int(q.get("u")), int(q.get("e"))
    except (TypeError, ValueError):
        return OA._err("So'rov noto'g'ri", 400)
    if exp < time.time() or not hmac.compare_digest(_sig(tg, pid, exp), q.get("t", "")):
        return OA._err("Havola eskirgan", 403)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
        pay = await s.get(Payment, pid)
    if not (who.staff and "rahbar" in who.staff.role_list()) or not pay or not pay.receipt_file_id:
        return OA._err("Topilmadi", 404)
    buf = io.BytesIO()
    try:
        await req.app["bot"].download(pay.receipt_file_id, destination=buf)
    except Exception:
        return OA._err("Chekni olib bo'lmadi", 502)
    data = buf.getvalue()
    ctype = "application/pdf" if data[:4] == b"%PDF" else "image/jpeg"
    return web.Response(body=data, content_type=ctype, headers={"Cache-Control": "private, no-store"})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/boss/pending", pending)
    app.router.add_post("/o/api/boss/decide", decide)
    app.router.add_get("/o/api/boss/receipt", receipt)
