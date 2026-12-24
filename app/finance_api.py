"""Moliya va rahbar: to'lov kiritish va qarzdorlar — Mini App ichida (botdagi «💵 To'lov kiritish» bilan bir xil servis).

POST /o/api/fin/find    — {init, q}: o'quvchi qidirish (ism + guruh + ota-ona tel. oxirgi 4 raqami, to'liq telefon yo'q)
POST /o/api/fin/student — {init, sid}: shu oydagi qarz, guruhlar bo'yicha; ketgan guruhdan eski qarz
POST /o/api/fin/join    — {init, eid, date}: guruhga qo'shilgan sanani tuzatish (oy hisobi shu sanadan; masalan oy boshidan)
POST /o/api/fin/attpay  — {init, eid, on}: shu oy to'lovi faqat kelgan kunlari uchun (yoki odatdagiga qaytarish)
POST /o/api/fin/setfee  — {init, eid, amount | null}: shu oy summasini qo'lda belgilash (null — avtomatik hisob)
POST /o/api/fin/pay     — {init, sid, eid?, amount, method}: `payments.enter_payment` (naqd/rahbar kartasi — tasdiq;
                          moliyaning kartasi — rahbar tasdig'iga). Takroriy bosishdan himoya (60 soniya).
POST /o/api/fin/pay/undo — {init, pid}: o'z to'lovini 15 daqiqa ichida bekor qilish (`payments.undo_own_payment`)
POST /o/api/fin/close — {init, counted}: kunlik kassani yopish (`cash.close_cash`); holat — /fin/ho/info ichida `close`
POST /o/api/fin/debts   — {init}: qarzdorlar (rahbar — doim; moliya — oyning 25-sanasidan keyin; admin — hech qachon)
"""
from __future__ import annotations

from datetime import date, timedelta

from aiohttp import web
from sqlalchemy import select

from app import family_api as F
from app import online_api as OA
from app import services as S
from app.db.models import Enrollment, Group, Payment, Staff, Student
from app.staff_api import role_of


async def _staff(req: web.Request, roles: tuple[str, ...]):
    d, tg = await OA._cab_user(req)
    if not tg:
        return d, 0, None, OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
    if not who.staff or role_of(who.staff) not in roles:
        return d, tg, None, OA._err("Bu amal moliya yoki rahbar uchun", 403)
    return d, tg, role_of(who.staff), None


def _tail(label: str) -> str:
    return label.split("☎")[-1].strip() if "☎" in label else ""


STATUS_UZ = {"tasdiq": "Qabul qilingan", "kutilmoqda": "Tasdiq kutmoqda", "rad": "Rad etilgan"}


def entered_label(roles, name) -> str:
    r = str(roles or "")
    return "Rahbar" if "rahbar" in r else "Moliya" if "moliya" in r else "Admin" if name else "—"


async def pay_rows(s, *conds, limit: int = 400) -> list[dict]:
    """To'lovlar ro'yxati (yangisi tepada). Bir to'lov bir necha guruhga bo'lingan bo'lsa (batch) — bitta qator."""
    from datetime import timedelta
    rows = (await s.execute(
        select(Payment, Student.id, Student.full_name, Group.name, Staff.full_name, Staff.roles)
        .join(Enrollment, Enrollment.id == Payment.enrollment_id).join(Student, Student.id == Enrollment.student_id)
        .join(Group, Group.id == Enrollment.group_id).outerjoin(Staff, Staff.id == Payment.entered_by)
        .where(Payment.void_of.is_(None), *conds)
        .order_by(Payment.paid_date.desc(), Payment.created_at.desc(), Payment.id.desc()).limit(limit))).all()
    out: dict = {}
    for p, sid, sn, gn, an, roles in rows:
        key = (sid, p.batch) if p.batch else ("p", p.id)
        x = out.get(key)
        if x:
            x["amount"] += p.amount
            if gn not in x["groups"]:
                x["groups"].append(gn)
            continue
        out[key] = {"pid": p.id, "sid": sid, "student": sn, "groups": [gn], "amount": p.amount, "method": p.method,
                    "month": p.month, "date": f"{p.paid_date:%d.%m.%Y}",
                    "time": (p.created_at + timedelta(hours=5)).strftime("%H:%M") if p.created_at else "",
                    "status": "bekor" if p.voided_at else p.status,
                    "status_uz": "Bekor qilingan" if p.voided_at else STATUS_UZ.get(p.status, p.status),
                    "by": entered_label(roles, an)}
    return list(out.values())


