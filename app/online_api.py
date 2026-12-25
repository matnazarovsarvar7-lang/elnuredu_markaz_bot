"""Online MOC mini-ilovasi uchun HTTP API (agent API bilan bitta serverda, Caddy orqali HTTPS).

GET  /o/app                 — mini-ilova sahifasi
POST /o/api/start           — {init, m}: Telegram initData tekshiriladi → test ma'lumotlari, qolgan vaqt, token
GET  /o/api/page?m&p&t      — savollar PDF sahifasi (PNG) — faqat ochiq test davomida, token bilan
POST /o/api/save            — {m, t, a}: javoblar har belgilashda saqlanadi
POST /o/api/submit          — {m, t, a}: yakunlash (bir marta)

Qatnashchi kabineti (imtihon yakunlangach):
GET  /o/r                   — natija sahifasi (mini-ilova)
POST /o/api/result          — {init, z}: natija, bo'limlar, savollar xaritasi, taqsimot (faqat o'zi yoki ota-onasi)
GET  /o/api/page?…          — yakunlangan imtihonda savol sahifalari ham ochiladi (ko'rib chiqish uchun)
GET  /o/api/sol?m&z&t&p     — ustoz yuklagan yechimlar PDF sahifasi (faqat yakundan keyin)

Qatnashchi kabineti (bosh sahifa, maqsad):
GET  /o/c                   — kabinet sahifasi (mini-ilova)
POST /o/api/home            — {init}: maqsad, Maqsad yo'li, yaqin imtihon, oxirgi natija, imtihonlar, natijalar, profil
POST /o/api/goal            — {init, goal}: maqsadni saqlash (faqat o'zi uchun)
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import time
from pathlib import Path
from urllib.parse import parse_qsl

from aiohttp import web

from app import seat_pay as SP
from app.config import settings
from app.db.models import Moc, MocSeat
from app.db.session import Session
from app.logic import moc as M

log = logging.getLogger("online")
PAGE = Path(__file__).parent / "web" / "online.html"
RPAGE = Path(__file__).parent / "web" / "result.html"
CPAGE = Path(__file__).parent / "web" / "cabinet.html"
XPAGE = Path(__file__).parent / "web" / "exam.html"
CACHE = Path("/tmp/elnur-online")
_LOCKS: dict[str, asyncio.Lock] = {}


def check_init(init: str, max_age: int = 24 * 3600) -> dict | None:
    """Telegram WebApp initData imzosini tekshiradi; to'g'ri bo'lsa — user ma'lumoti."""
    try:
        data = dict(parse_qsl(init, keep_blank_values=True))
        got = data.pop("hash")
    except (KeyError, ValueError):
        return None
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    secret = hmac.new(b"WebAppData", settings.bot_token.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(hmac.new(secret, check.encode(), hashlib.sha256).hexdigest(), got):
        return None
    if int(data.get("auth_date", "0")) < time.time() - max_age:
        return None
    try:
        return json.loads(data.get("user", "{}"))
    except ValueError:
        return None


def _err(msg: str, code: int = 400) -> web.Response:
    return web.json_response({"ok": False, "error": msg}, status=code)


async def _body(req: web.Request) -> dict:
    try:
        d = await req.json()
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _clean(sp: M.Spec, a: str) -> str:
    """Javoblar qatori: test — A..F, yozma — 0..mx, bo'sh — '-'."""
    a = (a or "")[:sp.n_questions].ljust(sp.n_questions, "-")
    out = []
    for i, (kind, k) in enumerate(sp.bubbles()):
        ch = a[i].upper()
        if kind == "t":
            out.append(ch if ch in "ABCDEF"[:k] else "-")
        else:
            out.append(ch if ch.isdigit() and int(ch) <= k else "-")
    return "".join(out)


async def _seat(mid: int, tg: int):
    from sqlalchemy import select
    async with Session() as s:
        moc = await s.get(Moc, mid)
        z = (await s.execute(select(MocSeat).where(MocSeat.moc_id == mid, MocSeat.tg_id == tg))).scalars().first()
    return moc, z


def _remain(moc, z) -> int:
    from app.bot import online as O
    dl = O.deadline(moc, z)
    return max(0, int((dl - O.now()).total_seconds())) if dl else 0


