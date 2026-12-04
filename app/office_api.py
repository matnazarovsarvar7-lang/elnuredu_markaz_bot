"""Admin va rahbar: yangi arizalar (qiziquvchilar) Mini App ichida.

POST /o/api/off/leads — {init}: ochiq arizalar (yangi, bog'lanildi) + shu oy statistikasi
POST /o/api/off/find  — {init, q}: o'quvchi qidirish (ism + guruh; telefon yo'q)
POST /o/api/off/stu   — {init, sid}: o'quvchi kartasi (guruhlar, davomat, baho, coin); pul ma'lumoti faqat ruxsat bilan
POST /o/api/off/lead/new — {init, name, phone, subject?}: yangi ariza qo'shish (`leads.add_lead`)
POST /o/api/off/lead  — {init, id, st}: `leads.set_lead_status` (botdagi tugmalar bilan bir xil)

Telefon faqat admin/rahbarga, bosilsa qo'ng'iroq qilinadigan havola sifatida ko'rinadi.
"""
from __future__ import annotations

from aiohttp import web
from sqlalchemy import func, select

from app import family_api as F
from app import online_api as OA
from app import services as S
from app.db.models import Attendance, Enrollment, Group, Lead, Lesson, Student
from app.staff_api import role_of

OPEN = ("yangi", "boglanildi")


async def _office(req: web.Request):
    d, tg = await OA._cab_user(req)
    if not tg:
        return d, 0, OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
    if not who.staff or role_of(who.staff) not in ("admin", "rahbar"):
        return d, 0, OA._err("Bu bo'lim admin va rahbar uchun", 403)
    return d, tg, None


async def leads(req: web.Request) -> web.Response:
    d, tg, err = await _office(req)
    if err is not None:
        return err
    first = F._today().replace(day=1)
    async with OA.Session() as s:
        rows = (await s.execute(select(Lead).where(Lead.status.in_(OPEN)).order_by(Lead.created_at))).scalars().all()
        total = (await s.execute(select(func.count(Lead.id)).where(Lead.created_at >= first))).scalar() or 0
        conv = (await s.execute(select(func.count(Lead.id)).where(Lead.created_at >= first,
                                                                   Lead.status == "oquvchi"))).scalar() or 0
        items = [{"id": x.id, "name": x.child_name, "subject": x.subject or "", "phone": x.phone or "",
                  "st": x.status, "date": f"{x.created_at:%d.%m}" if x.created_at else ""} for x in rows]
    return web.json_response({"ok": True, "items": items, "month_total": total, "month_conv": conv},
                             headers={"Cache-Control": "no-store"})


ABS_DAYS = 14


async def abs_list(req: web.Request) -> web.Response:
    """Kelmaganlar (oxirgi 14 kun): sababi yo'qlari tepada. Admin/rahbar qo'ng'iroq qilib sabab va izoh yozadi."""
    from datetime import timedelta
    from sqlalchemy.orm import selectinload
    from app.bot.handlers import REASONS
    d, tg, err = await _office(req)
    if err is not None:
        return err
    since = F._today() - timedelta(days=ABS_DAYS)
    async with OA.Session() as s:
        rows = (await s.execute(
            select(Attendance, Lesson, Enrollment, Group).join(Lesson, Lesson.id == Attendance.lesson_id)
            .join(Enrollment, Enrollment.id == Attendance.enrollment_id).join(Group, Group.id == Lesson.group_id)
            .where(Attendance.mark == "y", Lesson.date >= since, Lesson.cancelled.is_not(True))
            .options(selectinload(Enrollment.student).selectinload(Student.parents))
            .order_by(Lesson.date.desc()))).all()
        items = []
        for a, les, e, g in rows:
            stu = e.student
            phones = [p.phone for p in stu.parents if p.phone] or ([stu.phone] if stu.phone else [])
            items.append({"aid": a.id, "name": stu.full_name, "group": g.name, "date": f"{les.date:%d.%m}", "iso": les.date.isoformat(),
                          "reason": a.absence_reason or "", "note": a.absence_note or "", "phones": phones[:2]})
    items.sort(key=lambda x: x["iso"], reverse=True)
    items.sort(key=lambda x: bool(x["reason"]))                  # sababi yo'qlar tepada, kunlar yangidan eskiga
    todo = sum(1 for x in items if not x["reason"])
    return web.json_response({"ok": True, "items": items, "todo": todo, "days": ABS_DAYS,
                              "reasons": [{"k": k, "v": v} for k, v in REASONS.items()]}, headers={"Cache-Control": "no-store"})