async def pays(req: web.Request) -> web.Response:
    """Sana (yoki sanalar oralig'i) bo'yicha to'lovlar: kim, qancha, qaysi usulda, kim kiritgan."""
    d, tg, role, err = await _staff(req, ("moliya", "rahbar"))
    if err is not None:
        return err
    t = F._today()
    try:
        d1 = date.fromisoformat(str(d.get("d1") or t.isoformat()))
        d2 = date.fromisoformat(str(d.get("d2") or d1.isoformat()))
    except ValueError:
        return OA._err("Sana noto'g'ri", 400)
    if d2 < d1:
        d1, d2 = d2, d1
    if (d2 - d1).days > 92:
        return OA._err("Oralig'i 3 oydan oshmasin", 400)
    q = str(d.get("q") or "").strip()
    conds = [Payment.paid_date >= d1, Payment.paid_date <= d2]
    if q:
        conds.append(Student.full_name.ilike(f"%{q}%"))
    async with OA.Session() as s:
        items = await pay_rows(s, *conds)
    ok = [x for x in items if x["status"] == "tasdiq"]
    by: dict[str, int] = {}
    for x in ok:
        by[x["method"]] = by.get(x["method"], 0) + x["amount"]
    return web.json_response({"ok": True, "d1": d1.isoformat(), "d2": d2.isoformat(), "items": items,
                              "n": len(ok), "total": sum(x["amount"] for x in ok), "by_method": by,
                              "waiting": sum(1 for x in items if x["status"] == "kutilmoqda")},
                             headers={"Cache-Control": "no-store"})


async def find(req: web.Request) -> web.Response:
    d, tg, role, err = await _staff(req, ("moliya", "rahbar"))
    if err is not None:
        return err
    async with OA.Session() as s:
        found = await S.search_students(s, str(d.get("q") or ""))
        labels = await S.student_labels(s, found) if found else {}
        out = [{"sid": x.id, "name": x.full_name, "label": labels.get(x.id, x.full_name)} for x in found]
    return web.json_response({"ok": True, "items": out}, headers={"Cache-Control": "no-store"})


async def student(req: web.Request) -> web.Response:
    d, tg, role, err = await _staff(req, ("moliya", "rahbar"))
    if err is not None:
        return err
    try:
        sid = int(d.get("sid"))
    except (TypeError, ValueError):
        return OA._err("O'quvchi topilmadi", 404)
    t = F._today()
    async with OA.Session() as s:
        stu = await s.get(Student, sid)
        if not stu:
            return OA._err("O'quvchi topilmadi", 404)
        sd = await S.student_debt(s, sid, t.year, t.month)
        old = await S.left_debts(s, sid, before=date(t.year, t.month, 1))
        label = (await S.student_labels(s, [stu])).get(sid, "")
        hist = await pay_rows(s, Enrollment.student_id == sid, limit=60)
        join_info = {}
        for p in sd.parts:
            e = p.enrollment
            mid = (e.join_date.year, e.join_date.month) == (t.year, t.month) and e.join_date.day > 1
            join_info[e.id] = {"join": f"{e.join_date:%d.%m.%Y}", "join_iso": e.join_date.isoformat(),
                               "mid": mid, "fee": await S.enrollment_fee(s, e, t.year, t.month),
                               "by_att": list(p.by_att) if p.by_att else None, "manual": p.manual, "hol": p.hol_days,
                               "net": S.net_amount(e, await S.enrollment_fee(s, e, t.year, t.month)),
                               "can_edit": e.discount_kind not in ("ijtimoiy", "qarindosh")}
        await s.commit()
        return web.json_response({
            "ok": True, "name": stu.full_name, "tail": _tail(label), "month": f"{t:%m.%Y}", "debt": sd.debt,
            "parts": [{"e": p.enrollment.id, "g": p.enrollment.group.name, "payable": p.payable, "debt": p.debt,
                       "paid": p.paid, "state": p.state[0], "why": p.state[1],
                       "waived": p.waived, "base": p.base, **join_info[p.enrollment.id]}
                      for p in sd.parts],
            "old": [{"e": x.enrollment.id, "g": x.enrollment.group.name,
                     "left": f"{x.enrollment.left_date:%d.%m.%Y}", "debt": x.debt} for x in old],
            "history": hist},
            headers={"Cache-Control": "no-store"})


