"""Xodimning o'z oyligi Mini App'da: olgan avanslari, oy yopilgach oylik hisobi, avans va oylik so'rash.

Kunlik ishlab topilgan summa KO'RSATILMAYDI (faqat so'rov paytida limit ko'rinadi). Hammasi botdagi xizmatlar bilan bir xil:
`salary.pay_view`, `request_advance`, `request_salary`, `confirm_received`.

POST /o/api/me/pay          — {init}: avanslar, oxirgi yopilgan oy hisobi
POST /o/api/me/pay/start    — {init}: avans so'rash oynasi (limit yoki sababi)
POST /o/api/me/pay/avans    — {init, amount}
POST /o/api/me/pay/salary   — {init}: yopilgan oy oyligini so'rash
POST /o/api/me/pay/got      — {init, id}: «Oldim»
"""
from __future__ import annotations

from aiohttp import web

from app import online_api as OA
from app import payroll as PR
from app import services as S
from app.bot import salary as SAL


async def _staff(req: web.Request):
    d, tg = await OA._cab_user(req)
    if not tg:
        return d, 0, None, OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
    st = who.staff
    if not st or PR.has_role(st, "rahbar"):
        return d, 0, None, OA._err("Bu bo'lim xodimlar uchun", 403)
    return d, tg, st.id, None


async def view(req: web.Request) -> web.Response:
    d, tg, sid, err = await _staff(req)
    if err is not None:
        return err
    from app.db.models import Staff
    async with OA.Session() as s:
        st = await s.get(Staff, sid)
        v = await SAL.pay_view(s, st, SAL.now())
    return web.json_response({"ok": True, **v}, headers={"Cache-Control": "no-store"})


async def start(req: web.Request) -> web.Response:
    d, tg, sid, err = await _staff(req)
    if err is not None:
        return err
    from app.db.models import Staff
    async with OA.Session() as s:
        st = await s.get(Staff, sid)
        _, _, can = await PR.avans_info(s, st, SAL.now())
        why = "" if can else await PR.avans_reason(s, st, SAL.now())
    return web.json_response({"ok": True, "can": can, "why": why}, headers={"Cache-Control": "no-store"})


async def avans(req: web.Request) -> web.Response:
    d, tg, sid, err = await _staff(req)
    if err is not None:
        return err
    try:
        amount = int(d.get("amount"))
    except (TypeError, ValueError):
        return OA._err("Summani yozing", 400)
    r = await SAL.request_advance(req.app["bot"], tg, amount)
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "id": r["id"]})


async def salary(req: web.Request) -> web.Response:
    d, tg, sid, err = await _staff(req)
    if err is not None:
        return err
    r = await SAL.request_salary(req.app["bot"], tg)
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "month": r["month"], "amount": r["amount"]})


async def got(req: web.Request) -> web.Response:
    d, tg, sid, err = await _staff(req)
    if err is not None:
        return err
    try:
        pid = int(d.get("id"))
    except (TypeError, ValueError):
        return OA._err("Topilmadi", 404)
    r = await SAL.confirm_received(tg, pid)
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/me/pay", view)
    app.router.add_post("/o/api/me/pay/start", start)
    app.router.add_post("/o/api/me/pay/avans", avans)
    app.router.add_post("/o/api/me/pay/salary", salary)
    app.router.add_post("/o/api/me/pay/got", got)