async def _new_ui() -> bool:
    """Haqiqiy imtihon yangi ekranda ochilsinmi (Setting new_exam_ui = {"on": true}); boshida o'chiq."""
    from app.db.models import Setting
    try:
        async with Session() as s:
            row = await s.get(Setting, "new_exam_ui")
        return bool(row and (row.value or {}).get("on"))
    except Exception:
        return False


async def app_page(req: web.Request) -> web.Response:
    page = XPAGE if await _new_ui() else PAGE
    return web.Response(text=page.read_text(encoding="utf-8"), content_type="text/html",
                        headers={"Cache-Control": "no-store"})


async def exam_page(req: web.Request) -> web.Response:
    """Yangi test ekrani: mashq (mode=real|learn) uchun doim; rasmiy imtihon uchun /o/app orqali bayroq yoqilganda."""
    return web.Response(text=XPAGE.read_text(encoding="utf-8"), content_type="text/html",
                        headers={"Cache-Control": "no-store"})


async def start(req: web.Request) -> web.Response:
    from app.bot import online as O
    d = await _body(req)
    user = check_init(str(d.get("init", "")))
    if not user:
        return _err("Telegram orqali oching", 403)
    try:
        mid = int(d.get("m"))
    except (TypeError, ValueError):
        return _err("Imtihon topilmadi", 404)
    moc, z = await _seat(mid, int(user.get("id", 0)))
    if not moc or not O.is_online(moc) or not z:
        return _err("Siz bu imtihonga ro'yxatdan o'tmagansiz", 404)
    sp = M.parse_spec(moc.spec)
    st, end, minutes, mode = O.times(moc)
    t = O.now()
    o = O.zinfo(z)
    if moc.status != "tayyor":
        return _err("Imtihon yakunlangan", 410)
    if not SP.is_paid(moc, z):
        return _err("To'lov tasdiqlanmagan", 402)
    if t < st:
        return _err(f"Test {st:%d.%m %H:%M} da ochiladi", 425)
    if o.get("submitted"):
        return web.json_response({"ok": True, "submitted": True, "title": moc.title})
    if not o.get("started"):
        if t >= end:
            return _err("Test vaqti tugagan", 410)
        async with Session() as s:
            zz = await s.get(MocSeat, z.id)
            zz.online = {**(zz.online or {}), "started": t.isoformat(), "ua": req.headers.get("User-Agent", "")[:120]}
            await s.commit()
            z = zz
    rem = _remain(moc, z)
    if rem <= 0:
        return _err("Vaqtingiz tugagan", 410)
    b = (moc.booklets or {}).get("A") or {}
    return web.json_response({
        "ok": True, "title": moc.title, "name": z.name, "remain": rem, "token": O.token(z), "seat": z.id,
        "sections": O.sections_json(sp), "n": sp.n_questions, "answers": z.answers or "",
        "flags": [int(x) for x in (O.zinfo(z).get("flags") or []) if isinstance(x, int)],
        "pages": int(b.get("pages") or 0)})


async def _auth(d: dict):
    from app.bot import online as O
    try:
        mid = int(d.get("m"))
        zid = int(d.get("z"))
    except (TypeError, ValueError):
        return None, None
    async with Session() as s:
        z = await s.get(MocSeat, zid)
        moc = await s.get(Moc, mid) if z and z.moc_id == mid else None
    if not moc or not hmac.compare_digest(O.token(z), str(d.get("t", ""))):
        return None, None
    return moc, z


async def save(req: web.Request) -> web.Response:
    from app.bot import online as O
    d = await _body(req)
    moc, z = await _auth(d)
    if not z:
        return _err("Ruxsat yo'q", 403)
    o = O.zinfo(z)
    if o.get("submitted") or moc.status != "tayyor":
        return web.json_response({"ok": True, "submitted": True})
    sp = M.parse_spec(moc.spec)
    rem = _remain(moc, z)
    async with Session() as s:
        zz = await s.get(MocSeat, z.id)
        if rem > -30:                                   # tarmoq kechikishi uchun 30 soniya
            zz.answers = _clean(sp, str(d.get("a", "")))
            if isinstance(d.get("f"), list):            # «Keyinroq qaytaman» belgilari
                fl = [x for x in d["f"] if isinstance(x, int) and 1 <= x <= sp.n_questions]
                zz.online = {**(zz.online or {}), "flags": sorted(set(fl))}
        await s.commit()
    return web.json_response({"ok": True, "remain": rem})