async def set_join(req: web.Request) -> web.Response:
    """Qo'shilgan sanani tuzatish (moliya, rahbar). Oy hisobi qo'shilgan sanadan mutanosib hisoblanadi — o'quvchi aslida
    oy boshidan kelgan bo'lsa, sanani 1-ga qo'yish to'liq oylik narxni qaytaradi. Audit yoziladi, moliya qilsa rahbarga xabar."""
    from app.bot.notify import send
    d, tg, role, err = await _staff(req, ("moliya", "rahbar"))
    if err is not None:
        return err
    try:
        eid, new = int(d.get("eid")), date.fromisoformat(str(d.get("date"))[:10])
    except (TypeError, ValueError):
        return OA._err("Sana noto'g'ri", 400)
    t = F._today()
    if new > t:
        return OA._err("Kelajakdagi sana bo'lmaydi", 400)
    if new < date(t.year, t.month, 1) - timedelta(days=366):
        return OA._err("Sana juda eski", 400)
    async with OA.Session() as s:
        e = await s.get(Enrollment, eid)
        if not e or not e.active:
            return OA._err("Guruh topilmadi", 404)
        if new == e.join_date:
            return web.json_response({"ok": True, "same": True})
        prev = (await s.execute(select(Enrollment.left_date).where(
            Enrollment.student_id == e.student_id, Enrollment.group_id == e.group_id, Enrollment.id != e.id,
            Enrollment.left_date.is_not(None)))).scalars().all()
        if any(x and x >= new for x in prev):
            return OA._err("Bu sanada o'quvchi shu guruhdan chiqib ketgan edi — keyinroq sana tanlang", 409)
        clash = (await s.execute(select(Enrollment.id).where(
            Enrollment.student_id == e.student_id, Enrollment.group_id == e.group_id, Enrollment.join_date == new,
            Enrollment.id != e.id))).first()
        if clash:
            return OA._err("Bu sana bilan boshqa yozuv bor", 409)
        st = (await S.who_by_tg(s, tg)).staff
        stu = await s.get(Student, e.student_id)
        g = await s.get(Group, e.group_id)
        old = e.join_date
        e.join_date = new
        await S.audit(s, st, "qoshilgan_sana", student=stu.full_name, group=g.name, old=old.isoformat(), new=new.isoformat())
        await s.commit()
        sd = await S.student_debt(s, e.student_id, t.year, t.month)
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id and x.tg_id != tg] if role != "rahbar" else []
        actor = st.full_name
    for b in bosses:
        await send(req.app["bot"], b, f"📅 {stu.full_name} · {g.name}: qo'shilgan sana {old:%d.%m.%Y} → {new:%d.%m.%Y} "
                                      f"({actor}). Shu oy qarzi endi: {S.fmt_som(sd.debt)}.")
    return web.json_response({"ok": True, "debt": sd.debt})


async def att_pay(req: web.Request) -> web.Response:
    """{eid, on}: shu oy to'lovini faqat kelgan kunlari bo'yicha hisoblash (moliya, rahbar). Moliya qilsa — rahbarga xabar."""
    from sqlalchemy.orm import selectinload
    from app.bot.notify import send
    d, tg, role, err = await _staff(req, ("moliya", "rahbar"))
    if err is not None:
        return err
    try:
        eid = int(d.get("eid"))
    except (TypeError, ValueError):
        return OA._err("Guruh topilmadi", 404)
    on = bool(d.get("on"))
    t = F._today()
    async with OA.Session() as s:
        e = (await s.execute(select(Enrollment).where(Enrollment.id == eid)
                             .options(selectinload(Enrollment.group), selectinload(Enrollment.student)))).scalar_one_or_none()
        if not e:
            return OA._err("Guruh topilmadi", 404)
        st = (await S.who_by_tg(s, tg)).staff
        await S.set_att_pay(s, st, e, t.year, t.month, on)
        await s.commit()
        ms = await S.month_status(s, e, t.year, t.month)
        sd = await S.student_debt(s, e.student_id, t.year, t.month)
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id and x.tg_id != tg] if role != "rahbar" else []
        name, gname, actor = e.student.full_name, e.group.name, st.full_name
    for b in bosses:
        await send(req.app["bot"], b, f"💵 {name} · {gname}: {t:%m.%Y} to'lovi "
                                      + ("faqat kelgan kunlari uchun hisoblanadi" if on else "odatdagi hisobga qaytarildi")
                                      + f" ({actor}). Bu oy: {S.fmt_som(ms.payable)}.")
    return web.json_response({"ok": True, "debt": sd.debt, "payable": ms.payable})


