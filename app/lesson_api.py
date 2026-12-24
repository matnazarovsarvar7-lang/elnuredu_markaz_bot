"""O'qituvchi davomati Mini App ichida (botdagi «📋 Bugungi darslar» bilan bir xil mantiq).

POST /o/api/st/att/open — {init, g}: bugungi dars ro'yxati (o'quvchi ismi va belgisi; telefon yo'q)
POST /o/api/st/att/save — {init, g, marks:{enrollment_id: k|l|y}}: `handlers.submit_attendance` (coin, audit, adminga xabar)

Keyingi qadamlar (davomatdan keyin): /o/api/st/les/state, hw/check, hw/send, hw/none, end — botdagi
`homework.send_homework`, `homework.set_no_homework`, `cash.end_lesson` bilan bir xil servislar.

Faqat o'z guruhi (rahbar — hammasi), faqat bugungi dars, faqat bir marta (keyin tuzatish botda).
"""
from __future__ import annotations

from aiohttp import web
from sqlalchemy import select

from app import family_api as F
from app import online_api as OA
from app import services as S
from app.db.models import Attendance, Lesson
from app.staff_api import role_of

WHO = ("oqituvchi", "yordamchi", "rahbar")


async def _ctx(req: web.Request):
    """(data, tg, staff, group, err) — guruh shu xodimniki va bugun darsi bor bo'lsagina."""
    d, tg = await OA._cab_user(req)
    if not tg:
        return d, 0, None, None, OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
        st = who.staff
        if not st or role_of(st) not in WHO:
            return d, tg, None, None, OA._err("Bu amal o'qituvchi uchun", 403)
        try:
            gid = int(d.get("g"))
        except (TypeError, ValueError):
            return d, tg, None, None, OA._err("Guruh topilmadi", 404)
        mine = S.todays_groups(await S.teacher_groups(s, st, role_of(st)), F._today())
        g = next((x for x in mine if x.id == gid), None)
        if not g:
            return d, tg, None, None, OA._err("Bu guruhda bugun sizning darsingiz yo'q", 403)
    return d, tg, st, g, None


async def att_open(req: web.Request) -> web.Response:
    d, tg, st, g, err = await _ctx(req)
    if err is not None:
        return err
    t = F._today()
    async with OA.Session() as s:
        les = (await s.execute(select(Lesson).where(Lesson.group_id == g.id, Lesson.date == t))).scalar_one_or_none()
        roster, frozen = await S.attendance_roster(s, g.id, t)        # muzlatilganlar ham: qaytsa belgilash uchun
        marks = {}
        if les:
            marks = {a.enrollment_id: a.mark for a in (await s.execute(
                select(Attendance).where(Attendance.lesson_id == les.id))).scalars() if a.mark}
        done = bool(les and les.confirmed_at)
        prev = (await s.execute(select(Lesson).where(Lesson.group_id == g.id, Lesson.date < t, Lesson.homework_at.is_not(None))
                                .order_by(Lesson.date.desc()).limit(1))).scalar_one_or_none()
        if prev and prev.no_homework_reason:
            prev = None                      # oldingi darsda vazifa berilmagan — tekshiriladigan narsa yo'q
        return web.json_response({
            "ok": True, "group": g.name, "date": f"{t:%d.%m.%Y}", "done": done,
            "prev": f"{prev.date:%d.%m}" if prev else "", "prev_text": (prev.homework_text or "")[:120] if prev else "",
            "cancelled": bool(les and les.cancelled), "ended": bool(les and les.ended_at),
            "frozen": len(frozen),
            "rows": [{"e": e.id, "name": e.student.full_name, "f": e.id in frozen,
                      "m": marks.get(e.id, "z" if e.id in frozen else "k")} for e in roster]},
            headers={"Cache-Control": "no-store"})


async def att_save(req: web.Request) -> web.Response:
    from app.bot.handlers import submit_attendance
    d, tg, st, g, err = await _ctx(req)
    if err is not None:
        return err
    t = F._today()
    raw = d.get("marks")
    if not isinstance(raw, dict):
        return OA._err("Belgilar yo'q", 400)
    async with OA.Session() as s:
        les = await S.get_or_create_lesson(s, g.id, t)
        await s.commit()
        if les.cancelled:
            return OA._err("Bu dars bekor qilingan", 409)
        if les.confirmed_at:
            return OA._err("Davomat allaqachon olingan. Tuzatish botda.", 409)
        rows, frozen = await S.attendance_roster(s, g.id, t)
        roster = {e.id for e in rows}
        lid = les.id
    marks = {}
    try:
        for k, v in raw.items():
            if int(k) in roster and v in ("k", "l", "y"):
                marks[int(k)] = v
    except (TypeError, ValueError):
        return OA._err("Belgilar noto'g'ri", 400)
    for e in roster - frozen:             # belgilanmaganlar — «keldi» (botdagi standart); muzlatilganlar — faqat qaytsa belgilanadi
        marks.setdefault(e, "k")
    for e in frozen:                      # muzlatilganga «kelmadi» yozilmaydi (faqat k/l — muzlatishni tugatadi)
        if marks.get(e) == "y":
            marks.pop(e)
    if not marks and not frozen:
        return OA._err("Guruhda faol o'quvchi yo'q", 409)
    r = await submit_attendance(req.app["bot"], tg, lid, marks)
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "counts": r["counts"], "returned": r.get("returned", [])})