async def submit(req: web.Request) -> web.Response:
    from app.bot import online as O
    d = await _body(req)
    moc, z = await _auth(d)
    if not z:
        return _err("Ruxsat yo'q", 403)
    if O.zinfo(z).get("submitted"):
        return web.json_response({"ok": True, "submitted": True})
    sp = M.parse_spec(moc.spec)
    rem = _remain(moc, z)
    async with Session() as s:
        zz = await s.get(MocSeat, z.id)
        if rem > -30:
            zz.answers = _clean(sp, str(d.get("a", "")))
        names = [x.name for x in sp.sections if x.kind == "baho"]
        zz.online = {**(zz.online or {}), "submitted": O.now().isoformat(), "await_photos": bool(names) and rem > 0}
        await s.commit()
        z = zz
    await O.on_submitted(req.app["bot"], moc, z, auto=rem <= 0)
    return web.json_response({"ok": True, "submitted": True})


async def _render(mid: int, fid: str, p: int, bot, kind: str = "q") -> Path | None:
    d = CACHE / str(mid)
    out = d / f"{'p' if kind == 'q' else kind}{p}.png"
    if out.exists():
        return out
    lock = _LOCKS.setdefault(f"{mid}:{kind}", asyncio.Lock())
    async with lock:
        if out.exists():
            return out
        d.mkdir(parents=True, exist_ok=True)
        pdf = d / f"{kind}.pdf"
        if not pdf.exists():
            buf = await bot.download(fid)
            pdf.write_bytes(buf.read())
        proc = await asyncio.create_subprocess_exec("pdftoppm", "-r", "120", "-png", "-f", str(p), "-l", str(p),
                                                    "-singlefile", str(pdf), str(out.with_suffix("")))
        await proc.wait()
    return out if out.exists() else None


async def page(req: web.Request) -> web.Response:
    from app.bot import online as O
    q = req.query
    moc, z = await _auth({"m": q.get("m"), "z": q.get("z"), "t": q.get("t")})
    if not z:
        return _err("Ruxsat yo'q", 403)
    o = O.zinfo(z)
    review = moc.status == "yakun" and bool(z.result)          # yakundan keyin — o'z natijasini ko'rib chiqish
    if not review and (not o.get("started") or o.get("submitted") or _remain(moc, z) <= 0):
        return _err("Sahifa faqat test davomida ochiladi", 403)
    try:
        p = int(q.get("p", "1"))
    except ValueError:
        return _err("Sahifa raqami", 400)
    b = (moc.booklets or {}).get("A") or {}
    if not b.get("file_id") or not 1 <= p <= int(b.get("pages") or 0):
        return _err("Sahifa topilmadi", 404)
    path = await _render(moc.id, b["file_id"], p, req.app["bot"])
    if not path:
        return _err("Sahifani tayyorlab bo'lmadi", 500)
    return web.FileResponse(path, headers={"Cache-Control": "private, no-store"})


# ======================= qatnashchi kabineti: natija =======================
async def result_page(req: web.Request) -> web.Response:
    return web.Response(text=RPAGE.read_text(encoding="utf-8"), content_type="text/html",
                        headers={"Cache-Control": "no-store"})


async def _can_see(s, tg: int, z: MocSeat) -> bool:
    """Natijani faqat qatnashchining o'zi, o'quvchining o'zi yoki ota-onasi ko'radi."""
    if z.tg_id and z.tg_id == tg:
        return True
    if z.student_id:
        from app.db.models import Student
        from app import services as S
        st = await s.get(Student, z.student_id)
        if st and st.tg_id == tg:
            return True
        return tg in await S.parent_tg_ids(s, z.student_id)
    return False


