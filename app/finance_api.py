"""Moliya va rahbar: to'lov kiritish va qarzdorlar — Mini App ichida (botdagi «💵 To'lov kiritish» bilan bir xil servis).

POST /o/api/fin/find    — {init, q}: o'quvchi qidirish (ism + guruh + ota-ona tel. oxirgi 4 raqami, to'liq telefon yo'q)
POST /o/api/fin/student — {init, sid}: shu oydagi qarz, guruhlar bo'yicha; ketgan guruhdan eski qarz
POST /o/api/fin/pay     — {init, sid, eid?, amount, method}: `payments.enter_payment` (naqd/rahbar kartasi — tasdiq;
                          moliyaning kartasi — rahbar tasdig'iga). Takroriy bosishdan himoya (60 soniya).
POST /o/api/fin/pay/undo — {init, pid}: o'z to'lovini 15 daqiqa ichida bekor qilish (`payments.undo_own_payment`)
POST /o/api/fin/close — {init, counted}: kunlik kassani yopish (`cash.close_cash`); holat — /fin/ho/info ichida `close`
POST /o/api/fin/debts   — {init}: qarzdorlar (rahbar — doim; moliya — oyning 25-sanasidan keyin; admin — hech qachon)
"""
from __future__ import annotations

from datetime import date

from aiohttp import web
from sqlalchemy import select

from app import family_api as F
from app import online_api as OA
from app import services as S
from app.db.models import Enrollment, Student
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
        await s.commit()
        return web.json_response({
            "ok": True, "name": stu.full_name, "tail": _tail(label), "month": f"{t:%m.%Y}", "debt": sd.debt,
            "parts": [{"e": p.enrollment.id, "g": p.enrollment.group.name, "payable": p.payable, "debt": p.debt}
                      for p in sd.parts],
            "old": [{"e": x.enrollment.id, "g": x.enrollment.group.name,
                     "left": f"{x.enrollment.left_date:%d.%m.%Y}", "debt": x.debt} for x in old]},
            headers={"Cache-Control": "no-store"})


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
            "method": method, "paid": t.isoformat(), "month": month, "name": name}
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
    app.router.add_post("/o/api/fin/pay", pay)
    app.router.add_post("/o/api/fin/pay/undo", pay_undo)
    app.router.add_post("/o/api/fin/debts", debts)
    app.router.add_post("/o/api/fin/exp/info", exp_info)
    app.router.add_post("/o/api/fin/exp", exp_save)
    app.router.add_post("/o/api/fin/ho/info", ho_info)
    app.router.add_post("/o/api/fin/ho/send", ho_send)
    app.router.add_post("/o/api/fin/ho/cancel", ho_cancel)
    app.router.add_post("/o/api/fin/close", close_day)
