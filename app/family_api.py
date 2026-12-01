"""Ota-ona va o'quvchi Mini App bosh ekrani (faqat o'qish).

POST /o/api/fam/home — {init}: ota-ona o'z farzandlarini, o'quvchi faqat o'zini ko'radi.
GET  /o/f            — sahifa (Telegram ichida, menyu tugmasi orqali)

Maxfiylik: boshqa o'quvchilar, telefonlar, reyting ro'yxati yo'q. Ma'lumot Telegram imzosi (initData) bilan egasiga bog'liq.
"""
from __future__ import annotations

from datetime import timedelta, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from aiohttp import web
from sqlalchemy import select

from app import online_api as OA
from app import services as S
from app.db.models import Attendance, Enrollment, Lesson
from app.config import settings

FPAGE = Path(__file__).parent / "web" / "family.html"
DAYS = {"toq": "Du-Chor-Ju", "juft": "Se-Pay-Sha", "har": "Du-Sha"}
MARK = {"k": "Keldi", "l": "Kechikdi", "y": "Kelmadi"}


def _today() -> date:
    return datetime.now(ZoneInfo(settings.timezone)).date()


async def kid_view(s, stu, t: date) -> dict:
    groups, total_debt, tl = [], 0, []
    for e in await S.student_enrollments(s, stu.id):
        st = await S.month_status(s, e, t.year, t.month)
        g = e.group
        om = await S.owed_months(s, e, t)                           # o'tgan oylar + joriy oy (5-sanadan)
        owed = sum(x[2] for x in om)
        total_debt += owed
        groups.append({"e": e.id, "name": g.name, "days": DAYS.get(g.days, ""), "time": f"{g.start_time:%H:%M}" if g.start_time else "",
                       "room": g.room or "", "payable": st.payable, "paid": st.paid, "debt": owed,
                       "debt_months": [f"{y}-{m:02d}" for y, m, _ in om]})
        if S.is_lesson_day(t, g.days):
            les = (await s.execute(select(Lesson).where(Lesson.group_id == g.id, Lesson.date == t))).scalar_one_or_none()
            mark = None
            if les:
                a = (await s.execute(select(Attendance.mark).where(Attendance.lesson_id == les.id,
                                                                   Attendance.enrollment_id == e.id))).scalar_one_or_none()
                mark = a
            tl.append({"group": g.name, "time": f"{g.start_time:%H:%M}" if g.start_time else "", "mark": mark,
                       "mark_text": MARK.get(mark or "", ""), "cancelled": bool(les and les.cancelled)})
    rows = (await s.execute(select(Attendance.mark, Lesson.date, Attendance.grade).join(Lesson, Lesson.id == Attendance.lesson_id)
                            .join(Enrollment, Enrollment.id == Attendance.enrollment_id)
                            .where(Enrollment.student_id == stu.id, Attendance.mark.is_not(None))
                            .order_by(Lesson.date.desc()).limit(40))).all()
    month = [r for r in rows if (r[1].year, r[1].month) == (t.year, t.month)]
    pct = round(100 * sum(1 for r in month if r[0] in ("k", "l")) / len(month)) if month else None
    grades = [{"g": S.GRADE_NAMES.get(r[2], r[2]), "d": f"{r[1]:%d.%m}"} for r in rows if r[2]][:5]
    return {"id": stu.id, "name": stu.full_name, "coins": stu.coins, "groups": groups, "today": sorted(tl, key=lambda x: x["time"]),
            "att_pct": pct, "att": [{"d": f"{r[1]:%d.%m}", "mark": r[0], "t": MARK.get(r[0], "")} for r in rows[:15]],
            "grades": grades, "debt": total_debt,
            "debt_months": sorted({m for g in groups for m in g["debt_months"]})}


async def home(req: web.Request) -> web.Response:
    _, tg = await OA._cab_user(req)
    if not tg:
        return OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
        if who.parent:
            role, studs = "parent", list(who.parent.children)
        elif who.student:
            role, studs = "student", [who.student]
        else:
            return OA._err("Bu bo'lim markaz o'quvchisi yoki ota-onasi uchun", 403)
        t = _today()
        kids = [await kid_view(s, st, t) for st in studs]
        name = (who.parent.full_name if who.parent else who.student.full_name) or ""
    return web.json_response({"ok": True, "role": role, "name": name, "kids": kids, "today": f"{t:%d.%m.%Y}"},
                             headers={"Cache-Control": "no-store"})