async def result(req: web.Request) -> web.Response:
    from sqlalchemy import select
    from app.bot import online as O
    from app.logic import result_view as RV
    d = await _body(req)
    user = check_init(str(d.get("init", "")), max_age=7 * 24 * 3600)
    if not user:
        return _err("Telegram orqali oching", 403)
    tg = int(user.get("id", 0))
    try:
        zid = int(d.get("z"))
    except (TypeError, ValueError):
        return _err("Natija topilmadi", 404)
    async with Session() as s:
        z = await s.get(MocSeat, zid)
        if not z or not await _can_see(s, tg, z):
            return _err("Bu natija sizga tegishli emas", 403)
        moc = await s.get(Moc, z.moc_id)
        if not moc or moc.status != "yakun" or not z.result:
            return _err("Natija hali e'lon qilinmagan", 425)
        seats = list((await s.execute(select(MocSeat).where(MocSeat.moc_id == moc.id))).scalars())
        mine = (await s.execute(select(MocSeat, Moc).join(Moc, Moc.id == MocSeat.moc_id)
                                .where(MocSeat.tg_id == tg, Moc.status == "yakun")
                                .order_by(Moc.date.desc()).limit(20))).all() if z.tg_id == tg else []
    sp = M.parse_spec(moc.spec)
    out = RV.detail(moc, sp, z, seats)
    out["history"] = [{"z": x.id, "title": m.title, "date": f"{m.date:%d.%m.%Y}", "total": (x.result or {}).get("total"),
                       "level": (x.result or {}).get("level") or ""}
                      for x, m in mine if x.result and m.kind != "olimp"]
    out.update(ok=True, m=moc.id, z=z.id, t=O.token(z), share=bool(z.tg_id and z.tg_id == tg and not out.get("private")))
    return web.json_response(out)


async def sol(req: web.Request) -> web.Response:
    q = req.query
    moc, z = await _auth({"m": q.get("m"), "z": q.get("z"), "t": q.get("t")})
    if not z or moc.status != "yakun":
        return _err("Yechimlar imtihon yakunlangach ochiladi", 403)
    sl = (moc.meta or {}).get("sol") or {}
    try:
        p = int(q.get("p", "1"))
    except ValueError:
        return _err("Sahifa raqami", 400)
    if not sl.get("file_id") or not 1 <= p <= int(sl.get("pages") or 0):
        return _err("Sahifa topilmadi", 404)
    path = await _render(moc.id, sl["file_id"], p, req.app["bot"], kind="s")
    if not path:
        return _err("Sahifani tayyorlab bo'lmadi", 500)
    return web.FileResponse(path, headers={"Cache-Control": "private, max-age=3600"})


# ======================= qatnashchi kabineti: bosh sahifa va maqsad =======================
async def cabinet_page(req: web.Request) -> web.Response:
    return web.Response(text=CPAGE.read_text(encoding="utf-8"), content_type="text/html",
                        headers={"Cache-Control": "no-store"})


async def _my_rows(s, tg: int) -> list[tuple[MocSeat, Moc]]:
    """Qatnashchining online imtihon o'rinlari (yangisi birinchi). Boshqa odamniki hech qachon kirmaydi."""
    from sqlalchemy import select
    from app.bot import online as O
    rows = (await s.execute(select(MocSeat, Moc).join(Moc, Moc.id == MocSeat.moc_id)
                            .where(MocSeat.tg_id == tg).order_by(Moc.date.desc(), MocSeat.id.desc()).limit(60))).all()
    return [(z, m) for z, m in rows if O.is_online(m)]


async def _gate(s, tg: int, rows) -> bool:
    """Kabinetga kirish: online imtihon o'rni yoki umumiy profil (kirish eshigidan o'tgan) bo'lsa."""
    from app.logic import onboard as OB
    return bool(rows) or await OB.has(s, tg)


async def _cab_user(req: web.Request):
    d = await _body(req)
    user = check_init(str(d.get("init", "")), max_age=7 * 24 * 3600)
    if not user:
        return d, 0
    return d, int(user.get("id", 0))


def _exam_state(moc: Moc, z: MocSeat) -> str:
    from app.bot import online as O
    if moc.status == "yakun":
        return "done" if z.result else "closed"
    if O.zinfo(z).get("submitted"):
        return "submitted"
    st, end, _, _ = O.times(moc)
    t = O.now()
    return "soon" if t < st else "live" if t < end else "closed"