async def _lesson(req: web.Request, need_att: bool = True):
    """(data, tg, group, lesson_id, err) — dars bugun, bekor emas, davomat olingan bo'lsagina."""
    d, tg, st, g, err = await _ctx(req)
    if err is not None:
        return d, tg, None, 0, err
    async with OA.Session() as s:
        les = (await s.execute(select(Lesson).where(Lesson.group_id == g.id, Lesson.date == F._today()))).scalar_one_or_none()
    if not les or les.cancelled:
        return d, tg, g, 0, OA._err("Bugungi dars topilmadi yoki bekor qilingan", 409)
    if need_att and not les.confirmed_at:
        return d, tg, g, 0, OA._err("Avval davomatni oling", 409)
    return d, tg, g, les.id, None


async def les_state(req: web.Request) -> web.Response:
    """Davomatdan keyingi qadamlar: oldingi vazifa tekshiruvi, yangi vazifa, «Dars tugadi»."""
    from app.bot.cash import _present
    d, tg, g, lid, err = await _lesson(req)
    if err is not None:
        return err
    async with OA.Session() as s:
        les = await s.get(Lesson, lid)
        present = await _present(s, lid)
        prev = (await s.execute(select(Lesson).where(Lesson.group_id == g.id, Lesson.date < les.date,
                                                    Lesson.homework_at.is_not(None))
                                .order_by(Lesson.date.desc()).limit(1))).scalar_one_or_none()
        checked = any(a.homework is not None for a, _ in present)
        need = bool(prev and not prev.no_homework_reason and present and not checked)
        text = (les.homework_text or "")
        given = bool(les.homework_text or les.homework_file_id or les.homework_files or les.homework_parts)
        from app.bot.homework import _part_ids
        taken = _part_ids(les)
        roster = await S.group_roster(s, g.id, les.date)
        parts = [{"title": p.get("title") or "", "n": len(p.get("students", [])), "text": (p.get("text") or "(faylda)")[:60]}
                 for p in (les.homework_parts or [])]
        return web.json_response({
            "ok": True, "group": g.name, "ended": bool(les.ended_at),
            "roster": [{"e": e.id, "name": e.student.full_name} for e in roster if e.id not in taken],
            "parts": parts,
            "check": {"need": need, "prev": f"{prev.date:%d.%m}" if prev else "",
                      "rows": [{"e": a.enrollment_id, "name": n, "m": "done"} for a, n in present] if need else []},
            "hw": {"given": given, "text": text[:300], "none": les.no_homework_reason or "",
                   "parts": bool(les.homework_parts)},
            "people": [{"a": a.id, "name": n, "left": bool(a.left_at)} for a, n in present]},
            headers={"Cache-Control": "no-store"})


async def hw_check(req: web.Request) -> web.Response:
    d, tg, g, lid, err = await _lesson(req)
    if err is not None:
        return err
    raw = d.get("marks")
    if not isinstance(raw, dict):
        return OA._err("Belgilar yo'q", 400)
    async with OA.Session() as s:
        from app.bot.cash import _present
        present = await _present(s, lid)
        if any(a.homework is not None for a, _ in present):
            return OA._err("Vazifa tekshiruvi allaqachon saqlangan. Tuzatish botda.", 409)
        ids = {a.enrollment_id for a, _ in present}
        marks = {}
        try:
            for k, v in raw.items():
                if int(k) in ids and v in ("done", "part", "none"):
                    marks[int(k)] = v
        except (TypeError, ValueError):
            return OA._err("Belgilar noto'g'ri", 400)
        for e in ids:
            marks.setdefault(e, "done")
        who = await S.who_by_tg(s, tg)
        les = await s.get(Lesson, lid)
        await S.save_homework(s, les, marks, who.staff)
        await s.commit()
    return web.json_response({"ok": True})