async def cheque(req: web.Request) -> web.Response:
    """Ota-ona kartaga o'tkazma chekini yuboradi → rahbar tasdig'iga (botdagi «💳 To'lov chekini yuborish» bilan bir xil)."""
    from app import upload_api as UP
    from app.bot.payments import submit_cheque
    d, tg = await OA._cab_user(req)
    if not tg:
        return OA._err("Telegram orqali oching", 403)
    try:
        sid, amount = int(d.get("sid")), int(d.get("amount"))
        eid = int(d["eid"]) if d.get("eid") is not None else None
    except (TypeError, ValueError):
        return OA._err("Ma'lumot noto'g'ri", 400)
    token = str(d.get("token") or "")
    got = UP.take(tg, token)
    if not got:
        return OA._err("Chek rasmi eskirgan. Qaytadan yuklang.", 410)
    fid, uid = got
    r = await submit_cheque(req.app["bot"], tg, sid, eid, amount, fid, uid, shared_ok=bool(d.get("shared")))
    if r.get("ask"):
        UP.give_back(tg, token, fid, uid)
        return web.json_response({"ok": False, "ask": r["ask"]})
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True})


async def _family(req: web.Request):
    """(data, tg, parent, kids, err) — ota-ona yoki o'quvchi."""
    d, tg = await OA._cab_user(req)
    if not tg:
        return d, 0, None, [], OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
        if who.parent:
            return d, tg, who.parent, [(c.id, c.full_name) for c in who.parent.children], None
        if who.student:
            return d, tg, None, [(who.student.id, who.student.full_name)], None
    return d, tg, None, [], OA._err("Bu bo'lim markaz o'quvchisi yoki ota-onasi uchun", 403)


async def homework(req: web.Request) -> web.Response:
    """Farzandning har guruhidagi oxirgi uy vazifasi (botdagi «📚 Uy vazifasi» bilan bir xil mantiq)."""
    from app.bot.homework import hw_for, latest_homework
    d, tg, par, kids, err = await _family(req)
    if err is not None:
        return err
    out = []
    async with OA.Session() as s:
        for sid, name in kids:
            for e in await S.student_enrollments(s, sid):
                les = await latest_homework(s, e.group_id)
                item = {"kid": sid, "name": name, "group": e.group.name, "date": f"{les.date:%d.%m}" if les else "",
                        "text": "", "none": "", "files": 0, "part": ""}
                if les and les.no_homework_reason:
                    item["none"] = les.no_homework_reason
                elif les:
                    hw = hw_for(les, e.id)
                    if hw:
                        item.update(text=hw[0] or "", files=len(hw[1]), part=hw[2] or "")
                out.append(item)
    return web.json_response({"ok": True, "items": out}, headers={"Cache-Control": "no-store"})


async def mj_info(req: web.Request) -> web.Response:
    from app.bot import murojaat as M
    from sqlalchemy import select
    from app.db.models import Murojaat
    d, tg, par, kids, err = await _family(req)
    if err is not None:
        return err
    async with OA.Session() as s:
        kid_out = []
        for sid, name in kids:
            ts = await M._teachers(s, sid)
            kid_out.append({"id": sid, "name": name, "teachers": [{"id": st.id, "name": st.full_name, "g": g} for st, g in ts]})
        rows = (await s.execute(select(Murojaat).where(Murojaat.from_tg == tg).order_by(Murojaat.id.desc()).limit(20))).scalars().all()
        mine = [{"id": r.id, "cat": M.CATS[r.category], "date": f"{(r.created_at + timedelta(hours=5)):%d.%m}",
                 "st": M.ST[r.status], "text": (r.text or "")[:300], "answer": r.answer or "",
                 "can_rate": bool(r.answer and r.rating is None and r.status != "yopildi")} for r in rows]
    return web.json_response({"ok": True, "cats": M.PARENT_CATS, "kids": kid_out, "mine": mine},
                             headers={"Cache-Control": "no-store"})


async def mj_new(req: web.Request) -> web.Response:
    from app.bot.murojaat import submit_murojaat
    d, tg, par, kids, err = await _family(req)
    if err is not None:
        return err
    try:
        kid = int(d["kid"]) if d.get("kid") is not None else None
        to = int(d["to"]) if d.get("to") is not None else None
    except (TypeError, ValueError):
        return OA._err("Ma'lumot noto'g'ri", 400)
    r = await submit_murojaat(req.app["bot"], tg, str(d.get("cat") or ""), kid, to, str(d.get("text") or ""))
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "id": r["id"]})


async def mj_rate(req: web.Request) -> web.Response:
    from app.bot.murojaat import rate_murojaat
    d, tg, par, kids, err = await _family(req)
    if err is not None:
        return err
    try:
        mid = int(d.get("id"))
    except (TypeError, ValueError):
        return OA._err("Murojaat topilmadi", 404)
    r = await rate_murojaat(req.app["bot"], tg, mid, bool(d.get("ok")))
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True})