async def home(req: web.Request) -> web.Response:
    from sqlalchemy import func, select
    from app.bot import online as O
    from app.db.models import Certificate, Setting
    from app.logic import attest as AT
    from app.logic import goal as G
    from app.logic import result_view as RV
    _, tg = await _cab_user(req)
    if not tg:
        return _err("Telegram orqali oching", 403)
    async with Session() as s:
        rows = await _my_rows(s, tg)
        if not await _gate(s, tg, rows):
            return _err("Avval botda /start bosib, tanishuvdan o'ting", 403)
        grow = await s.get(Setting, f"goal:{tg}")
        sub = await s.get(Setting, "subjects_active")
        active = G.with_way(G.active_subjects(sub.value if sub else None), await s.get(Setting, f"lrn:{tg}"))
        ncert = (await s.execute(select(func.count()).select_from(Certificate)
                                 .where(Certificate.seat_id.in_([z.id for z, _ in rows])))).scalar() or 0
        photo = bool(await s.get(Setting, f"cphoto:{tg}"))
        from app.logic import nur as NU
        nur_bal = await NU.balance(s, tg)
        can_attest = True            # attestatsiya hamma qatnashchiga ochiq: bir vaqtda bir nechta yo'nalishdan foydalanish mumkin
        my_cat = next((z.online["toifa"] for z, m in rows
                       if (m.meta or {}).get("attest") and (z.online or {}).get("toifa") in AT.CATS), "")
        goal = G.clean_goal((grow.value if grow else None) or {}, active, can_attest) if grow else None
        # tugagan imtihonlar (maqsad fani bo'yicha), yangisi birinchi
        fin = []
        for z, m in rows:
            if m.status != "yakun" or not z.result:
                continue
            sp = M.parse_spec(m.spec)
            if sp.mode not in ("rasch", "shkala", "ball"):
                continue
            att = bool((m.meta or {}).get("attest"))
            if goal and goal["exam"] == "attest" and not att:
                continue
            if goal and goal["exam"] == "milliy":
                fan = G.subject_of(m.title, m.meta)
                if att or fan not in (None, goal["fan"]):
                    continue
            fin.append((z, m, sp))
        last = None
        if fin:
            z, m, sp = fin[0]
            res = z.result or {}
            n = (await s.execute(select(func.count()).select_from(MocSeat).where(
                MocSeat.moc_id == m.id, MocSeat.result.is_not(None), MocSeat.absent.is_(False)))).scalar() or 0
            weak, _ = RV.weak_topics(res)
            secs = [{"name": x["name"], "pct": round(100 * (x.get("raw") or 0) / x["raw_max"])}
                    for x in res.get("sections", []) if x.get("raw_max")]
            priv = bool((m.meta or {}).get("attest"))         # attestatsiyada o'rin va qatnashchilar soni yashirin
            last = {"z": z.id, "title": m.title, "date": f"{m.date:%d.%m.%Y}", "total": res.get("total", 0),
                    "total_max": res.get("total_max", 0), "level": res.get("level") or "",
                    "rank": None if priv else res.get("rank"), "n": 0 if priv else n, "private": priv, "sections": secs, "weak": weak[0] if weak else None}
    total = last["total"] if last else None
    out_goal = None
    pth = None
    stage = None
    if goal and goal["exam"] == "milliy":
        pth = G.path(total, goal["level"])
        pth["delta"] = G.month_delta([(m.date, (z.result or {}).get("total", 0)) for z, m, _ in fin])
        out_goal = {**goal, "tip": None if goal["margin_declined"] else G.margin_tip(goal["level"])}
    elif goal:
        out_goal = goal
        t80 = AT.to_stage1(last["total"], last["total_max"]) if last else None
        stage = {"t80": t80, "max": AT.STAGE1, "s2": AT.STAGE2, "cat": goal["level"],
                 "name": AT.CATS.get(goal["level"], ""), "kind": goal.get("kind", "majburiy"),
                 **AT.plan(t80, goal["level"], goal.get("kind", "majburiy"))}
    att = None
    if can_attest:                                      # «Attestatsiya» bo'limi: maqsad turidan qat'i nazar o'z ma'lumoti
        a_cat = goal["level"] if goal and goal["exam"] == "attest" else my_cat
        a_kind = goal.get("kind", "majburiy") if goal and goal["exam"] == "attest" else "majburiy"
        a_fin = [(z, m) for z, m in rows if (m.meta or {}).get("attest") and m.status == "yakun" and z.result
                 and M.parse_spec(m.spec).mode in ("rasch", "shkala", "ball")]
        a_last = None
        a_t80 = None
        if a_fin:
            z, m = a_fin[0]
            res = z.result or {}
            a_t80 = AT.to_stage1(res.get("total", 0), res.get("total_max", 0))
            weak, _ = RV.weak_topics(res)
            a_last = {"z": z.id, "title": m.title, "date": f"{m.date:%d.%m.%Y}", "t80": a_t80,
                      "sections": [{"name": x["name"], "pct": round(100 * (x.get("raw") or 0) / x["raw_max"])}
                                   for x in res.get("sections", []) if x.get("raw_max")],
                      "weak": weak[0] if weak else None}
        att = {"cat": a_cat if a_cat in AT.CATS else "", "kind": a_kind, "t80": a_t80, "max": AT.STAGE1, "s2": AT.STAGE2,
               "name": AT.CATS.get(a_cat, ""), "last": a_last, "guide": AT.guide(), "deadlines": AT.deadlines(O.now().date()),
               **(AT.plan(a_t80, a_cat, a_kind) if a_cat in AT.CATS else {})}
    # yaqin imtihon: faqat o'zi yozilganlardan eng yaqini
    t = O.now()
    best = None
    for z, m in rows:
        if m.status != "tayyor":
            continue
        st, end, minutes, _ = O.times(m)
        if t >= end or O.zinfo(z).get("submitted"):
            continue
        if best is None or st < best[2]:
            best = (z, m, st, minutes)
    nxt = None
    if best:
        z, m, st, minutes = best
        sp = M.parse_spec(m.spec)
        nxt = {"m": m.id, "z": z.id, "title": m.title, "fan": G.subject_of(m.title, m.meta) or "",
               "n_q": sp.n_questions, "minutes": minutes, "start": f"{st:%d.%m %H:%M}", "cd": G.countdown(st, t),
               "pay": not SP.is_paid(m, z), "chek": bool(O.zinfo(z).get("receipt")), "state": _exam_state(m, z)}
    exams = [{"m": m.id, "z": z.id, "title": m.title, "date": f"{m.date:%d.%m.%Y}", "state": _exam_state(m, z),
              "total": (z.result or {}).get("total") if z.result else None,
              "level": (z.result or {}).get("level") or "", "att": bool((m.meta or {}).get("attest")),
              "t80": AT.to_stage1(z.result.get("total", 0), z.result.get("total_max", 0))
              if z.result and (m.meta or {}).get("attest") else None} for z, m in rows]
    history = [{"z": z.id, "title": m.title, "date": f"{m.date:%d.%m.%Y}", "total": (z.result or {}).get("total", 0),
                "max": (z.result or {}).get("total_max", 0), "level": (z.result or {}).get("level") or "",
                "att": bool((m.meta or {}).get("attest"))}
               for z, m in rows if m.status == "yakun" and z.result]
    from app.logic import onboard as OB
    async with Session() as s:
        prof = await OB.get(s, tg)
        inf = await s.get(Setting, "site:info")
    name = (prof or {}).get("name") or next((z.name for z, _ in rows if z.name), "")
    return web.json_response({
        "ok": True, "name": name, "ini": G.initials(name), "goal": out_goal, "path": pth, "stage": stage, "att": att,
        "nur": nur_bal, "next": nxt, "last": last, "exams": exams, "history": history, "certs": ncert, "photo": photo,
        "center": (inf.value if inf else None) or {},
        "meta": {"subjects": active, "can_attest": can_attest, "kinds": AT.KINDS, "my_cat": my_cat,
                 "levels": [{"name": n, "need": a} for a, n in G.levels()],
                 "cats": AT.CATS if can_attest else {}}})


