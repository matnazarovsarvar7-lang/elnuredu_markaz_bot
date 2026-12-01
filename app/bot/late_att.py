"""O'tgan kun davomati (davomat olinmay qolgan dars).

• Rahbar — oxirgi 14 kundagi (1-dekabrdan keyingi, oyi yopilmagan) davomat olinmagan darsga davomatni o'zi kiritadi.
• O'qituvchi/yordamchi — shu dars uchun rahbardan RUXSAT so'raydi (sabab bilan); rahbar ✅/❌ bosadi; ruxsat berilsa
  o'qituvchi davomatni o'zi kiritadi (bir marta). Holat Setting `attreq:<guruh>:<sana>` da: kutilmoqda | ruxsat | rad | kiritildi.
Bot tugmalari va Mini App (/o/api/st/late/*) bir xil servislarni chaqiradi."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM
from sqlalchemy import select

from app import services as S
from app.bot.attwatch import LAUNCH, missing_on, now
from app.bot.notify import send
from app.db.models import Group, Setting, Staff
from app.db.session import Session

log = logging.getLogger(__name__)
router = Router()
WINDOW = 14


def _key(gid: int, day: date) -> str:
    return f"attreq:{gid}:{day.isoformat()}"


async def _staff(s, tg: int) -> Staff | None:
    return (await S.who_by_tg(s, tg)).staff


def _boss(st: Staff | None) -> bool:
    return bool(st and st.current_role == "rahbar")


async def _my_groups(s, st: Staff) -> list[Group]:
    if _boss(st):
        return list((await s.execute(select(Group).where(Group.active))).scalars())
    return await S.teacher_groups(s, st, st.current_role)


async def _closed(s, day: date) -> bool:
    return await s.get(Setting, f"closed_{day:%Y-%m}") is not None


async def _state(s, gid: int, day: date) -> dict:
    row = await s.get(Setting, _key(gid, day))
    return dict(row.value) if row and isinstance(row.value, dict) else {}


async def _set(s, gid: int, day: date, **val) -> None:
    row = await s.get(Setting, _key(gid, day))
    new = {**(dict(row.value) if row and isinstance(row.value, dict) else {}), **val}
    if row:
        row.value = new
    else:
        s.add(Setting(key=_key(gid, day), value=new))


async def _can_enter(s, st: Staff, gid: int, day: date) -> str | None:
    """None — mumkin; aks holda sabab."""
    if not st or st.current_role not in ("rahbar", "oqituvchi", "yordamchi"):
        return "Ruxsat yo'q."
    t = now().date()
    if not (max(LAUNCH, t - timedelta(days=WINDOW)) <= day < t):
        return f"Faqat 1-dekabrdan keyingi, oxirgi {WINDOW} kundagi o'tgan darslar uchun."
    if await _closed(s, day):
        return "Bu oy yopilgan (oylik hisoblangan)."
    if gid not in {g.id for g in await _my_groups(s, st)}:
        return "Bu guruh sizniki emas."
    if not any(g.id == gid for g, _ in await missing_on(s, day)):
        return "Bu kuni davomat olingan, dars bekor qilingan yoki dars bo'lmagan."
    if _boss(st):
        return None
    if (await _state(s, gid, day)).get("st") != "ruxsat":
        return "Avval rahbardan ruxsat so'rang."
    return None


async def late_list(tg: int) -> dict:
    async with Session() as s:
        st = await _staff(s, tg)
        if not st or st.current_role not in ("rahbar", "oqituvchi", "yordamchi"):
            return {"err": "Ruxsat yo'q."}
        mine = {g.id for g in await _my_groups(s, st)}
        t = now().date()
        items = []
        d = max(LAUNCH, t - timedelta(days=WINDOW))
        while d < t:
            if not await _closed(s, d):
                for g, _ in await missing_on(s, d):
                    if g.id in mine:
                        stt = (await _state(s, g.id, d)).get("st", "")
                        items.append({"g": g.id, "group": g.name, "day": d.isoformat(), "date": f"{d:%d.%m}", "state": stt,
                                      "can_enter": _boss(st) or stt == "ruxsat", "can_ask": not _boss(st) and stt in ("", "rad")})
            d += timedelta(days=1)
        items.sort(key=lambda x: (x["day"], x["group"]), reverse=True)
        return {"ok": True, "boss": _boss(st), "items": items}


async def request_late(bot: Bot, tg: int, gid: int, day: date, reason: str) -> dict:
    reason = (reason or "").strip()
    if len(reason) < 3:
        return {"err": "Sababini yozing (kamida 3 harf)."}
    async with Session() as s:
        st = await _staff(s, tg)
        if _boss(st):
            return {"err": "Rahbar davomatni o'zi kiritadi."}
        if not st or st.current_role not in ("oqituvchi", "yordamchi"):
            return {"err": "Ruxsat yo'q."}
        t = now().date()
        if not (max(LAUNCH, t - timedelta(days=WINDOW)) <= day < t) or await _closed(s, day):
            return {"err": "Bu sana uchun so'rab bo'lmaydi."}
        if gid not in {g.id for g in await _my_groups(s, st)}:
            return {"err": "Bu guruh sizniki emas."}
        if not any(g.id == gid for g, _ in await missing_on(s, day)):
            return {"err": "Bu kuni davomat olingan yoki dars bo'lmagan."}
        cur = (await _state(s, gid, day)).get("st")
        if cur in ("kutilmoqda", "ruxsat"):
            return {"err": "So'rov allaqachon yuborilgan." if cur == "kutilmoqda" else "Ruxsat allaqachon berilgan."}
        g = await s.get(Group, gid)
        await _set(s, gid, day, st="kutilmoqda", by=st.id, reason=reason[:200])
        await S.audit(s, st, "kech_davomat_sorov", group=g.name, date=f"{day:%d.%m}", reason=reason[:100])
        bosses = [x.tg_id for x in await S.staff_with_role(s, "rahbar") if x.tg_id]
        who, gname = st.full_name, g.name
        await s.commit()
    kb = IM(inline_keyboard=[[IB(text="✅ Ruxsat", callback_data=f"lag:{gid}:{day:%Y%m%d}:y"),
                              IB(text="❌ Rad", callback_data=f"lag:{gid}:{day:%Y%m%d}:n")]])
    for b in bosses:
        await send(bot, b, f"🕓 <b>O'tgan kun davomati so'rovi</b>\n{who} · {gname} · {day:%d.%m.%Y}\nSabab: {reason}", reply_markup=kb)
    return {"ok": True}


async def decide_late(bot: Bot, tg: int, gid: int, day: date, ok: bool) -> dict:
    async with Session() as s:
        st = await _staff(s, tg)
        if not _boss(st):
            return {"err": "Faqat rahbar."}
        cur = await _state(s, gid, day)
        if cur.get("st") != "kutilmoqda":
            return {"err": "So'rov allaqachon ko'rib chiqilgan."}
        g = await s.get(Group, gid)
        by = await s.get(Staff, cur.get("by")) if cur.get("by") else None
        await _set(s, gid, day, st="ruxsat" if ok else "rad", decided_by=st.id)
        await S.audit(s, st, "kech_davomat_qaror", group=g.name, date=f"{day:%d.%m}", ok=ok)
        await s.commit()
        gname = g.name
    if by and by.tg_id:
        await send(bot, by.tg_id, (f"✅ «{gname}» {day:%d.%m} davomatini kiritishga ruxsat berildi. "
                                   "Mini App → «O'tgan kun davomati» orqali kiriting.") if ok else
                   f"❌ «{gname}» {day:%d.%m} davomati uchun ruxsat berilmadi. Rahbar bilan gaplashing.")
    return {"ok": True}


async def late_roster(tg: int, gid: int, day: date) -> dict:
    async with Session() as s:
        st = await _staff(s, tg)
        err = await _can_enter(s, st, gid, day)
        if err:
            return {"err": err}
        g = await s.get(Group, gid)
        roster = await S.group_roster(s, gid, day)
        return {"ok": True, "group": g.name, "date": f"{day:%d.%m.%Y}",
                "rows": [{"e": e.id, "name": e.student.full_name, "m": "k"} for e in roster]}


async def late_save(bot: Bot, tg: int, gid: int, day: date, raw: dict) -> dict:
    from app.bot.handlers import submit_attendance
    async with Session() as s:
        st = await _staff(s, tg)
        err = await _can_enter(s, st, gid, day)
        if err:
            return {"err": err}
        roster = {e.id for e in await S.group_roster(s, gid, day)}
        if not roster:
            return {"err": "Shu kuni guruhda o'quvchi yo'q."}
        les = await S.get_or_create_lesson(s, gid, day)
        if les.confirmed_at or les.cancelled:
            return {"err": "Bu kuni davomat allaqachon olingan."}
        lid = les.id
        await s.commit()
    marks = {}
    try:
        for k, v in (raw or {}).items():
            if int(k) in roster and v in ("k", "l", "y"):
                marks[int(k)] = v
    except (TypeError, ValueError):
        return {"err": "Belgilar noto'g'ri."}
    for e in roster:
        marks.setdefault(e, "k")
    r = await submit_attendance(bot, tg, lid, marks)
    if r.get("err"):
        return r
    async with Session() as s:
        st = await _staff(s, tg)
        await _set(s, gid, day, st="kiritildi", entered_by=st.id)
        await S.audit(s, st, "kech_davomat", group_id=gid, date=f"{day:%d.%m}", **r["counts"])
        await s.commit()
    return {"ok": True, "counts": r["counts"]}


@router.callback_query(F.data.startswith("lag:"))
async def late_decide_cb(c: CallbackQuery, bot: Bot) -> None:
    _, gid, ds, code = c.data.split(":")
    day = datetime.strptime(ds, "%Y%m%d").date()
    r = await decide_late(bot, c.from_user.id, int(gid), day, code == "y")
    if r.get("err"):
        await c.answer(r["err"], show_alert=True)
        return
    await c.message.edit_text(c.message.html_text + ("\n\n✅ Ruxsat berildi." if code == "y" else "\n\n❌ Rad etildi."))
    await c.answer()