async def set_fee(req: web.Request) -> web.Response:
    """{eid, amount | null}: shu oy to'lov summasini qo'lda belgilash — `fee_edit.edit_month_amount` (bot bilan bir xil)."""
    from app.bot.fee_edit import edit_month_amount
    d, tg, role, err = await _staff(req, ("moliya", "rahbar"))
    if err is not None:
        return err
    try:
        eid = int(d.get("eid"))
        amount = None if d.get("amount") is None else int(d["amount"])
    except (TypeError, ValueError):
        return OA._err("Summa noto'g'ri", 400)
    r = await edit_month_amount(req.app["bot"], tg, eid, amount)
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, **{k: r[k] for k in ("old", "payable", "paid", "debt", "over")}})


async def pay(req: web.Request) -> web.Response:
    from app.bot.payments import enter_payment, month_key
    d, tg, role, err = await _staff(req, ("moliya", "rahbar"))
    if err is not None:
        return err
    try:
        sid, amount = int(d.get("sid")), int(d.get("amount"))
    except (TypeError, ValueError):
        return OA._err("Summa noto'g'ri", 400)
    method = str(d.get("method") or "")
    t = F._today()
    eid = d.get("eid")
    async with OA.Session() as s:
        stu = await s.get(Student, sid)
        if not stu:
            return OA._err("O'quvchi topilmadi", 404)
        month, mode = month_key(t), "all"
        if eid is not None:
            try:
                e = await s.get(Enrollment, int(eid))
            except (TypeError, ValueError):
                return OA._err("Guruh topilmadi", 404)
            if not e or e.student_id != sid:
                return OA._err("Guruh topilmadi", 404)
            mode = "one"
            if not e.active and e.left_date and month_key(e.left_date) != month:
                month = month_key(e.left_date)        # ketgan oyi hisobiga (botdagidek)
        name = stu.full_name
    data = {"mode": mode, "sid": sid, "eid": int(eid) if eid is not None else None, "amount": amount,
            "method": method, "paid": t.isoformat(), "month": month, "name": name,
            "incl": bool(d.get("incl")) and eid is None}
    r = await enter_payment(req.app["bot"], tg, data, dedupe=True)
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "pid": r.get("pid"), "pending": r["pending"], "debt": r["debt"], "closed": r["closed"],
                              "items": [{"g": g, "a": a} for g, a in r["items"]]})


async def pay_undo(req: web.Request) -> web.Response:
    """Xato kiritilgan to'lovni 15 daqiqa ichida kirituvchining o'zi bekor qiladi: `payments.undo_own_payment`."""
    from app.bot.payments import undo_own_payment
    d, tg, role, err = await _staff(req, ("moliya", "rahbar"))
    if err is not None:
        return err
    try:
        pid = int(d.get("pid"))
    except (TypeError, ValueError):
        return OA._err("To'lov topilmadi", 404)
    r = await undo_own_payment(req.app["bot"], tg, pid)
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "sid": r["sid"]})


async def debts(req: web.Request) -> web.Response:
    d, tg, role, err = await _staff(req, ("moliya", "rahbar"))
    if err is not None:
        return err
    t = F._today()
    okay, why = S.debt_list_state(role, t)
    if not okay:
        return OA._err(why, 403)
    async with OA.Session() as s:
        items = await S.student_debtors(s, t.year, t.month)
        old = await S.left_debts(s, before=date(t.year, t.month, 1))
        out = [{"name": x.student.full_name, "g": ", ".join(p.enrollment.group.name for p in x.parts), "debt": x.debt}
               for x in items]
        left = [{"name": x.enrollment.student.full_name, "g": x.enrollment.group.name,
                 "left": f"{x.enrollment.left_date:%d.%m.%Y}", "debt": x.debt} for x in old]
        await s.commit()
    total = sum(x["debt"] for x in out) + sum(x["debt"] for x in left)
    return web.json_response({"ok": True, "month": f"{t:%m.%Y}", "items": out, "old": left,
                              "total": total}, headers={"Cache-Control": "no-store"})