async def goal_save(req: web.Request) -> web.Response:
    from app.db.models import Setting
    from app.logic import goal as G
    d, tg = await _cab_user(req)
    if not tg:
        return _err("Telegram orqali oching", 403)
    async with Session() as s:
        rows = await _my_rows(s, tg)
        if not await _gate(s, tg, rows):
            return _err("Avval botda /start bosib, tanishuvdan o'ting", 403)
        sub = await s.get(Setting, "subjects_active")
        active = G.with_way(G.active_subjects(sub.value if sub else None), await s.get(Setting, f"lrn:{tg}"))
        can_attest = True            # attestatsiya hamma qatnashchiga ochiq: bir vaqtda bir nechta yo'nalishdan foydalanish mumkin
        g = G.clean_goal(d.get("goal") or {}, active, can_attest)
        if not g:
            return _err("Maqsadni to'liq tanlang", 400)
        if g["exam"] == "attest":                       # bot natija xabari turni bilsin (tushirilish ogohlantirishi)
            for z, m in rows:
                if (m.meta or {}).get("attest"):
                    z.online = {**(z.online or {}), "kind": g["kind"]}
        row = await s.get(Setting, f"goal:{tg}")
        if row:
            row.value = g
        else:
            s.add(Setting(key=f"goal:{tg}", value=g))
        await s.commit()
    return web.json_response({"ok": True, "goal": g})


