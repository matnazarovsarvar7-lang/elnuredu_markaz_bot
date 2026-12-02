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


def _lv(req_json) -> int:
    return max(0, min(_int((req_json or {}).get("lv")) or 0, 999))


async def ot_save(req: web.Request) -> web.Response:
    return await _lv_call(req, TO.save)


async def ot_submit(req: web.Request) -> web.Response:
    return await _lv_call(req, TO.submit)


async def _lv_call(req: web.Request, fn) -> web.Response:
    d, tg, par, kids, err = await _family(req)
    if err is not None:
        return err
    pid = _int(d.get("pid"))
    if not pid:
        return OA._err("Test topilmadi", 404)
    return _res(await fn(tg, pid, str(d.get("a") or ""), _lv(d)))


async def ot_profile(req: web.Request) -> web.Response:
    """{kid}: o'quvchining barcha testlari bo'yicha kuchli va zaif mavzulari."""
    d, tg, par, kids, err = await _family(req)
    if err is not None:
        return err
    sid = _int(d.get("kid"))
    async with OA.Session() as s:
        r = await TO.kid_profile(s, tg, sid or 0)
    return _res(r)


async def wall(req: web.Request) -> web.Response:
    """Yutuqlar devori (ota-ona/o'quvchi): tasdiqlangan yutuqlar; ismlar «Familiya I.» ko'rinishida."""
    from app import services as S
    from app.logic.achv_card import KIND_NAME, LEVEL_ORDER
    d, tg, par, kids, err = await _family(req)
    if err is not None:
        return err
    async with OA.Session() as s:
        wins = await S.achievement_wins(s, str(d.get("year") or "") or None)
        years = sorted({w["year"] for w in await S.achievement_wins(s) if w["year"]}, reverse=True)

    def short(n: str) -> str:
        a = (n or "").split()
        return f"{a[0]} {a[1][0]}." if len(a) > 1 else (a[0] if a else "")
    def lv(w):
        return LEVEL_ORDER.index(w["word"]) if w["kind"] == "sertifikat" and w["word"] in LEVEL_ORDER else 9
    wins.sort(key=lambda w: (list(KIND_NAME).index(w["kind"]) if w["kind"] in KIND_NAME else 9, lv(w), w["name"]))
    return web.json_response({"ok": True, "years": years, "kinds": KIND_NAME, "items": [
        {"name": short(w["name"]), "group": w["group"], "kind": w["kind"], "word": w["word"], "detail": w["detail"],
         "year": w["year"]} for w in wins]}, headers={"Cache-Control": "no-store"})


async def ot_result(req: web.Request) -> web.Response:
    return await _call(req, lambda tg, pid: TO.result_view(tg, pid))


def add_routes(app: web.Application) -> None:
    for path, fn in (("list", ot_list), ("start", ot_start), ("save", ot_save), ("submit", ot_submit), ("result", ot_result), ("profile", ot_profile)):
        app.router.add_post(f"/o/api/fam/ot/{path}", fn)
    app.router.add_post("/o/api/fam/wall", wall)
