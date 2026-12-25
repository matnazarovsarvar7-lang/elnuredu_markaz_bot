"""Saytga kirish. Parol va SMS yo'q: saytda ko'ringan raqam botda tanlanadi yoki sayt bot ichida ochiladi (initData).

- Sessiya: HttpOnly + SameSite=Lax cookie, bazada faqat xeshi, 30 kun.
- CSRF: hamma so'rov POST + JSON + X-Elnur sarlavhasi (boshqa sayt bunday so'rovni brauzerdan yubora olmaydi).
- Kirish kodi 5 daqiqa, bir martalik va shu brauzerga bog'langan. Raqam noto'g'ri tanlansa kod bekor bo'ladi.
"""
from __future__ import annotations

import hashlib
import json
import logging
import secrets
import time
from datetime import datetime, timedelta

from aiohttp import web
from sqlalchemy import delete, select

from app.db.models import WebLogin, WebSession
from app.db.session import Session
from app.logic import terms as T

log = logging.getLogger(__name__)
SES, TMP = "elnur_s", "elnur_l"
DAYS, MINUTES = 30, 5
_hits: dict[tuple, list[float]] = {}


def h(x: str) -> str:
    return hashlib.sha256(x.encode()).hexdigest()


def ip(req: web.Request) -> str:
    return (req.headers.get("X-Forwarded-For", "").split(",")[-1].strip() or req.remote or "?")[:60]


def limited(key: tuple, n: int, sec: int) -> bool:
    now = time.time()
    if len(_hits) > 5000:
        for k in [k for k, v in _hits.items() if not v or now - v[-1] > 3600]:
            _hits.pop(k, None)
    v = [x for x in _hits.get(key, []) if now - x < sec]
    if len(v) >= n:
        _hits[key] = v
        return True
    _hits[key] = v + [now]
    return False


def _secure(req: web.Request) -> bool:
    return req.host.split(":")[0] not in ("127.0.0.1", "localhost")


def set_cookie(req, res, name, val, age) -> None:
    res.set_cookie(name, val, max_age=age, httponly=True, secure=_secure(req), samesite="Lax", path="/")


async def session(req: web.Request) -> WebSession | None:
    tok = req.cookies.get(SES)
    if not tok:
        return None
    async with Session() as s:
        x = (await s.execute(select(WebSession).where(WebSession.key == h(tok)))).scalar_one_or_none()
    return x if x and x.expires_at > datetime.now() else None


def err(msg: str, code: int = 400, **kw) -> web.Response:
    return web.json_response({"ok": False, "error": msg, **kw}, status=code)


def guard(fn, need: bool = False, rate: tuple | None = None):
    """fn(req, data, session) → dict yoki Response. need — kirgan bo'lishi shart; rate — (nom, soni, soniya) har IP uchun."""
    async def run(req: web.Request) -> web.Response:
        if req.headers.get("X-Elnur") != "1" or req.content_type != "application/json":
            return err("Noto'g'ri so'rov", 403)
        if rate and limited((rate[0], ip(req)), rate[1], rate[2]):
            return err("Juda ko'p urinish. Birozdan keyin qayta urining.", 429)
        try:
            d = await req.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            d = None
        if not isinstance(d, dict):
            return err("Noto'g'ri so'rov")
        ses = await session(req)
        if need and not ses:
            return err("Avval kiring", 401, login=True)
        if ses and (need or req.path.endswith("/run/start")) and req.path.rsplit("/", 1)[-1] not in ("terms", "erase"):
            async with Session() as s:
                if not await T.get(s, ses.tg_id):
                    return err("Avval shartlarga rozilik bering", 403, terms=True)
        try:
            r = await fn(req, d, ses)
        except web.HTTPException:
            raise
        except Exception:
            log.exception("sayt API: %s", req.path)
            return err("Xatolik yuz berdi. Qayta urinib ko'ring.", 500)
        if isinstance(r, web.StreamResponse):
            return r
        return web.json_response(r if r.get("ok") else {"ok": False, **r}, status=200 if r.get("ok") else 400,
                                 headers={"Cache-Control": "no-store"})
    return run


def _rozi(d: dict) -> str | None:
    """So'rovdagi rozilik: amaldagi matnga va to'g'ri belgilangan bo'lsa."""
    return d.get("rozi") if d.get("v") == T.VERSION and d.get("rozi") in T.AGES else None