async def nur_view(req: web.Request) -> web.Response:
    from app.bot.cabinet import _uname
    from app.logic import nur as NU
    d, tg = await _cab_user(req)
    if not tg:
        return _err("Telegram orqali oching", 403)
    async with Session() as s:
        if not await _gate(s, tg, await _my_rows(s, tg)):
            return _err("Avval botda /start bosib, tanishuvdan o'ting", 403)
        out = await NU.overview(s, tg, await _uname(req.app["bot"]))
    return web.json_response({"ok": True, **out})


async def open_exams(req: web.Request) -> web.Response:
    """Ochiq imtihonlar: kanalga e'lon qilingan (public), hali boshlanmagan/davom etayotgan, o'zi yozilmagan."""
    from sqlalchemy import select
    from app.bot import online as O
    _, tg = await _cab_user(req)
    if not tg:
        return _err("Telegram orqali oching", 403)
    async with Session() as s:
        rows = await _my_rows(s, tg)
        if not await _gate(s, tg, rows):
            return _err("Avval botda /start bosib, tanishuvdan o'ting", 403)
        mine = {m.id for _, m in rows}
        mocs = (await s.execute(select(Moc).where(Moc.status == "tayyor").order_by(Moc.date.desc()).limit(40))).scalars().all()
    out = []
    t = O.now()
    for m in mocs:
        if m.id in mine or not O.is_online(m) or not (m.meta or {}).get("public"):
            continue
        st, end, minutes, _ = O.times(m)
        if t >= end:
            continue
        sp = M.parse_spec(m.spec)
        out.append({"m": m.id, "title": m.title, "date": f"{st:%d.%m %H:%M}", "n_q": sp.n_questions, "minutes": minutes,
                    "price": m.price or 0, "attest": bool((m.meta or {}).get("attest"))})
    return web.json_response({"ok": True, "items": out[:20]})


def add_routes(app: web.Application) -> None:
    app.router.add_get("/o/app", app_page)
    from app import theme_api
    theme_api.add_routes(app)                             # umumiy dizayn: /o/theme.css, /o/theme.js
    app.router.add_post("/o/api/start", start)
    app.router.add_post("/o/api/save", save)
    app.router.add_post("/o/api/submit", submit)
    app.router.add_get("/o/api/page", page)
    app.router.add_get("/o/r", result_page)
    app.router.add_post("/o/api/result", result)
    app.router.add_get("/o/api/sol", sol)
    app.router.add_get("/o/c", cabinet_page)
    app.router.add_get("/o/x", exam_page)
    from app import practice_api
    practice_api.add_routes(app)
    from app import story_api
    story_api.add_routes(app)
    from app import parent_api
    parent_api.add_routes(app)
    from app import family_api
    family_api.add_routes(app)
    from app import staff_api
    staff_api.add_routes(app)
    from app import approve_api
    approve_api.add_routes(app)
    from app import lesson_api
    lesson_api.add_routes(app)
    from app import plan_api
    plan_api.add_routes(app)
    from app import report_api
    report_api.add_routes(app)
    from app import flow_api
    flow_api.add_routes(app)
    from app import boss_api
    boss_api.add_routes(app)
    from app import exams_api
    exams_api.add_routes(app)
    from app import tests_api
    tests_api.add_routes(app)
    from app import test_online_api
    test_online_api.add_routes(app)
    from app import late_api
    late_api.add_routes(app)
    from app import mypay_api
    mypay_api.add_routes(app)
    from app import me_api
    me_api.add_routes(app)
    from app import finance_api
    finance_api.add_routes(app)
    from app import office_api
    office_api.add_routes(app)
    from app import upload_api
    upload_api.add_routes(app)
    app.router.add_post("/o/api/home", home)
    app.router.add_post("/o/api/goal", goal_save)
    app.router.add_post("/o/api/nur", nur_view)
    app.router.add_post("/o/api/open", open_exams)
