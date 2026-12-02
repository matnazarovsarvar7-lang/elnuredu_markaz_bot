"""Online guruh testi: ota-ona / o'quvchi Mini App API (family.html «Testlar»).

POST /o/api/fam/ot/list    — {}: farzand(lar)ning onlayn testlari
POST /o/api/fam/ot/start   — {pid}: boshlash yoki davom ettirish → savollar (kalitsiz), saqlangan javoblar, qolgan soniya
POST /o/api/fam/ot/save    — {pid, a}: javoblar (A/B/C/D/-) — har belgilashda
POST /o/api/fam/ot/submit  — {pid, a}: topshirish (bir marta)
POST /o/api/fam/ot/result  — {pid}: ball; test yopilgach — savollar tahlili

Xodim tomoni (tests_api): onlayn ochish / holat / yopish / urinishni qayta ochish.
"""
from __future__ import annotations

from aiohttp import web

from app import online_api as OA
from app import test_online as TO
from app.family_api import _family


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _res(r: dict) -> web.Response:
    if r.get("err"):
        return web.json_response({"ok": False, "error": r["err"], "over": bool(r.get("over"))}, status=409)
    return web.json_response(r, headers={"Cache-Control": "no-store"})


async def ot_list(req: web.Request) -> web.Response:
    d, tg, par, kids, err = await _family(req)
    if err is not None:
        return err
    async with OA.Session() as s:
        items = await TO.my_tests(s, tg)
    return web.json_response({"ok": True, "items": items}, headers={"Cache-Control": "no-store"})


async def _call(req: web.Request, fn, *keys):
    d, tg, par, kids, err = await _family(req)
    if err is not None:
        return err
    pid = _int(d.get("pid"))
    if not pid:
        return OA._err("Test topilmadi", 404)
    return _res(await fn(tg, pid, *[str(d.get(k) or "") for k in keys]))


async def ot_start(req: web.Request) -> web.Response:
    return await _call(req, lambda tg, pid: TO.begin(tg, pid))


async def ot_save(req: web.Request) -> web.Response:
    return await _call(req, TO.save, "a")


async def ot_submit(req: web.Request) -> web.Response:
    return await _call(req, TO.submit, "a")


async def ot_result(req: web.Request) -> web.Response:
    return await _call(req, lambda tg, pid: TO.result_view(tg, pid))


def add_routes(app: web.Application) -> None:
    for path, fn in (("list", ot_list), ("start", ot_start), ("save", ot_save), ("submit", ot_submit), ("result", ot_result)):
        app.router.add_post(f"/o/api/fam/ot/{path}", fn)
