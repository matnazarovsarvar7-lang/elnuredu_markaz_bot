"""O'qituvchi o'z guruhidagi ishlarni yordamchiga yuklaydi (nazorat yordamchida avtomatik)."""
from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message
from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from app.bot import keyboards as K
from app.bot.notify import send
from app.db.models import Group, Staff
from app.db.session import Session
from app import services as S

router = Router()
JOBS = {"attendance": "Davomat olish", "hw_check": "Vazifa bajarilishini belgilash",
        "grades": "Baho qo'yish", "homework": "Uy vazifasini yuborish"}


async def _groups(s, staff: Staff) -> list[Group]:
    q = select(Group).where(Group.active)
    if staff.current_role != "rahbar":
        q = q.where(Group.teacher_id == staff.id)
    return list((await s.execute(q.order_by(Group.name))).scalars())


@router.message(F.text == K.B_DELEGATE)
async def deleg_list(m: Message) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        if not (who.staff and who.staff.current_role in ("oqituvchi", "rahbar")):
            return
        gs = await _groups(s, who.staff)
        names = {x.id: x.full_name for x in (await s.execute(select(Staff))).scalars()}
    if not gs:
        await m.answer("Sizning guruhlaringiz yo'q.")
        return
    rows = [[IB(text=f"{g.name} · {names.get(g.assistant_id, '— yordamchisiz')}"[:60], callback_data=f"dg:{g.id}")]
            for g in gs]
    if who.staff.current_role == "rahbar":
        rows.append([IB(text="👥 Yordamchilar bo'yicha (boshqa xodimga o'tkazish)", callback_data="dgo")])
    await m.answer("🤝 Guruhni tanlang: yordamchini biriktiring/almashtiring yoki ishlarini yuklang.",
                   reply_markup=IM(inline_keyboard=rows))


async def _card(gid: int) -> tuple[str, IM]:
    async with Session() as s:
        g = await s.get(Group, gid)
        a = await s.get(Staff, g.assistant_id) if g.assistant_id else None
    d = g.delegated or {}
    rows = ([[IB(text=f"{'✅' if d.get(k) else '▫️'} {v}", callback_data=f"dgt:{gid}:{k}")] for k, v in JOBS.items()]
            if a else [])
    rows.append([IB(text="🔄 Yordamchini almashtirish" if a else "➕ Yordamchi biriktirish", callback_data=f"dga:{gid}")])
    if a:
        rows.append([IB(text="🚫 Yordamchisiz qoldirish", callback_data=f"dgs:{gid}:0")])
    rows.append([IB(text="👨‍🏫 O'qituvchini almashtirish (rahbar)", callback_data=f"gtc:{gid}")])
    if not a:
        return (f"🤝 <b>{g.name}</b> · yordamchi: yo'q\n\nYordamchi biriktirsangiz, ishlarni unga yuklash mumkin.",
                IM(inline_keyboard=rows))
    text = (f"🤝 <b>{g.name}</b> · yordamchi: {a.full_name if a else '—'}\n\n"
            "Belgilangan ishlar yordamchiga yuklanadi: eslatmalar unga boradi, o'z vaqtida bajarilmasa jarima ham "
            "unga yoziladi. Siz istalgan vaqtda qaytarib olasiz.\n\n"
            "📝 Haftalik nazorat (haftasiga 2 marta) yordamchiga avtomatik yuklangan, siz natijalarini nazorat qilasiz.")
    return text, IM(inline_keyboard=rows)


@router.callback_query(F.data.startswith("dg:"))
async def deleg_card(c: CallbackQuery) -> None:
    text, kb = await _card(int(c.data.split(":")[1]))
    await c.message.edit_text(text, reply_markup=kb)