async def abs_set(req: web.Request) -> web.Response:
    """Sabab (tayyor ro'yxatdan) va/yoki erkin izoh yozish. Faqat «kelmadi» belgilangan yozuvga."""
    from app.bot.handlers import REASONS
    d, tg, err = await _office(req)
    if err is not None:
        return err
    try:
        aid = int(d.get("aid"))
    except (TypeError, ValueError):
        return OA._err("So'rov noto'g'ri", 400)
    code = str(d.get("reason") or "")
    note = " ".join(str(d.get("note") or "").split())[:300]
    if code and code not in REASONS:
        return OA._err("Sabab noto'g'ri", 400)
    if not code and not note:
        return OA._err("Sabab tanlang yoki izoh yozing", 400)
    async with OA.Session() as s:
        a = await s.get(Attendance, aid)
        if not a or a.mark != "y":
            return OA._err("Bu yozuv «kelmadi» emas", 404)
        who = await S.who_by_tg(s, tg)
        if code:
            a.absence_reason = REASONS[code]
        elif not a.absence_reason:
            a.absence_reason = REASONS["boshqa"]                # faqat izoh yozilsa ham sabab «Boshqa» bo'ladi
        if "note" in d:
            a.absence_note = note or None
        await S.audit(s, who.staff, "kelmadi_sabab", attendance_id=aid, reason=a.absence_reason, note=bool(note))
        await s.commit()
        out = {"reason": a.absence_reason, "note": a.absence_note or ""}
    return web.json_response({"ok": True, **out})


async def _card_staff(req: web.Request):
    """O'quvchi kartasini admin, moliya, rahbar ko'radi; pul ma'lumoti — moliya/rahbar yoki ruxsatli admin."""
    d, tg = await OA._cab_user(req)
    if not tg:
        return d, None, False, OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
        if not who.staff or role_of(who.staff) not in ("admin", "moliya", "rahbar"):
            return d, None, False, OA._err("Bu bo'lim admin, moliya va rahbar uchun", 403)
        role = role_of(who.staff)
        money = role in ("moliya", "rahbar")
        if role == "admin":
            money = False               # admin pul/qarz ma'lumotini ko'rmaydi
    return d, role, money, None


async def stu_find(req: web.Request) -> web.Response:
    d, role, money, err = await _card_staff(req)
    if err is not None:
        return err
    async with OA.Session() as s:
        found = await S.search_students(s, str(d.get("q") or ""))
        labels = await S.student_labels(s, found) if found else {}
        out = [{"sid": x.id, "name": x.full_name, "label": labels.get(x.id, x.full_name)} for x in found]
    return web.json_response({"ok": True, "items": out}, headers={"Cache-Control": "no-store"})


async def stu_card(req: web.Request) -> web.Response:
    d, role, money, err = await _card_staff(req)
    if err is not None:
        return err
    try:
        sid = int(d.get("sid"))
    except (TypeError, ValueError):
        return OA._err("O'quvchi topilmadi", 404)
    async with OA.Session() as s:
        stu = await s.get(Student, sid)
        if not stu:
            return OA._err("O'quvchi topilmadi", 404)
        v = await F.kid_view(s, stu, F._today())
    v.pop("today", None)
    if not money:
        v.pop("debt", None)
        v["groups"] = [{k: x[k] for k in ("e", "name", "days", "time", "room")} for x in v["groups"]]
    v["money"] = money
    return web.json_response({"ok": True, **v}, headers={"Cache-Control": "no-store"})


async def lead_new(req: web.Request) -> web.Response:
    from app.bot.leads import add_lead
    d, tg, err = await _office(req)
    if err is not None:
        return err
    r = await add_lead(req.app.get("bot"), tg, str(d.get("name") or ""), str(d.get("phone") or ""),
                       str(d.get("subject") or "") or None)
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "id": r["id"]})


async def lead_subjects(req: web.Request) -> web.Response:
    from app.db.models import Group
    d, tg, err = await _office(req)
    if err is not None:
        return err
    async with OA.Session() as s:
        subs = sorted({g.subject for g in (await s.execute(select(Group).where(Group.active))).scalars() if g.subject})
    return web.json_response({"ok": True, "subjects": subs}, headers={"Cache-Control": "no-store"})