async def hw_send(req: web.Request) -> web.Response:
    """Yangi uy vazifasi: matn va/yoki 5 tagacha rasm/PDF (yuklash tokenlari bilan)."""
    from app import upload_api as UP
    from app.bot.homework import API_WAIT, send_homework
    from app.bot.notify import DOC
    d, tg, g, lid, err = await _lesson(req)
    if err is not None:
        return err
    text = str(d.get("text") or "").strip()
    tokens = d.get("tokens") or []
    if not isinstance(tokens, list) or len(tokens) > 5:
        return OA._err("Ko'pi bilan 5 ta fayl biriktiring", 400)
    if not text and not tokens:
        return OA._err("Vazifa matnini yozing yoki fayl biriktiring", 400)
    if len(text) > 900:
        return OA._err("Matn juda uzun (900 belgidan oshmasin)", 400)
    got = []
    for tk in tokens:
        v = UP.take(tg, str(tk))
        if not v:
            for back in got:                                   # xato bo'lsa, olinganlarini qaytaramiz
                UP.give_back(tg, back[0], back[1], back[2])
            return OA._err("Fayl eskirgan. Qaytadan yuklang.", 410)
        got.append((str(tk), v[0], v[1]))
    files = [["doc", fid[len(DOC):]] if fid.startswith(DOC) else ["photo", fid] for _, fid, _ in got]
    r = await send_homework(req.app["bot"], tg, lid, text or None, files, wait=API_WAIT)
    if r.get("err"):
        for back in got:
            UP.give_back(tg, back[0], back[1], back[2])
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "sent": r["sent"], "missing": r["missing"], "pending": r["pending"]})


async def hw_part(req: web.Request) -> web.Response:
    """Kichik guruh vazifasi: {g, students:[enrollment_id], text, tokens} — botdagi `send_part_homework`."""
    from app import upload_api as UP
    from app.bot.homework import API_WAIT, send_part_homework
    from app.bot.notify import DOC
    d, tg, g, lid, err = await _lesson(req)
    if err is not None:
        return err
    try:
        students = [int(x) for x in (d.get("students") or [])]
    except (TypeError, ValueError):
        return OA._err("Tanlov noto'g'ri", 400)
    text = str(d.get("text") or "").strip()
    tokens = d.get("tokens") or []
    if not students:
        return OA._err("Kamida bitta o'quvchini belgilang", 400)
    if not isinstance(tokens, list) or len(tokens) > 5:
        return OA._err("Ko'pi bilan 5 ta fayl biriktiring", 400)
    if not text and not tokens:
        return OA._err("Vazifa matnini yozing yoki fayl biriktiring", 400)
    if len(text) > 900:
        return OA._err("Matn juda uzun (900 belgidan oshmasin)", 400)
    got = []
    for tk in tokens:
        v = UP.take(tg, str(tk))
        if not v:
            for back in got:
                UP.give_back(tg, back[0], back[1], back[2])
            return OA._err("Fayl eskirgan. Qaytadan yuklang.", 410)
        got.append((str(tk), v[0], v[1]))
    files = [["doc", fid[len(DOC):]] if fid.startswith(DOC) else ["photo", fid] for _, fid, _ in got]
    r = await send_part_homework(req.app["bot"], tg, lid, students, text or None, files, wait=API_WAIT)
    if r.get("err"):
        for back in got:
            UP.give_back(tg, back[0], back[1], back[2])
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "n": r["n"], "sent": r["sent"], "missing": r["missing"], "rest": r["rest"],
                              "pending": r["pending"]})


async def hw_none(req: web.Request) -> web.Response:
    from app.bot.homework import set_no_homework
    d, tg, g, lid, err = await _lesson(req)
    if err is not None:
        return err
    r = await set_no_homework(tg, lid, str(d.get("code") or ""))
    if r.get("err"):
        return OA._err(r["err"], 400)
    return web.json_response({"ok": True, "reason": r["reason"]})


async def lesson_end(req: web.Request) -> web.Response:
    from app.bot.cash import _present, end_lesson
    d, tg, g, lid, err = await _lesson(req)
    if err is not None:
        return err
    ids = d.get("ids")
    sel = None
    async with OA.Session() as s:
        present = {a.id for a, _ in await _present(s, lid)}
    if ids is not None:
        try:
            sel = {int(x) for x in ids} & present
        except (TypeError, ValueError):
            return OA._err("Tanlov noto'g'ri", 400)
        if not sel:
            return OA._err("Kamida bitta o'quvchini belgilang", 400)
    if not present:
        return OA._err("Darsda o'quvchi yo'q", 409)
    r = await end_lesson(req.app["bot"], lid, sel)
    return web.json_response({"ok": True, "sent": r["sent"], "rest": r["rest"], "early": r["early"]})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/st/att/open", att_open)
    app.router.add_post("/o/api/st/att/save", att_save)
    app.router.add_post("/o/api/st/les/state", les_state)
    app.router.add_post("/o/api/st/hw/check", hw_check)
    app.router.add_post("/o/api/st/hw/send", hw_send)
    app.router.add_post("/o/api/st/hw/part", hw_part)
    app.router.add_post("/o/api/st/hw/none", hw_none)
    app.router.add_post("/o/api/st/end", lesson_end)