@router.callback_query(F.data.startswith("dgt:"))
async def deleg_toggle(c: CallbackQuery, bot: Bot) -> None:
    _, gid, key = c.data.split(":")
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        g = await s.get(Group, int(gid))
        if not who.staff or (who.staff.current_role != "rahbar" and g.teacher_id != who.staff.id):
            await c.answer("Ruxsat yo'q.", show_alert=True)
            return
        d = dict(g.delegated or {})
        d[key] = not d.get(key)
        g.delegated = d
        flag_modified(g, "delegated")
        await S.audit(s, who.staff, "yuklash", group=g.name, job=JOBS[key], on=d[key])
        a = await s.get(Staff, g.assistant_id) if g.assistant_id else None
        await s.commit()
        on, gname, atg = d[key], g.name, a.tg_id if a else None
    if atg:
        await send(bot, atg, f"🤝 «{gname}»: «{JOBS[key]}» sizga " + ("yuklandi." if on else "endi yuklanmagan."))
    text, kb = await _card(int(gid))
    await c.message.edit_text(text, reply_markup=kb)
    await c.answer("Yuklandi" if on else "Qaytarib olindi")


# ---------------- yordamchini biriktirish / almashtirish / o'tkazish ----------------
async def _boss_or_teacher(s, tg: int, g: Group):
    who = await S.who_by_tg(s, tg)
    st = who.staff
    if st and (st.current_role == "rahbar" or st.id == g.teacher_id):
        return st
    return None


def _can_assist(x: Staff) -> bool:
    return x.active and bool({"yordamchi", "oqituvchi"} & set(x.role_list()))


def _grant(x: Staff) -> None:
    """O'qituvchi yordamchi etib biriktirilsa, unga «yordamchi» roli avtomatik qo'shiladi (rol almashtirgichda ko'rinadi)."""
    rl = x.role_list()
    if "yordamchi" not in rl:
        x.roles = ",".join(rl + ["yordamchi"])


@router.callback_query(F.data.startswith("dga:"))
async def assist_pick(c: CallbackQuery) -> None:
    gid = int(c.data.split(":")[1])
    async with Session() as s:
        g = await s.get(Group, gid)
        if not await _boss_or_teacher(s, c.from_user.id, g):
            await c.answer("Faqat rahbar yoki guruh o'qituvchisi", show_alert=True)
            return
        xs = [x for x in (await s.execute(select(Staff).order_by(Staff.full_name))).scalars()
              if _can_assist(x) and x.id != g.teacher_id]
        gname, cur = g.name, g.assistant_id
    xs.sort(key=lambda x: ("yordamchi" not in x.role_list(), x.full_name))
    rows = [[IB(text=("✅ " if x.id == cur else "") + x.full_name, callback_data=f"dgs:{gid}:{x.id}")] for x in xs]
    rows.append([IB(text="⬅️ Orqaga", callback_data=f"dg:{gid}")])
    await c.answer()
    await c.message.edit_text(f"🤝 «{gname}» uchun yordamchini tanlang:", reply_markup=IM(inline_keyboard=rows))


@router.callback_query(F.data.startswith("dgs:"))
async def assist_set(c: CallbackQuery, bot: Bot) -> None:
    _, gid, aid = c.data.split(":")
    async with Session() as s:
        g = await s.get(Group, int(gid))
        me = await _boss_or_teacher(s, c.from_user.id, g)
        if not me:
            await c.answer("Ruxsat yo'q", show_alert=True)
            return
        old = await s.get(Staff, g.assistant_id) if g.assistant_id else None
        new = await s.get(Staff, int(aid)) if int(aid) else None
        if new and new.id == g.teacher_id:
            await c.answer("Guruh o'qituvchisi o'ziga yordamchi bo'la olmaydi.", show_alert=True)
            return
        if new:
            _grant(new)
        g.assistant_id = new.id if new else None
        if not new:
            g.delegated = {}
            flag_modified(g, "delegated")
        await S.audit(s, me, "guruh_yordamchi", group=g.name, old=old.full_name if old else None,
                      new=new.full_name if new else None)
        await s.commit()
        gname, otg, ntg = g.name, old.tg_id if old else None, new.tg_id if new else None
        oname, nname = (old.full_name if old else None), (new.full_name if new else None)
    if ntg and (not old or old.id != new.id):
        await send(bot, ntg, f"🤝 Siz «{gname}» guruhiga yordamchi etib biriktirildingiz.")
    if otg and (not new or old.id != new.id):
        await send(bot, otg, f"ℹ️ «{gname}» guruhidagi yordamchilik vazifangiz yakunlandi.")
    text, kb = await _card(int(gid))
    await c.answer("Saqlandi")
    await c.message.edit_text(f"✅ Yordamchi: {oname or '—'} → <b>{nname or 'yo`q'}</b>\n\n" + text, reply_markup=kb)