async def page(req: web.Request) -> web.Response:
    return web.Response(text=FPAGE.read_text(encoding="utf-8"), content_type="text/html", headers={"Cache-Control": "no-store"})


def family_url(uname: str = "") -> str:
    return f"https://{settings.print_host}/o/f" + (f"?b={uname}" if uname else "") if settings.print_host else ""


async def rating(req: web.Request) -> web.Response:
    """Farzandning guruhdagi o'rni (botdagi «🏆 Reyting» bilan bir xil hisob). Boshqa o'quvchilar ismi ko'rsatilmaydi."""
    from datetime import timedelta
    from app.bot.rating import group_ratings, level
    d, tg, par, kids, err = await _family(req)
    if err is not None:
        return err
    out = []
    t = _today()
    async with OA.Session() as s:
        for sid, name in kids:
            for e in await S.student_enrollments(s, sid):
                rows = await group_ratings(s, e.group_id)
                before = {r.eid: r.score for r in await group_ratings(s, e.group_id, t - timedelta(days=30))}
                scored = [r for r in rows if r.score is not None]
                me = next((r for r in rows if r.eid == e.id), None)
                item = {"kid": sid, "name": name, "group": e.group.name, "n": len(scored), "ready": False,
                        "need": f"vazifa {me.n_hw}/3, nazorat {me.n_ex}/1" if me else ""}
                if me and me.score is not None:
                    b = before.get(me.eid)
                    item.update(ready=True, rank=me.rank, score=round(me.score), level=level(me.score),
                                ex=None if me.ex is None else round(me.ex), hw=None if me.hw is None else round(me.hw),
                                n_hw=me.n_hw, partial=me.partial,
                                trend=round(me.score - b) if b is not None else None,
                                avg=round(sum(r.score for r in scored) / len(scored)))
                out.append(item)
    return web.json_response({"ok": True, "items": out}, headers={"Cache-Control": "no-store"})


async def shop(req: web.Request) -> web.Response:
    """Market: coin, sovg'alar, buyurtmalar (botdagi «🛍 Market» bilan bir xil qoidalar)."""
    from app.bot.market import ST, market_block, reserved
    from app.db.models import Order, Product, Student
    d, tg, par, kids, err = await _family(req)
    if err is not None:
        return err
    out = []
    async with OA.Session() as s:
        prods = (await s.execute(select(Product).where(Product.active, Product.stock > 0).order_by(Product.coins))).scalars().all()
        for sid, name in kids:
            stu = await s.get(Student, sid)
            if stu.status == "ketgan" and len(kids) > 1:
                continue
            free = stu.coins - await reserved(s, sid)
            block = await market_block(s, stu)
            mine = (await s.execute(select(Order, Product.name).join(Product, Product.id == Order.product_id)
                                    .where(Order.student_id == sid, Order.status.in_(("band", "tasdiq")))
                                    .order_by(Order.id.desc()).limit(10))).all()
            out.append({"kid": sid, "name": name, "coins": stu.coins, "free": free, "block": block or "",
                        "products": [{"id": p.id, "name": p.name, "coins": p.coins, "ok": p.coins <= free and not block}
                                     for p in prods],
                        "orders": [{"name": n, "st": ST.get(o.status, o.status)} for o, n in mine]})
        await s.commit()
    return web.json_response({"ok": True, "items": out}, headers={"Cache-Control": "no-store"})


async def order(req: web.Request) -> web.Response:
    from app.bot.market import place_order
    d, tg, par, kids, err = await _family(req)
    if err is not None:
        return err
    try:
        sid, pid = int(d.get("k")), int(d.get("p"))
    except (TypeError, ValueError):
        return OA._err("Sovg'ani tanlang", 400)
    r = await place_order(req.app["bot"], tg, sid, pid)
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "product": r["product"], "coins": r["coins"]})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/fam/home", home)
    app.router.add_post("/o/api/fam/cheque", cheque)
    app.router.add_post("/o/api/fam/hw", homework)
    app.router.add_post("/o/api/fam/rate", rating)
    app.router.add_post("/o/api/fam/shop", shop)
    app.router.add_post("/o/api/fam/order", order)
    app.router.add_post("/o/api/fam/mj/info", mj_info)
    app.router.add_post("/o/api/fam/mj/new", mj_new)
    app.router.add_post("/o/api/fam/mj/rate", mj_rate)
    app.router.add_get("/o/f", page)