async def _open_session(s, req, tg: int, name: str, rozi: str | None) -> web.Response:
    if rozi:
        await T.agree(s, tg, rozi, "sayt")
    tok = secrets.token_urlsafe(32)
    await s.execute(delete(WebSession).where(WebSession.expires_at < datetime.now()))
    s.add(WebSession(key=h(tok), tg_id=tg, name=name[:80], expires_at=datetime.now() + timedelta(days=DAYS)))
    await s.commit()
    res = web.json_response({"ok": True, "status": "ok"})
    set_cookie(req, res, SES, tok, DAYS * 86400)
    res.del_cookie(TMP, path="/")
    return res


async def login_start(req, d, ses):
    from app.bot.cabinet import _uname
    rozi = _rozi(d)
    if not rozi:
        return {"error": "Avval shartlarga rozilik bering", "terms": True}
    uname = await _uname(req.app["bot"])
    if not uname:
        return {"error": "Bot hozir javob bermayapti. Birozdan keyin urining."}
    sec, code, num = secrets.token_urlsafe(24), secrets.token_hex(8), secrets.randbelow(90) + 10
    async with Session() as s:
        await s.execute(delete(WebLogin).where(WebLogin.expires_at < datetime.now()))
        s.add(WebLogin(code=code, secret=h(sec), num=num, status="yangi", rozi=rozi, expires_at=datetime.now() + timedelta(minutes=MINUTES)))
        await s.commit()
    res = web.json_response({"ok": True, "num": num, "link": f"https://t.me/{uname}?start=w{code}", "sec": MINUTES * 60})
    set_cookie(req, res, TMP, sec, MINUTES * 60)
    return res


async def login_poll(req, d, ses):
    sec = req.cookies.get(TMP, "")
    async with Session() as s:
        x = (await s.execute(select(WebLogin).where(WebLogin.secret == h(sec)).with_for_update())).scalar_one_or_none() if sec else None
        if not x or x.expires_at < datetime.now():
            return {"ok": True, "status": "eskirdi"}
        if x.status == "ok" and x.tg_id:
            tg, name, rozi = x.tg_id, x.name, x.rozi
            await s.delete(x)                                       # bir martalik
            return await _open_session(s, req, tg, name, rozi)
        return {"ok": True, "status": x.status}


async def login_init(req, d, ses):
    """Sayt Telegram ichida (Mini App) ochilganda: imzolangan initData bilan darhol kiradi."""
    from app.online_api import check_init
    u = check_init(str(d.get("init", "")))
    if not u or not u.get("id"):
        return {"error": "Telegram ma'lumoti eskirgan. Bot tugmasidan qayta oching."}
    async with Session() as s:
        if not _rozi(d) and not await T.get(s, int(u["id"])):
            return {"ok": True, "status": "terms"}                  # hali hech narsa saqlanmadi: sahifa avval shartlarni ko'rsatadi
        return await _open_session(s, req, int(u["id"]), f"{u.get('first_name', '')} {u.get('last_name', '')}".strip(), _rozi(d))


async def terms(req, d, ses):
    """Shartlar matni. Kirib turgan odam rozilik yuborsa, yozib qo'yiladi."""
    if ses and _rozi(d):
        async with Session() as s:
            await T.agree(s, ses.tg_id, _rozi(d), "sayt")
            await s.commit()
    return {"ok": True, "v": T.VERSION, "date": T.UPDATED, "data": T.DATA, "sections": T.SECTIONS}


async def logout(req, d, ses):
    if ses:
        async with Session() as s:
            q = delete(WebSession).where(WebSession.tg_id == ses.tg_id) if d.get("all") else delete(WebSession).where(WebSession.id == ses.id)
            await s.execute(q)
            await s.commit()
    res = web.json_response({"ok": True})
    res.del_cookie(SES, path="/")
    return res


async def erase(req, d, ses):
    """O'z ma'lumotini o'chirish (botdagi /ochir bilan bir xil)."""
    from app.logic import onboard as OB
    async with Session() as s:
        await OB.erase(s, ses.tg_id)
        await s.commit()
    res = web.json_response({"ok": True})
    res.del_cookie(SES, path="/")
    return res


def add_routes(app: web.Application) -> None:
    app.router.add_post("/s/api/login/start", guard(login_start, rate=("login", 150, 600)))
    app.router.add_post("/s/api/login/poll", guard(login_poll))
    app.router.add_post("/s/api/login/init", guard(login_init, rate=("init", 600, 600)))
    app.router.add_post("/s/api/terms", guard(terms))
    app.router.add_post("/s/api/logout", guard(logout))
    app.router.add_post("/s/api/erase", guard(erase, True))