@router.callback_query(F.data == "dgo")
async def assist_overview(c: CallbackQuery) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        if not (who.staff and who.staff.current_role == "rahbar"):
            await c.answer("Faqat rahbar", show_alert=True)
            return
        gs = list((await s.execute(select(Group).where(Group.active, Group.assistant_id.is_not(None)))).scalars())
        names = {x.id: x.full_name for x in (await s.execute(select(Staff))).scalars()}
    by: dict[int, list[str]] = {}
    for g in gs:
        by.setdefault(g.assistant_id, []).append(g.name)
    if not by:
        await c.answer("Yordamchi biriktirilgan guruh yo'q", show_alert=True)
        return
    rows = [[IB(text=f"{names.get(a, '?')} · {len(v)} guruh"[:60], callback_data=f"dgm:{a}")] for a, v in by.items()]
    await c.answer()
    await c.message.answer("👥 Yordamchini tanlang — uning barcha guruhlarini boshqa xodimga o'tkazasiz:",
                           reply_markup=IM(inline_keyboard=rows))


@router.callback_query(F.data.startswith("dgm:"))
async def assist_move_pick(c: CallbackQuery) -> None:
    parts = c.data.split(":")
    frm = int(parts[1])
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        if not (who.staff and who.staff.current_role == "rahbar"):
            await c.answer("Faqat rahbar", show_alert=True)
            return
        a = await s.get(Staff, frm)
        gs = list((await s.execute(select(Group).where(Group.active, Group.assistant_id == frm).order_by(Group.name))).scalars())
        if len(parts) == 2:
            xs = [x for x in (await s.execute(select(Staff).order_by(Staff.full_name))).scalars()
                  if _can_assist(x) and x.id != frm]
            xs.sort(key=lambda x: ("yordamchi" not in x.role_list(), x.full_name))
            await c.answer()
            rows = [[IB(text=x.full_name, callback_data=f"dgm:{frm}:{x.id}")] for x in xs]
            await c.message.edit_text(f"↪️ <b>{a.full_name if a else '?'}</b> guruhlari: " + ", ".join(g.name for g in gs) +
                                      "\n\nKimga o'tkazamiz? (yuklangan ishlar saqlanadi)", reply_markup=IM(inline_keyboard=rows))
            return
        to = await s.get(Staff, int(parts[2]))
        moved = []
        for g in gs:
            if g.teacher_id == to.id:
                continue                                  # o'qituvchi o'ziga yordamchi bo'lmaydi
            g.assistant_id = to.id
            moved.append(g.name)
        _grant(to)
        await S.audit(s, who.staff, "yordamchi_otkazish", old=a.full_name if a else None, new=to.full_name, groups=moved)
        await s.commit()
        atg, ttg, aname, tname = (a.tg_id if a else None), to.tg_id, (a.full_name if a else "?"), to.full_name
    await c.answer("O'tkazildi")
    await c.message.edit_text(f"✅ {aname} → <b>{tname}</b>: " + (", ".join(moved) if moved else "o'tkazilgani yo'q"))
    if moved:
        bot = c.bot
        if ttg:
            await send(bot, ttg, "🤝 Sizga yordamchi sifatida guruhlar biriktirildi: " + ", ".join(moved))
        if atg:
            await send(bot, atg, "ℹ️ Quyidagi guruhlardagi yordamchilik vazifangiz yakunlandi: " + ", ".join(moved))