async def lead(req: web.Request) -> web.Response:
    from app.bot.leads import set_lead_status
    d, tg, err = await _office(req)
    if err is not None:
        return err
    try:
        lid = int(d.get("id"))
    except (TypeError, ValueError):
        return OA._err("Ariza topilmadi", 404)
    r = await set_lead_status(tg, lid, str(d.get("st") or ""))
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True})


async def _anystaff(req: web.Request):
    d, tg = await OA._cab_user(req)
    if not tg:
        return d, 0, None, OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
    if not who.staff:
        return d, 0, None, OA._err("Bu bo'lim markaz xodimlari uchun", 403)
    return d, tg, who.staff.id, None


async def mj_list(req: web.Request) -> web.Response:
    """Shu xodim ko'radigan murojaatlar (botdagi «📨 Murojaatlar» bilan bir xil shart). Telefon ko'rsatilmaydi."""
    from datetime import timedelta
    from app.bot import murojaat as M
    from app.db.models import Murojaat, Parent, Staff, Student
    d, tg, sid, err = await _anystaff(req)
    if err is not None:
        return err
    async with OA.Session() as s:
        st = await s.get(Staff, sid)
        cond = M._mine(st)
        rows = list((await s.execute(select(Murojaat).where(cond).order_by(
            Murojaat.status != "yangi", Murojaat.id.desc()).limit(25))).scalars())
        out = []
        for r in rows:
            p = await s.get(Parent, r.parent_id) if r.parent_id else None
            stu = await s.get(Student, r.student_id) if r.student_id else None
            to = await s.get(Staff, r.to_staff_id) if r.to_staff_id else None
            who = (p.full_name if p and p.full_name else "Ota-ona" if p else "O'quvchi")
            if r.category == "xodim":
                sf = (await s.execute(select(Staff).where(Staff.tg_id == r.from_tg))).scalars().first()
                who = sf.full_name if sf else "Xodim"
            out.append({"id": r.id, "cat": M.CATS[r.category], "date": f"{(r.created_at + timedelta(hours=5)):%d.%m}",
                        "who": who,
                        "kid": stu.full_name if stu else "", "to": to.full_name if to else "",
                        "text": r.text or "", "file": bool(r.file_id), "st": r.status, "stl": M.ST[r.status],
                        "answer": r.answer or ""})
        mine = []
        if st.current_role != "rahbar":                      # o'zi rahbarga yozgan murojaatlar
            for r in (await s.execute(select(Murojaat).where(Murojaat.from_tg == tg, Murojaat.category == "xodim")
                                      .order_by(Murojaat.id.desc()).limit(10))).scalars():
                mine.append({"id": r.id, "date": f"{(r.created_at + timedelta(hours=5)):%d.%m}", "text": r.text or "",
                             "stl": M.ST[r.status], "answer": r.answer or ""})
        role = st.current_role
    return web.json_response({"ok": True, "items": out, "new": sum(1 for x in out if x["st"] == "yangi"),
                              "mine": mine, "can_write": role != "rahbar"}, headers={"Cache-Control": "no-store"})


async def mj_send(req: web.Request) -> web.Response:
    """Xodim → rahbarga murojaat (botdagi «🗣 Rahbarga yozish» bilan bir xil servis)."""
    from app.bot.murojaat import submit_staff_murojaat
    d, tg, sid, err = await _anystaff(req)
    if err is not None:
        return err
    r = await submit_staff_murojaat(req.app["bot"], tg, str(d.get("text") or ""))
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "id": r["id"]})


async def mj_answer(req: web.Request) -> web.Response:
    from app.bot.murojaat import answer_murojaat
    d, tg, sid, err = await _anystaff(req)
    if err is not None:
        return err
    try:
        mid = int(d.get("id"))
    except (TypeError, ValueError):
        return OA._err("Murojaat topilmadi", 404)
    r = await answer_murojaat(req.app["bot"], tg, mid, str(d.get("text") or ""))
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/off/leads", leads)
    app.router.add_post("/o/api/off/abs", abs_list)
    app.router.add_post("/o/api/off/abs/set", abs_set)
    app.router.add_post("/o/api/off/lead", lead)
    app.router.add_post("/o/api/off/lead/new", lead_new)
    app.router.add_post("/o/api/off/lead/subjects", lead_subjects)
    app.router.add_post("/o/api/off/find", stu_find)
    app.router.add_post("/o/api/off/stu", stu_card)
    app.router.add_post("/o/api/off/mj", mj_list)
    app.router.add_post("/o/api/off/mj/answer", mj_answer)
    app.router.add_post("/o/api/off/mj/send", mj_send)
