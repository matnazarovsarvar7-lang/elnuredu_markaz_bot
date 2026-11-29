"""Mashq arxivi API (kabinet 3-bosqich): yakunlangan imtihonni qayta ishlash.

POST /o/api/arxiv         — {init}: mashq uchun ochiq imtihonlar ro'yxati
POST /o/api/prac/start    — {init, m, mode}: urinishni boshlash yoki davom ettirish (mode: real | learn)
POST /o/api/prac/save     — {init, m, mode, a?, f?}: javoblar (real) va belgilar (ikkalasi)
POST /o/api/prac/check    — {init, m, q, v}: o'rganish rejimi — bitta savol javobini tekshirish
POST /o/api/prac/submit   — {init, m, mode}: yakunlash va natija
POST /o/api/prac/reset    — {init, m}: o'rganish urinishini boshidan boshlash
GET  /o/api/ppage?m&u&t&p — savol sahifasi (imzoli token)
GET  /o/api/psol?m&u&t&p  — ustoz yechimlari sahifasi (imzoli token)

Ochiq: yakunlangan online imtihon, kaliti va savol sahifalari bor, va (qatnashchi o'zi yozilgan YOKI imtihon bepul).
Mashq holati Setting (prac:<tg>:<imtihon>) da: {"real": {...}, "learn": {...}}. Kalit sahifaga oldindan berilmaydi:
o'rganishda har savoldan keyin faqat shu savol, haqiqiy sharoitda faqat yakundan keyin.
"""
from __future__ import annotations

import copy

from aiohttp import web
from sqlalchemy import select

from app import online_api as OA
from app.db.models import Moc, MocSeat, Setting
from app.logic import moc as M
from app.logic import practice as PR


async def _load(s, tg: int, mid: int):
    """(moc, o'rin|None, spec, kalit) yoki None — mashq uchun ochiq bo'lmasa."""
    from app.bot import online as O
    moc = await s.get(Moc, mid)
    if not moc or moc.status != "yakun" or not O.is_online(moc):
        return None
    b = (moc.booklets or {}).get("A") or {}
    key = (moc.keys or {}).get("A") or ""
    if not b.get("pages") or not key:
        return None
    z = (await s.execute(select(MocSeat).where(MocSeat.moc_id == mid, MocSeat.tg_id == tg))).scalars().first()
    if not z and moc.price:
        return None
    sp = M.parse_spec(moc.spec)
    if not sp.n_test:
        return None
    return moc, z, sp, key


async def _state(s, tg: int, mid: int):
    row = await s.get(Setting, PR.state_key(tg, mid))
    return row, copy.deepcopy(row.value) if row else {}


async def _put(s, row, tg: int, mid: int, st: dict) -> None:
    if row:
        row.value = st
    else:
        s.add(Setting(key=PR.state_key(tg, mid), value=st))
    await s.commit()


async def _auth(req: web.Request):
    d, tg = await OA._cab_user(req)
    if not tg:
        return d, 0, OA._err("Telegram orqali oching", 403)
    try:
        d["m"] = int(d.get("m"))
    except (TypeError, ValueError):
        return d, tg, OA._err("Imtihon topilmadi", 404)
    return d, tg, None


async def _present(s, moc, exclude_id: int | None, key: str, sp):
    """Boshqa qatnashchilarning test qismi bo'yicha to'g'ri javoblar soni va foizlari."""
    seats = (await s.execute(select(MocSeat).where(MocSeat.moc_id == moc.id, MocSeat.result.is_not(None),
                                                   MocSeat.absent.is_(False)))).scalars().all()
    oks, pcts = [], []
    for x in seats:
        if not x.answers or x.id == exclude_id:
            continue
        sc = PR.score(sp, (moc.keys or {}).get(x.variant or "A") or key, x.answers)
        oks.append(sc["ok"])
        pcts.append(sc["pct"])
    return oks, pcts


async def _finish(s, tg: int, moc, z, sp, key: str, cur: dict) -> dict:
    from app.bot import online as O
    res = PR.score(sp, key, cur.get("a", ""))
    oks = [] if (moc.meta or {}).get("attest") else (await _present(s, moc, z.id if z else None, key, sp))[0]
    res["place"] = PR.virtual_place(res["ok"], oks)
    sol = (moc.meta or {}).get("sol") or {}
    res["sol"] = {"pages": int(sol.get("pages") or 0), "video": sol.get("video") or ""}
    cur["done"] = O.now().isoformat()
    cur["res"] = res
    return res


def _remain(moc, cur: dict) -> int:
    from datetime import datetime
    from app.bot import online as O
    minutes = O.times(moc)[2]
    left = minutes * 60 - (O.now() - datetime.fromisoformat(cur["started"])).total_seconds()
    return int(left)