async def exp_info(req: web.Request) -> web.Response:
    from app.bot.finance import categories
    from app.bot.vault import boss_balance, card_balance, petty_balance
    d, tg, role, err = await _staff(req, ("moliya", "rahbar"))
    if err is not None:
        return err
    async with OA.Session() as s:
        cats = await categories(s)
        pb = await petty_balance(s)
        bb, cb = (await boss_balance(s), await card_balance(s)) if role == "rahbar" else (None, None)
    return web.json_response({"ok": True, "role": role, "cats": cats, "petty": pb, "boss": bb, "card": cb},
                             headers={"Cache-Control": "no-store"})


async def exp_save(req: web.Request) -> web.Response:
    """Xarajat kiritish: chek rasmi (token) yoki «chek yo'q» (nochek=true). `finance.enter_expense`."""
    from app import upload_api as UP
    from app.bot.finance import enter_expense
    d, tg, role, err = await _staff(req, ("moliya", "rahbar"))
    if err is not None:
        return err
    try:
        amount = int(d.get("amount"))
    except (TypeError, ValueError):
        return OA._err("Summa noto'g'ri", 400)
    note = str(d.get("note") or "").strip()
    if len(note) < 3:
        return OA._err("Izohni yozing (nima olindi, kimdan)", 400)
    fid = None
    token = str(d.get("token") or "")
    if token:
        got = UP.take(tg, token)
        if not got:
            return OA._err("Chek rasmi eskirgan. Qaytadan yuklang.", 410)
        fid = got[0]
    elif not d.get("nochek"):
        return OA._err("Chek rasmini yuklang yoki «chek yo'q» ni belgilang", 400)
    from datetime import datetime, timedelta
    from app.db.models import Expense, Staff
    async with OA.Session() as s:            # ikki marta bosishdan himoya: 60 soniyada xuddi shunday xarajat
        me = (await s.execute(select(Staff.id).where(Staff.tg_id == tg))).scalars().first()
        dup = (await s.execute(select(Expense.id).where(
            Expense.by_id == me, Expense.amount == amount, Expense.note == note,
            Expense.created_at >= datetime.utcnow() - timedelta(seconds=60)))).first()
    if dup:
        return OA._err("Shu xarajat hozirgina kiritilgan. Qayta kiritishdan oldin 1 daqiqa kuting.", 409)
    r = await enter_expense(req.app["bot"], tg, str(d.get("cat") or ""), amount, note, str(d.get("method") or "naqd"), fid)
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "status": r["status"], "need": r["need"], "left": r["left"]})


async def ho_info(req: web.Request) -> web.Response:
    """Moliya: topshirish mumkin bo'lgan summa va rahbar hali tasdiqlamagan topshirishlar."""
    from app.bot.cash import _pending, close_info, expected_cash
    d, tg, role, err = await _staff(req, ("moliya",))
    if err is not None:
        return err
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
        exp = await expected_cash(s)
        pend = [h for h in await _pending(s) if h.by_id == who.staff.id]
        ci = await close_info(tg)
        return web.json_response({"ok": True, "expected": exp, "close": ci, "pending": [
            {"id": h.id, "amount": h.amount, "to": h.to_kind, "at": f"{h.created_at:%d.%m %H:%M}"} for h in pend]},
            headers={"Cache-Control": "no-store"})


async def ho_send(req: web.Request) -> web.Response:
    """Kassani topshirish: `cash.send_handover` (bankka — kvitansiya rasmi tokeni bilan)."""
    from app import upload_api as UP
    from app.bot.cash import send_handover
    d, tg, role, err = await _staff(req, ("moliya",))
    if err is not None:
        return err
    try:
        amount = int(d.get("amount"))
    except (TypeError, ValueError):
        return OA._err("Summa noto'g'ri", 400)
    to = str(d.get("to") or "")
    fid = None
    if to == "bank":
        got = UP.take(tg, str(d.get("token") or ""))
        if not got:
            return OA._err("Kvitansiya rasmini yuklang (yoki eskirgan — qaytadan yuklang)", 410)
        fid = got[0]
    r = await send_handover(req.app["bot"], tg, amount, to, fid)
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "left": r["left"]})


