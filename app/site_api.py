"""Ochiq veb-sayt: https://<PRINT_HOST>/ — sahifalar app/web/site ichida, ma'lumotlar /s/api/... orqali.

Bu yerda: fayllar, e'lon qilingan imtihonlar, kursga ariza va sertifikat tekshirish. Kirish — app/web_auth.py,
o'quv yo'li — app/learn_api.py. Mavzular to'lguncha sayt qidiruv tizimlariga yopiq (INDEX = False).
"""
from pathlib import Path

from aiohttp import web
from sqlalchemy import select

from app import learn_api
from app import web_auth as WA
from app.db.models import Certificate, Group, Moc, Setting
from app.db.session import Session

INDEX = False
DIR = Path(__file__).parent / "web" / "site"
FILES = {"/": ("index.html", "text/html"), "/site.css": ("site.css", "text/css"),
         "/data.js": ("data.js", "application/javascript"), "/map.js": ("map.js", "application/javascript"),
         "/video.js": ("video.js", "application/javascript"), "/site.js": ("site.js", "application/javascript"), "/way.js": ("way.js", "application/javascript")}
HEAD = {"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "strict-origin-when-cross-origin",
        "Content-Security-Policy": "default-src 'self'; script-src 'self' https://www.youtube.com; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; img-src 'self' data:; frame-src https://www.youtube-nocookie.com https://www.youtube.com; media-src 'self' https:; "
        "frame-ancestors 'self' https://web.telegram.org; base-uri 'none'; form-action 'self'",
        **({} if INDEX else {"X-Robots-Tag": "noindex, nofollow"})}


async def page(req: web.Request) -> web.Response:
    name, kind = FILES[req.path]
    return web.Response(text=(DIR / name).read_text(encoding="utf-8"), content_type=kind, headers=HEAD)


async def robots(req: web.Request) -> web.Response:
    return web.Response(text=f"User-agent: *\n{'Allow' if INDEX else 'Disallow'}: /\n", content_type="text/plain")


async def info(req, d, ses) -> dict:
    """E'lon qilingan yaqin imtihonlar va markazdagi faol fanlar (faqat ochiq ma'lumot)."""
    from app.bot import online as O
    from app.bot.cabinet import _uname
    from app.logic import moc as M
    async with Session() as s:
        mocs = (await s.execute(select(Moc).where(Moc.status == "tayyor").order_by(Moc.date.desc()).limit(40))).scalars().all()
        subj = sorted({x for x in (await s.execute(select(Group.subject).where(Group.active))).scalars() if x})
        row = await s.get(Setting, "site:info")
    site = dict(row.value or {}) if row else {}
    uname, rows, now = await _uname(req.app["bot"]), [], O.now()
    for m in mocs:
        if not O.is_online(m) or not (m.meta or {}).get("public"):
            continue
        st, end, minutes, _ = O.times(m)
        if now < end:
            rows.append((st, {"t": m.title, "when": f"{st:%d.%m.%Y, %H:%M}", "n": M.parse_spec(m.spec).n_questions, "min": minutes,
                              "price": m.price or 0, "link": f"https://t.me/{uname}?start=o{m.id}" if uname else ""}))
    return {"ok": True, "exams": [x for _, x in sorted(rows, key=lambda r: r[0])], "subjects": subj, "site": site,
            "bot": f"https://t.me/{uname}" if uname else ""}


async def lead(req, d, ses) -> dict:
    from app import services as S
    from app.bot.leads import site_lead
    from app.logic.onboard import clean_name
    if d.get("web"):                                              # yashirin maydon: faqat robot to'ldiradi
        return {"ok": True}
    name, phone = clean_name(str(d.get("name", ""))), S.norm_phone(str(d.get("tel", ""))[:30])
    if not name:
        return {"error": "Ism va familiyani to'liq, harflar bilan yozing."}
    if not phone:
        return {"error": "Telefonni +998 90 123 45 67 ko'rinishida yozing."}
    if d.get("ok") is not True:
        return {"error": "Rozilik belgisini qo'ying."}
    await site_lead(req.app["bot"], ses.tg_id if ses else None, name, phone, " ".join(str(d.get("fan", "")).split())[:60] or None)
    return {"ok": True}


async def cert(req, d, ses) -> dict:
    a, _, tok = str(d.get("code", "")).strip().lstrip("c").partition("_")
    async with Session() as s:
        c = await s.get(Certificate, int(a)) if a.isascii() and a.isdigit() and len(a) < 9 else None
    if not c or not tok or c.token != tok:
        return {"ok": True, "found": False}
    return {"ok": True, "found": True, **learn_api.cert_view(c)}


def add_routes(app: web.Application) -> None:
    for path in FILES:
        app.router.add_get(path, page)
    app.router.add_get("/robots.txt", robots)
    app.router.add_post("/s/api/info", WA.guard(info))
    app.router.add_post("/s/api/lead", WA.guard(lead, rate=("lead", 6, 3600)))
    app.router.add_post("/s/api/cert", WA.guard(cert, rate=("cert", 30, 600)))
    WA.add_routes(app)
    learn_api.add_routes(app)