# ======================= ro'yxat =======================
async def arxiv(req: web.Request) -> web.Response:
    from app.bot import online as O
    d, tg = await OA._cab_user(req)
    if not tg:
        return OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        if not await OA._gate(s, tg, await OA._my_rows(s, tg)):
            return OA._err("Avval botda /start bosib, tanishuvdan o'ting", 403)
        mocs = (await s.execute(select(Moc).where(Moc.status == "yakun")
                                .order_by(Moc.date.desc(), Moc.id.desc()).limit(80))).scalars().all()
        mine = {z.moc_id: z for z in (await s.execute(select(MocSeat).where(MocSeat.tg_id == tg))).scalars()}
        cand = []
        for m in mocs:
            if not O.is_online(m):
                continue
            key = (m.keys or {}).get("A") or ""
            if not ((m.booklets or {}).get("A") or {}).get("pages") or not key:
                continue
            if m.id not in mine and m.price:
                continue
            sp = M.parse_spec(m.spec)
            if sp.n_test:
                cand.append((m, sp, key))
        states = {r.key: r.value for r in (await s.execute(
            select(Setting).where(Setting.key.like(f"prac:{tg}:%")))).scalars()}
        items = []
        for m, sp, key in cand:
            priv = bool((m.meta or {}).get("attest"))               # attestatsiyada ommaviy reyting yo'q
            oks, pcts = ([], []) if priv else await _present(s, m, None, key, sp)
            z = mine.get(m.id)
            st = states.get(PR.state_key(tg, m.id)) or {}
            avg = round(sum(pcts) / len(pcts)) if pcts else None
            tots = [x for x in [(z.result or {}).get("total")] if z and z.result]
            minutes = O.times(m)[2]

            def stat(mode):
                c = st.get(mode)
                return None if not c else ("done" if c.get("done") else "going")
            items.append({
                "m": m.id, "title": m.title, "date": f"{m.date:%d.%m.%Y}", "n_q": sp.n_questions, "n_test": sp.n_test,
                "minutes": minutes, "diff": PR.difficulty(avg), "crowd": len(oks), "avg": avg, "private": priv,
                "mine": {"total": tots[0], "level": (z.result or {}).get("level") or ""} if tots else None,
                "real": stat("real"), "learn": stat("learn"),
                "learn_pct": ((st.get("learn") or {}).get("res") or {}).get("pct"),
                "real_pct": ((st.get("real") or {}).get("res") or {}).get("pct"),
                "place_ok": len(oks) >= PR.MIN_PLACE})
    return web.json_response({"ok": True, "items": items})


# ======================= urinish =======================
async def start(req: web.Request) -> web.Response:
    from app.bot import online as O
    d, tg, err = await _auth(req)
    if err is not None:
        return err
    mode, mid = d.get("mode"), d["m"]
    if mode not in PR.MODES:
        return OA._err("Rejim noto'g'ri", 400)
    async with OA.Session() as s:
        ctx = await _load(s, tg, mid)
        if not ctx:
            return OA._err("Bu imtihon mashq uchun ochiq emas", 404)
        moc, z, sp, key = ctx
        row, st = await _state(s, tg, mid)
        cur = st.get(mode)
        n = sp.n_questions
        if cur and cur.get("done"):
            return web.json_response({"ok": True, "done": True, "result": cur["res"], "mode": mode, "title": moc.title})
        if not cur:
            cur = {"a": "-" * n, "f": []}
            if mode == "real":
                cur["started"] = O.now().isoformat()
        remain = None
        if mode == "real":
            remain = _remain(moc, cur)
            if remain <= 0:                                  # vaqt tugagan — avtomatik topshiriladi
                res = await _finish(s, tg, moc, z, sp, key, cur)
                st[mode] = cur
                await _put(s, row, tg, mid, st)
                return web.json_response({"ok": True, "done": True, "result": res, "mode": mode, "title": moc.title})
        st[mode] = cur
        await _put(s, row, tg, mid, st)
    sol = (moc.meta or {}).get("sol") or {}
    return web.json_response({
        "ok": True, "mode": mode, "title": moc.title, "n": n, "answers": cur["a"], "flags": cur["f"],
        "remain": remain, "u": tg, "token": PR.token(tg, mid), "pages": int(moc.booklets["A"]["pages"]),
        "sections": [x for x in O.sections_json(sp) if x["kind"] == "test"],
        "sol": {"pages": int(sol.get("pages") or 0), "video": sol.get("video") or ""}})


def _flags(raw, n: int) -> list[int]:
    out = []
    for x in raw if isinstance(raw, list) else []:
        if isinstance(x, int) and 1 <= x <= n and x not in out:
            out.append(x)
    return out


async def save(req: web.Request) -> web.Response:
    d, tg, err = await _auth(req)
    if err is not None:
        return err
    mode, mid = d.get("mode"), d["m"]
    async with OA.Session() as s:
        ctx = await _load(s, tg, mid)
        if not ctx or mode not in PR.MODES:
            return OA._err("Ruxsat yo'q", 403)
        moc, z, sp, key = ctx
        row, st = await _state(s, tg, mid)
        cur = st.get(mode)
        if not cur:
            return OA._err("Avval urinishni boshlang", 409)
        if cur.get("done"):
            return web.json_response({"ok": True, "done": True})
        if "f" in d:
            cur["f"] = _flags(d.get("f"), sp.n_questions)
        if mode == "real":
            rem = _remain(moc, cur)
            if rem > -30 and "a" in d:                         # tarmoq kechikishi uchun 30 soniya
                cur["a"] = PR.clean(sp, str(d.get("a", "")))
            if rem <= 0:
                await _finish(s, tg, moc, z, sp, key, cur)
        st[mode] = cur
        await _put(s, row, tg, mid, st)
    return web.json_response({"ok": True, "done": bool(cur.get("done")), "remain": _remain(moc, cur) if mode == "real" else None})