async def boss_take(req: web.Request) -> web.Response:
    """Rahbar moliya kassasidagi naqdni olganini qayd etadi: kassa shuncha kamayadi (hammasi olinsa — 0).
    Moliya topshirmasdan rahbar pulni o'zi olgan holatlar uchun; moliyaga xabar boradi, audit yoziladi."""
    from app.bot.cash import expected_cash, utcnow
    from app.bot.notify import send
    from app.db.models import CashHandover
    d, tg = await OA._cab_user(req)
    if not tg:
        return OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
        if not who.staff or "rahbar" not in who.staff.role_list():
            return OA._err("Faqat rahbar", 403)
        exp = await expected_cash(s) or 0
        try:
            amount = int(d.get("amount") or exp)
        except (TypeError, ValueError):
            return OA._err("Summa noto'g'ri", 400)
        if amount <= 0 or amount > exp:
            return OA._err(f"Kassada {S.fmt_som(exp)} bor. Summa 0 dan katta va shundan oshmasligi kerak", 409)
        dup = (await s.execute(select(CashHandover.id).where(
            CashHandover.by_id == who.staff.id, CashHandover.amount == amount,
            CashHandover.created_at >= utcnow() - __import__("datetime").timedelta(seconds=60)))).first()
        if dup:
            return OA._err("Hozirgina shunday yozuv kiritilgan", 409)
        s.add(CashHandover(amount=amount, to_kind="rahbar", status="tasdiq", by_id=who.staff.id, confirmed_by=who.staff.id))
        await S.audit(s, who.staff, "rahbar_kassa_oldi", amount=amount)
        await s.flush()
        left = (await expected_cash(s)) or 0
        fin = [x.tg_id for x in await S.staff_with_role(s, "moliya") if x.tg_id and x.tg_id != tg]
        await s.commit()
    for f in fin:
        await send(req.app["bot"], f, f"💼 Rahbar kassadan {S.fmt_som(amount)} oldi. Kassada qoldi: {S.fmt_som(left)}.")
    return web.json_response({"ok": True, "left": left, "taken": amount}, headers={"Cache-Control": "no-store"})


async def close_day(req: web.Request) -> web.Response:
    """Kunlik kassani yopish: sanalgan naqd pulni kiritadi, bot solishtiradi (`cash.close_cash`)."""
    from app.bot.cash import close_cash
    d, tg, role, err = await _staff(req, ("moliya",))
    if err is not None:
        return err
    try:
        counted = int(d.get("counted"))
    except (TypeError, ValueError):
        return OA._err("Summani raqam bilan yozing", 400)
    r = await close_cash(req.app["bot"], tg, counted)
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "status": r["status"], "give": r["give"], "handed": r.get("handed", 0)})


async def ho_cancel(req: web.Request) -> web.Response:
    from app.bot.cash import cancel_handover
    d, tg, role, err = await _staff(req, ("moliya",))
    if err is not None:
        return err
    try:
        hid = int(d.get("id"))
    except (TypeError, ValueError):
        return OA._err("Topshirish topilmadi", 404)
    r = await cancel_handover(req.app["bot"], tg, hid)
    if r.get("err"):
        return OA._err(r["err"], 409)
    return web.json_response({"ok": True, "left": r["left"]})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/fin/find", find)
    app.router.add_post("/o/api/fin/student", student)
    app.router.add_post("/o/api/fin/join", set_join)
    app.router.add_post("/o/api/fin/attpay", att_pay)
    app.router.add_post("/o/api/fin/setfee", set_fee)
    app.router.add_post("/o/api/fin/take", boss_take)
    app.router.add_post("/o/api/fin/pays", pays)
    app.router.add_post("/o/api/fin/pay", pay)
    app.router.add_post("/o/api/fin/pay/undo", pay_undo)
    app.router.add_post("/o/api/fin/debts", debts)
    app.router.add_post("/o/api/fin/exp/info", exp_info)
    app.router.add_post("/o/api/fin/exp", exp_save)
    app.router.add_post("/o/api/fin/ho/info", ho_info)
    app.router.add_post("/o/api/fin/ho/send", ho_send)
    app.router.add_post("/o/api/fin/ho/cancel", ho_cancel)
    app.router.add_post("/o/api/fin/close", close_day)