async def check(req: web.Request) -> web.Response:
    """O'rganish rejimi: bitta savol. Javob qulflanadi, kalit faqat shu savol uchun qaytadi."""
    d, tg, err = await _auth(req)
    if err is not None:
        return err
    async with OA.Session() as s:
        ctx = await _load(s, tg, d["m"])
        if not ctx:
            return OA._err("Ruxsat yo'q", 403)
        moc, z, sp, key = ctx
        row, st = await _state(s, tg, d["m"])
        cur = st.get("learn")
        if not cur or cur.get("done"):
            return OA._err("Avval o'rganish rejimini boshlang", 409)
        try:
            q = int(d.get("q"))
        except (TypeError, ValueError):
            return OA._err("Savol raqami", 400)
        kinds = sp.bubbles()
        if not 1 <= q <= len(kinds) or kinds[q - 1][0] != "t":
            return OA._err("Bu savol mashqda yo'q", 400)
        v = str(d.get("v", "")).upper()[:1]
        if cur["a"][q - 1] == "-":
            if v not in "ABCDEF"[:kinds[q - 1][1]]:
                return OA._err("Variant noto'g'ri", 400)
            a = list(cur["a"])
            a[q - 1] = v
            cur["a"] = "".join(a)
            st["learn"] = cur
            await _put(s, row, tg, d["m"], st)
        mine = cur["a"][q - 1]
    right = key[q - 1:q]
    return web.json_response({"ok": True, "a": mine, "key": right, "right": mine == right})


async def submit(req: web.Request) -> web.Response:
    d, tg, err = await _auth(req)
    if err is not None:
        return err
    mode, mid = d.get("mode"), d["m"]
    async with OA.Session() as s:
        ctx = await _load(s, tg, mid)
        if not ctx or mode not in PR.MODES:
            return OA._err("Ruxsat yo'q", 403)
        moc, z, sp, key = ctx
        row, st = await _state(s, tg, mid)
        cur = st.get(mode)
        if not cur:
            return OA._err("Avval urinishni boshlang", 409)
        if cur.get("done"):
            return web.json_response({"ok": True, "result": cur["res"]})
        if mode == "real" and "a" in d and _remain(moc, cur) > -30:
            cur["a"] = PR.clean(sp, str(d.get("a", "")))
        res = await _finish(s, tg, moc, z, sp, key, cur)
        st[mode] = cur
        await _put(s, row, tg, mid, st)
    return web.json_response({"ok": True, "result": res})


async def reset(req: web.Request) -> web.Response:
    """Faqat o'rganish rejimi qayta boshlanadi; haqiqiy sharoit bir marta."""
    d, tg, err = await _auth(req)
    if err is not None:
        return err
    async with OA.Session() as s:
        if not await _load(s, tg, d["m"]):
            return OA._err("Ruxsat yo'q", 403)
        row, st = await _state(s, tg, d["m"])
        st.pop("learn", None)
        await _put(s, row, tg, d["m"], st)
    return web.json_response({"ok": True})


# ======================= sahifalar =======================
async def _pages(req: web.Request, kind: str):
    q = req.query
    try:
        tg, mid, p = int(q.get("u")), int(q.get("m")), int(q.get("p", "1"))
    except (TypeError, ValueError):
        return OA._err("So'rov noto'g'ri", 400)
    if not PR.token_ok(tg, mid, q.get("t")):
        return OA._err("Ruxsat yo'q", 403)
    async with OA.Session() as s:
        ctx = await _load(s, tg, mid)
    if not ctx:
        return OA._err("Ruxsat yo'q", 403)
    moc = ctx[0]
    src = (moc.booklets or {}).get("A") if kind == "q" else (moc.meta or {}).get("sol") or {}
    if not src or not src.get("file_id") or not 1 <= p <= int(src.get("pages") or 0):
        return OA._err("Sahifa topilmadi", 404)
    path = await OA._render(moc.id, src["file_id"], p, req.app["bot"], kind=kind)
    if not path:
        return OA._err("Sahifani tayyorlab bo'lmadi", 500)
    return web.FileResponse(path, headers={"Cache-Control": "private, no-store"})


async def ppage(req: web.Request) -> web.Response:
    return await _pages(req, "q")


async def psol(req: web.Request) -> web.Response:
    return await _pages(req, "s")


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/arxiv", arxiv)
    app.router.add_post("/o/api/prac/start", start)
    app.router.add_post("/o/api/prac/save", save)
    app.router.add_post("/o/api/prac/check", check)
    app.router.add_post("/o/api/prac/submit", submit)
    app.router.add_post("/o/api/prac/reset", reset)
    app.router.add_get("/o/api/ppage", ppage)
    app.router.add_get("/o/api/psol", psol)
