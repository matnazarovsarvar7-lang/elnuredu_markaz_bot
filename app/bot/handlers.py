from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from aiogram import Bot, F, Router
from aiogram.types import InlineKeyboardButton as IB, InlineKeyboardMarkup as IM
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, ForceReply, Message
from sqlalchemy.orm import selectinload

from app.bot import keyboards as K
from app.config import settings
from app.db.models import Enrollment, Group, Lesson, Student
from app.db.session import Session
from app import services as S

router = Router()
TZ = ZoneInfo(settings.timezone)
# Tasdiqlanmagan belgilar (dars davomida xotirada)
DRAFT_ATT: dict[int, dict[int, str]] = {}
DRAFT_HW: dict[int, dict[int, str]] = {}
NEXT_MARK = {"k": "y", "y": "l", "l": "k"}
NEXT_FROZEN = {"z": "k", "k": "l", "l": "z"}      # muzlatilgan: ❄️ → keldi → kechikdi → ❄️ (kelmadi bo'lmaydi)
NEXT_HW = {"done": "part", "part": "none", "none": "done"}


def today() -> date:
    return datetime.now(TZ).date()


async def family_menu_button(m: Message) -> None:
    """Ota-ona / o'quvchi: shaxsiy menyu tugmasi «🏠 Kabinet» (initData faqat shunday keladi)."""
    from aiogram.types import MenuButtonWebApp, WebAppInfo
    from app.bot.cabinet import _uname
    from app.family_api import family_url
    url = family_url(await _uname(m.bot))
    if not url:
        return
    try:
        await m.bot.set_chat_menu_button(chat_id=m.chat.id, menu_button=MenuButtonWebApp(text="🏠 Kabinet", web_app=WebAppInfo(url=url)))
    except Exception:
        pass


async def _has_app(m: Message) -> bool:
    """Ota-ona/o'quvchi Mini App havolasi bormi (PRINT_HOST sozlangan) — bo'lsa pastki menyu qisqa bo'ladi."""
    from app.bot.cabinet import _uname
    from app.family_api import family_url
    try:
        return bool(family_url(await _uname(m.bot)))
    except Exception:
        return False


async def staff_menu_button(m: Message, role: str) -> None:
    """O'qituvchi / yordamchi / admin: «🏠 Kabinet» (Mini App); boshqa rollarda oddiy menyu tugmasi."""
    from aiogram.types import MenuButtonDefault, MenuButtonWebApp, WebAppInfo
    from app.bot.cabinet import _uname
    from app.staff_api import ROLES, staff_url
    try:
        url = staff_url(await _uname(m.bot)) if role in ROLES else ""
        await m.bot.set_chat_menu_button(chat_id=m.chat.id, menu_button=MenuButtonWebApp(
            text="🏠 Kabinet", web_app=WebAppInfo(url=url)) if url else MenuButtonDefault())
    except Exception:
        pass


async def show_menu(m: Message, who: S.Who) -> None:
    if who.staff:
        roles = who.staff.role_list()
        role = who.staff.current_role or roles[0]
        await m.answer(f"Assalomu alaykum, {who.staff.full_name}!\nRol: {S.ROLE_TITLES[role]}",
                       reply_markup=K.staff_menu(role, len(roles) > 1 or who.can_parent))
        await staff_menu_button(m, role)
    elif who.parent:
        if not who.parent.children:
            await m.answer("Farzandingiz hali biriktirilmagan. Admin bilan bog'laning.")
        app = await _has_app(m)
        await m.answer(f"{settings.center_name} botiga xush kelibsiz!"
                       + ("\nRol: 👪 Ota-ona. Ishga qaytish: «🔄 Rolni almashtirish»." if who.via_staff else "")
                       + ("\n\n🏠 Davomat, vazifa, to'lov, reyting, market va murojaat — pastdagi «🏠 Kabinet» tugmasida." if app else ""),
                       reply_markup=K.parent_menu(switch=bool(who.via_staff), app=app))
        await family_menu_button(m)
    elif who.student:
        app = await _has_app(m)
        await m.answer(f"Salom, {who.student.full_name}!"
                       + ("\n\n🏠 Vazifa, reyting, market va murojaat — pastdagi «🏠 Kabinet» tugmasida." if app else ""),
                       reply_markup=K.student_menu(app=app))
        await family_menu_button(m)


@router.message(CommandStart())
async def start(m: Message, state: FSMContext | None = None, bot: Bot | None = None) -> None:
    if state:
        await state.clear()   # boshlangan har qanday amal bekor bo'ladi
    arg = (m.text or "").split(maxsplit=1)[1] if len((m.text or "").split()) > 1 else ""
    from app.bot.terms import hold
    if arg and await hold(m, arg):                           # shartlarga rozilik, keyin shu havola davom etadi
        return
    if arg.startswith("i") and arg[1:].isdigit():            # do'st taklifi (Nur): jim qayd qilinadi, oqim davom etadi
        from app.bot.nur import register_invite
        await register_invite(m.from_user.id, int(arg[1:]))
    if arg.startswith("r") and "_" in arg and bot:          # MOC chiptasi: natijani Telegramda olish
        from app.bot.moc import claim
        if await claim(m, arg, bot):
            return
    if arg.startswith("l") and state:                        # olimpiada: qatnashchi (ustoz havolasi bilan ham)
        from app.bot.olymp import register_start as olymp_reg
        if await olymp_reg(m, state, arg):
            return
    if arg.startswith("u") and arg[1:].isdigit() and state:   # olimpiada: ustozlar ro'yxati
        from app.bot.olymp import teacher_start
        if await teacher_start(m, state, int(arg[1:])):
            return
    if arg.startswith("o") and arg[1:].isdigit() and state:   # online MOC: kanaldagi «Qatnashish» tugmasi
        from app.bot.online import register_start
        if await register_start(m, state, int(arg[1:])):
            return
    if arg == "cph" and state:                               # kabinet Profili: sertifikat uchun rasm
        from app.bot.cabinet import photo_start
        if await photo_start(m, state):
            return
    if arg in ("kurs", "savol", "aloqa") and state:           # kabinet va saytdagi tugmalar
        from app.bot import guest
        return await {"kurs": guest.cmd_apply, "savol": guest.cmd_ask, "aloqa": guest.cmd_info}[arg](m, state)
    if arg.startswith("w"):                                  # saytga kirishni tasdiqlash
        from app.bot.weblogin import confirm_start
        if await confirm_start(m, arg):
            return
    if arg.startswith("v"):                                  # o'quv yo'li: mavzu videosi
        from app.bot.learn_load import send_video
        if await send_video(m, arg):
            return
    if arg.startswith("c") and "_" in arg:                   # sertifikat QR: haqiqiyligini tekshirish
        from app.bot.certs import verify
        if await verify(m, arg):
            return
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        await s.commit()                                           # raqam bo'yicha qayta ulangan bo'lsa saqlanadi
        newly = None
        if not who.staff:
            newly = await S.relink_staff(s, m.from_user.id)       # xodim raqami keyin kiritilgan bo'lsa — bog'laydi
            if newly:
                await s.commit()
                who = await S.who_by_tg(s, m.from_user.id)
    if newly:
        await show_menu(m, who)
        from app.bot.golive import welcome_new_staff
        await welcome_new_staff(m.bot, newly)
    elif who.staff or who.parent or who.student:
        await show_menu(m, who)
    else:
        from app.bot.onboard import entry
        await entry(m, bot)


@router.message(F.contact)
async def got_contact(m: Message) -> None:
    if m.contact.user_id != m.from_user.id:
        await m.answer("Iltimos, o'zingizning raqamingizni tugma orqali yuboring.", reply_markup=K.contact_kb())
        return
    phone = S.norm_phone(m.contact.phone_number)
    async with Session() as s:
        who = await S.link_by_phone(s, m.from_user.id, phone or "")
        await s.commit()
    if not (who.staff or who.parent or who.student):
        from aiogram.types import ReplyKeyboardRemove
        from app.bot.guest import menu_kb
        await m.answer("Rahmat, raqamingizni oldim. U hozircha markaz o'quvchilari ro'yxatida yo'q.\n\n"
                       "Farzandingiz markazda o'qisa, admin raqamingizni qo'shgach, /start bosing.", reply_markup=ReplyKeyboardRemove())
        await m.answer("Sizga qaysi biri kerak?", reply_markup=menu_kb())
        return
    if who.parent and not any(c.consent_at for c in who.parent.children):
        await m.answer("Farzandingiz ma'lumotlari (davomat, to'lov, baholar) markaz tomonidan saqlanadi va "
                       "faqat siz, farzandingiz va markaz xodimlariga ko'rinadi. Rozimisiz?",
                       reply_markup=K.consent_kb())
    await show_menu(m, who)
    if who.staff:
        from app.bot.golive import welcome_new_staff
        await welcome_new_staff(m.bot, who.staff)


@router.callback_query(F.data == "consent")
async def consent(c: CallbackQuery) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        if who.parent:
            for ch in who.parent.children:
                ch.consent_at = ch.consent_at or datetime.now()
            await s.commit()
    await c.message.edit_text("Rahmat! Rozilik qayd etildi.")


# ---------- rolni almashtirish ----------
@router.message(F.text == K.B_SWITCH)
async def switch(m: Message) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
    st = who.staff or who.via_staff
    if st:
        roles = st.role_list() + (["otaona"] if (who.can_parent or who.via_staff) else [])
        await m.answer("Qaysi rolda ishlaysiz?", reply_markup=K.roles_kb(roles))


@router.callback_query(F.data.startswith("role:"))
async def set_role(c: CallbackQuery) -> None:
    role = c.data.split(":")[1]
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        st = who.staff or who.via_staff
        par = await S.staff_parent(s, st) if st else None
        if not st or not (role in st.role_list() or (role == "otaona" and par)):
            await c.answer("Bu rol sizga berilmagan", show_alert=True)
            return
        st.current_role = role
        if role == "otaona":
            par.tg_id, par.bot_blocked_at = c.from_user.id, None     # farzand xabarlari shu akkauntga keladi
        await s.commit()
        who = await S.who_by_tg(s, c.from_user.id)
    await c.message.delete()
    await show_menu(c.message, who)
    if role == "rahbar":
        await _boss_waiting(c.message)
    elif role in ("oqituvchi", "yordamchi"):
        await _teacher_waiting(c.message, who.staff.id)


async def _teacher_waiting(msg: Message, sid: int) -> None:
    """O'qituvchi roliga o'tganda: kutilayotganlar (bo'sh bo'lsa jim)."""
    from aiogram.types import InlineKeyboardMarkup as IM
    from app.bot.my_pending import build
    from app.db.models import Staff
    async with Session() as s:
        text, rows = await build(s, await s.get(Staff, sid))
    if rows or "joyida" not in text:
        await msg.answer(text, reply_markup=IM(inline_keyboard=rows) if rows else None)


async def _boss_waiting(msg: Message) -> None:
    """Rahbar roliga o'tganda: nima tasdiq kutmoqda (qisqa ro'yxat)."""
    from app.bot.tests_flow import pending_requests
    from app.db.models import CashHandover, Expense, Payout
    from sqlalchemy import func
    async with Session() as s:
        pays = len(await S.pending_payments(s))
        tests = len(await pending_requests(s))
        hos = (await s.execute(select(func.count(CashHandover.id)).where(
            CashHandover.status == "kutilmoqda", CashHandover.to_kind == "rahbar"))).scalar()
        avs = (await s.execute(select(func.count(Payout.id)).where(
            Payout.status == "kutilmoqda", Payout.kind.in_(("avans", "oylik_sorov"))))).scalar()
        exs = (await s.execute(select(func.count(Expense.id)).where(Expense.status == "kutilmoqda"))).scalar()
    items = [(pays, "to'lov cheki"), (hos, "topshirilgan pul"), (avs, "avans/oylik so'rovi"), (exs, "xarajat"),
             (tests, "test so'rovi")]
    items = [f"• {n} ta {t}" for n, t in items if n]
    if items:
        await msg.answer("⏳ <b>Sizni kutmoqda:</b>\n" + "\n".join(items) + "\n\n«⏳ Kutilayotganlar» tugmasini bosing.")


# ---------- o'qituvchi: davomat va vazifa ----------
@router.message(F.text == K.B_TODAY)
async def today_lessons(m: Message) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        if not who.staff:
            return
        mine = await S.teacher_groups(s, who.staff, who.staff.current_role)
        t = today()
        lessons = {l.group_id: l for l in (await s.execute(select(Lesson).where(
            Lesson.date == t, Lesson.group_id.in_([g.id for g in mine] or [0])))).scalars()}
        groups = []
        for g in mine:
            l = lessons.get(g.id)
            regular = g in S.todays_groups([g], t) and not await S.group_paused(s, g.id, t)
            if (regular and not (l and l.cancelled)) or (l and l.extra):
                groups.append((g, l))
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
    rows = [[InlineKeyboardButton(text=(f"{g.start_time:%H:%M} · " if g.start_time else "") + g.name
                                  + (" · qo'shimcha dars" if l and l.extra else ""), callback_data=f"grp:{g.id}")]
            for g, l in groups]
    extra = [InlineKeyboardButton(text="❌ Darsni bekor qilish / 📅 qo'shimcha dars", callback_data="lc:menu")] \
        if who.staff.current_role in ("oqituvchi", "rahbar") else None
    if len(groups) == 1:                     # bitta dars — davomat darhol ochiladi (ortiqcha bosish yo'q)
        g, _ = groups[0]
        if extra:
            await m.answer(f"📋 Bugun bitta dars: <b>{g.name}</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=[extra]))
        return await _open_group(m, g.id, edit=False)
    if extra:
        rows.append(extra)
    await m.answer("Bugungi darslaringiz. Guruhni tanlang:" if groups else "Bugun sizda dars yo'q.",
                   reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


async def _roster_rows(s, lesson: Lesson, draft: dict[int, str], default: str, with_frozen: bool = False):
    """with_frozen — davomat uchun: muzlatilganlar ham ko'rinadi (belgi «z», ismiga «muzlatilgan»); qaytgan bo'lsa o'qituvchi
    «keldi» deb belgilaydi va muzlatish avtomatik tugaydi."""
    if with_frozen:
        roster, frozen = await S.attendance_roster(s, lesson.group_id, lesson.date)
    else:
        roster, frozen = await S.group_roster(s, lesson.group_id, lesson.date), set()
    for e in roster:
        if e.id in frozen:
            draft.setdefault(e.id, "z")
        else:
            if draft.get(e.id) == "z":                      # endi muzlatilmagan (masalan, rahbar ochgan)
                draft[e.id] = default
            draft.setdefault(e.id, default)
    return [(e.id, e.student.full_name + (" · muzlatilgan" if e.id in frozen else ""), draft[e.id]) for e in roster]


@router.callback_query(F.data.startswith("grp:"))
async def open_group(c: CallbackQuery) -> None:
    await c.answer()
    await _open_group(c.message, int(c.data.split(":")[1]), edit=True)


async def _open_group(msg: Message, gid: int, edit: bool) -> None:
    async def out(text: str, kb=None):
        if edit:
            try:
                return await msg.edit_text(text, reply_markup=kb)
            except Exception:
                pass
        return await msg.answer(text, reply_markup=kb)

    async with Session() as s:
        g = await s.get(Group, gid)
        les = await S.get_or_create_lesson(s, gid, today())
        await s.commit()
        if les.confirmed_at and les.id not in DRAFT_HW:
            from app.bot.homework import lesson_status_text, prompt_kb
            text, given = await lesson_status_text(les.id)
            await out("Davomat olingan ✅\n\n" + text, prompt_kb(les.id, given))
            from app.bot.homework import exam_note
            await exam_note(msg, les.id)
            return
        draft = DRAFT_ATT.setdefault(les.id, {})
        rows = await _roster_rows(s, les, draft, "k", with_frozen=True)
    if not rows:
        await out(f"{g.name}: guruhda faol o'quvchi yo'q.")
        return
    fz_note = ("\n❄️ Muzlatilgan o'quvchi qaytgan bo'lsa — uni bosib «keldi» deb belgilang: muzlatish avtomatik tugaydi "
               "(to'lov qarorini moliya va rahbar chiqaradi). Kelmagan bo'lsa tegmang." if any(r[2] == "z" for r in rows) else "")
    await out(
        f"<b>{g.name}</b> · {les.date:%d.%m.%Y}\nHammasi «keldi» deb belgilangan. Kelmaganni bir marta, "
        "kechikkanni ikki marta bosing, keyin «💾 Tasdiqlash va davom etish» ni bosing — shundan keyin "
        "uy vazifasi va «🔔 Dars tugadi» tugmalari chiqadi." + fz_note, K.attendance_kb(les.id, rows))


@router.callback_query(F.data.startswith("att:"))
async def toggle_att(c: CallbackQuery) -> None:
    _, lid, eid = c.data.split(":")
    lid, eid = int(lid), int(eid)
    draft = DRAFT_ATT.setdefault(lid, {})
    async with Session() as s:
        les = await s.get(Lesson, lid)
        _, frozen = await S.attendance_roster(s, les.group_id, les.date)
        cur = draft.get(eid, "z" if eid in frozen else "k")
        draft[eid] = NEXT_FROZEN[cur] if (eid in frozen or cur == "z") else NEXT_MARK[cur]
        rows = await _roster_rows(s, les, draft, "k", with_frozen=True)
    await c.message.edit_reply_markup(reply_markup=K.attendance_kb(lid, rows))
    await c.answer()


class AbNote(StatesGroup):
    text = State()


REASONS = {"kasal": "Kasal", "oila": "Oilaviy sabab", "maktab": "Maktab tadbiri", "sababsiz": "Sababsiz",
           "javobsiz": "Telefonni ko'tarmadi", "boshqa": "Boshqa"}


async def notify_absent(bot: Bot, lesson_id: int) -> None:
    """Kelmaganlar ro'yxati adminga — sababni tanlab yozib qo'yadi."""
    from sqlalchemy import select as _select
    from app.db.models import Attendance, Enrollment, Group as _G
    from app.bot.notify import send
    async with Session() as s:
        les = await s.get(Lesson, lesson_id)
        g = await s.get(_G, les.group_id)
        rows = (await s.execute(_select(Attendance).where(Attendance.lesson_id == lesson_id, Attendance.mark == "y"))).scalars().all()
        items = []
        for a in rows:
            e = await s.get(Enrollment, a.enrollment_id, options=[selectinload(Enrollment.student).selectinload(Student.parents)])
            phones = ", ".join(p.phone for p in e.student.parents) or (e.student.phone or "raqam yo'q")
            items.append((a.id, e.student.full_name, phones))
        admins = [x.tg_id for x in await S.staff_with_role(s, "admin") if x.tg_id]
    for aid, name, phones in items:
        kb = IM(inline_keyboard=[[IB(text=v, callback_data=f"ab:{aid}:{k}")] for k, v in REASONS.items()]
                + [[IB(text=f"✍️ {name.split()[0]} uchun izoh yozish", callback_data=f"abn:{aid}")]])
        for adm in admins:
            await send(bot, adm, f"📞 Darsga kelmadi: <b>{name}</b>\n{g.name} · {les.date:%d.%m}\nTel: {phones}\n"
                                 "Qo'ng'iroq qilib, sababini tanlang" + (" (bugun 20:00 gacha):" if les.date == datetime.now().date() else ":"), reply_markup=kb)


@router.callback_query(F.data.startswith("ab:"))
async def absent_reason(c: CallbackQuery, state: FSMContext) -> None:
    from app.db.models import Attendance
    _, aid, code = c.data.split(":")
    async with Session() as s:
        a = await s.get(Attendance, int(aid))
        a.absence_reason = REASONS[code]
        who = await S.who_by_tg(s, c.from_user.id)
        await S.audit(s, who.staff, "kelmadi_sabab", attendance_id=a.id, reason=REASONS[code])
        await s.commit()
    await c.message.edit_text(c.message.html_text.split("\nQo'ng'iroq")[0].split("\nSabab:")[0]
                              + f"\nSabab: <b>{REASONS[code]}</b> ✅",
                              reply_markup=IM(inline_keyboard=[[IB(text="✍️ Izoh yozish", callback_data=f"abn:{aid}")]]))
    if code == "boshqa":                           # «Boshqa» — izohsiz tushunarsiz: darhol izoh so'raymiz
        await _ask_note(c, state, int(aid))


async def _absent_who(aid: int) -> str:
    from app.db.models import Attendance, Enrollment, Group as _G
    async with Session() as s:
        a = await s.get(Attendance, aid)
        if not a:
            return ""
        e = await s.get(Enrollment, a.enrollment_id, options=[selectinload(Enrollment.student)])
        les = await s.get(Lesson, a.lesson_id)
        g = await s.get(_G, les.group_id)
        return f"{e.student.full_name} · {g.name} · {les.date:%d.%m}"


async def _ask_note(c: CallbackQuery, state: FSMContext, aid: int) -> None:
    """Izoh so'rovi aniq o'quvchiga bog'lanadi: so'rov xabari va kartaning o'ziga «javob» (reply) qilib yozilsa — o'sha
    o'quvchiga saqlanadi. Bir nechta karta ochiq bo'lsa ham adashmaydi."""
    who = await _absent_who(aid)
    d = await state.get_data()
    links = dict(d.get("ab_links") or {})
    prompt = await c.message.answer(
        f"✍️ <b>{who}</b>\nShu o'quvchi uchun izohni yozing (qo'ng'iroqda nima dedi?). "
        "Masalan: <i>2 kun kasal, dushanba keladi</i>",
        reply_markup=ForceReply(input_field_placeholder=f"Izoh: {who.split(' · ')[0]}"[:64]))
    links[str(prompt.message_id)] = aid
    links[str(c.message.message_id)] = aid
    await state.set_state(AbNote.text)
    await state.update_data(aid=aid, ab_links=links)


@router.callback_query(F.data.startswith("abn:"))
async def absent_note_ask(c: CallbackQuery, state: FSMContext) -> None:
    await c.answer()
    await _ask_note(c, state, int(c.data.split(":")[1]))


@router.message(AbNote.text, F.text, ~F.text.startswith("/"))
async def absent_note_save(m: Message, state: FSMContext) -> None:
    from app.db.models import Attendance
    d = await state.get_data()
    links = d.get("ab_links") or {}
    rep = m.reply_to_message
    aid = links.get(str(rep.message_id)) if rep else None
    aid = aid or d.get("aid")                        # javob (reply) qilinmagan bo'lsa — oxirgi so'ralgan o'quvchi
    note = " ".join((m.text or "").split())[:300]
    async with Session() as s:
        a = await s.get(Attendance, aid)
        if not a or a.mark != "y":
            return await m.answer("Yozuv topilmadi.")
        a.absence_note = note
        who = await S.who_by_tg(s, m.from_user.id)
        await S.audit(s, who.staff, "kelmadi_izoh", attendance_id=aid)
        await s.commit()
    rest = {k: v for k, v in links.items() if v != aid}
    if rest:                                          # boshqa ochiq izoh so'rovlari qoladi
        await state.update_data(ab_links=rest, aid=list(rest.values())[-1])
    else:
        await state.clear()
    await m.answer(f"✅ Izoh saqlandi — <b>{await _absent_who(aid)}</b>:\n{note}")


async def submit_attendance(bot: Bot, tg: int, lid: int, marks: dict[int, str]) -> dict:
    """Davomatni saqlaydi (coin, audit) va kelmaganlar haqida adminga xabar beradi.
    Bot tugmasi ham, Mini App ham shuni chaqiradi.
    Muzlatilgan o'quvchi «keldi/kechikdi» belgilansa — muzlatish AVTOMATIK tugaydi (shu darsdan qatnashadi); to'lov qarorini
    moliya va rahbar chiqaradi. Muzlatilganga «kelmadi» yozilmaydi (belgisi «z» yoki «y» bo'lsa e'tiborga olinmaydi)."""
    from app.bot import status as ST
    marks = {e: m for e, m in marks.items() if m in ("k", "l", "y")}
    returned: list[dict] = []
    async with Session() as s:
        who = await S.who_by_tg(s, tg)
        if not who.staff:
            return {"err": "Faqat xodim."}
        les = await s.get(Lesson, lid)
        if not les:
            return {"err": "Dars topilmadi."}
        _, frozen = await S.attendance_roster(s, les.group_id, les.date)
        for eid in [e for e in marks if e in frozen]:
            if marks[eid] in ("k", "l"):
                enr = await s.get(Enrollment, eid, options=[selectinload(Enrollment.student), selectinload(Enrollment.group)])
                info = await ST.return_from_freeze(s, enr, les.date, who.staff)
                if info:
                    returned.append(info)
            else:
                marks.pop(eid)
        counts = await S.save_attendance(s, les, marks, who.staff)
        await s.commit()
        by = who.staff.full_name
    if returned:
        await ST.notify_return(bot, returned, by)
    if counts["y"]:
        await notify_absent(bot, lid)
        from app.bot.streak import check
        await check(bot, [e for e, m in marks.items() if m == "y"])
    return {"ok": True, "counts": counts, "returned": [i["name"] for i in returned]}


@router.callback_query(F.data.startswith("attok:"))
async def confirm_att(c: CallbackQuery, bot: Bot) -> None:
    lid = int(c.data.split(":")[1])
    async with Session() as s:
        les = await s.get(Lesson, lid)
        draft = DRAFT_ATT.get(lid, {})
        await _roster_rows(s, les, draft, "k", with_frozen=True)
    r = await submit_attendance(bot, c.from_user.id, lid, {e: m for e, m in draft.items() if m != "z"})
    if r.get("err"):
        await c.answer(r["err"], show_alert=True)
        return
    counts = r["counts"]
    async with Session() as s:
        les = await s.get(Lesson, lid)
        hw_draft = DRAFT_HW.setdefault(lid, {})
        present = {e: m for e, m in draft.items() if m not in ("y", "z")}
        # oldingi darsda vazifa berilgan bo'lsagina tekshiramiz
        prev = (await s.execute(select(Lesson).where(Lesson.group_id == les.group_id, Lesson.date < les.date,
                                                    Lesson.homework_at.is_not(None))
                                .order_by(Lesson.date.desc()).limit(1))).scalar_one_or_none()
        has_prev = bool(prev and not prev.no_homework_reason)
        rows = [r for r in await _roster_rows(s, les, hw_draft, "done") if r[0] in present] if has_prev else []
        if not has_prev:
            DRAFT_HW.pop(lid, None)
    await c.message.edit_text(f"Davomat saqlandi: keldi {counts['k']}, kechikdi {counts['l']}, "
                              f"kelmadi {counts['y']}." +
                              (f"\n▶️ Muzlatishdan qaytdi: {', '.join(r['returned'])}. To'lov qarori moliya va rahbarga yuborildi."
                               if r.get("returned") else ""))
    if rows:
        await c.message.answer("Oldingi uy vazifasi tekshiruvi: hammasi «bajardi». Qisman — bir marta, "
                               "bajarmagan — ikki marta bosing. Keyin «💾 Tasdiqlash va davom etish» — shundan keyin yangi vazifa "
                               "berish va «🔔 Dars tugadi» chiqadi.", reply_markup=K.homework_kb(lid, rows))
    else:
        from app.bot.homework import ask_homework
        await ask_homework(c.message, lid)


@router.callback_query(F.data.startswith("hw:"))
async def toggle_hw(c: CallbackQuery) -> None:
    _, lid, eid = c.data.split(":")
    lid, eid = int(lid), int(eid)
    draft = DRAFT_HW.setdefault(lid, {})
    draft[eid] = NEXT_HW[draft.get(eid, "done")]
    present = set(DRAFT_ATT.get(lid, {}) and {e for e, m in DRAFT_ATT[lid].items() if m not in ("y", "z")})
    async with Session() as s:
        les = await s.get(Lesson, lid)
        rows = [r for r in await _roster_rows(s, les, draft, "done") if not present or r[0] in present]
    await c.message.edit_reply_markup(reply_markup=K.homework_kb(lid, rows))
    await c.answer()


@router.callback_query(F.data.startswith("hwok:"))
async def confirm_hw(c: CallbackQuery) -> None:
    lid = int(c.data.split(":")[1])
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        les = await s.get(Lesson, lid)
        await S.save_homework(s, les, DRAFT_HW.get(lid, {}), who.staff)
        await s.commit()
    DRAFT_ATT.pop(lid, None); DRAFT_HW.pop(lid, None)
    await c.message.edit_text("Vazifa natijalari saqlandi. Coinlar hisoblandi.")
    from app.bot.homework import ask_homework
    await ask_homework(c.message, lid)


# ---------- ota-ona va o'quvchi ----------
async def student_summary(s, stu: Student) -> str:
    t = today()
    lines = [f"<b>{stu.full_name}</b>", f"Coin: <b>{stu.coins}</b>"]
    total = 0
    for e in await S.student_enrollments(s, stu.id):
        st = await S.month_status(s, e, t.year, t.month)
        g = e.group
        when = f"{g.start_time:%H:%M}" if g.start_time else ""
        days = {"toq": "Du-Chor-Ju", "juft": "Se-Pay-Sha", "har": "Du-Sha"}[g.days]
        pay = "✅ to'langan" if st.debt == 0 else f"qoldi {S.fmt_som(st.debt)}"
        lines.append(f"\n📘 {g.name} · {days} {when}\n   {t:%m.%Y} uchun: {S.fmt_som(st.payable)}, {pay}")
        total += st.debt
    lines.append("\n✅ Bu oy uchun qarz yo'q" if total == 0 else f"\n<b>Umumiy qarz: {S.fmt_som(total)}</b>")
    from app.db.models import Attendance, Enrollment as _E
    grades = (await s.execute(select(Attendance.grade, Lesson.date).join(Lesson, Lesson.id == Attendance.lesson_id)
                              .join(_E, _E.id == Attendance.enrollment_id)
                              .where(_E.student_id == stu.id, Attendance.grade.is_not(None))
                              .order_by(Lesson.date.desc()).limit(5))).all()
    if grades:
        lines.append("\n⭐ Oxirgi baholar: " + ", ".join(f"{S.GRADE_NAMES.get(g, g)} ({d:%d.%m})" for g, d in grades))
    from app.bot.rating import child_line
    rl = await child_line(s, stu.id)
    if rl:
        lines.append("\n" + rl + "\nBatafsil va guruhdagi hamma o'quvchilar: «🏆 Reyting»")
    return "\n".join(lines)


@router.message(F.text == K.B_CHILD)
async def child(m: Message) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        if not who.parent:
            return
        for ch in who.parent.children:
            await m.answer(await student_summary(s, ch))


@router.message(F.text == K.B_ME)
async def me(m: Message) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        if who.student:
            await m.answer(await student_summary(s, who.student))


HELP = {
    "rahbar": ("ℹ️ <b>Rahbar menyusi</b>\n"
               "• ⏳ Kutilayotganlar — tasdiq kutayotgan hamma narsa bitta joyda (to'lovlar, cheklar, so'rovlar)\n"
               "• ⏱ Hozirgi holat — bugungi tushum, darslar, davomat\n"
               "• 💵 To'lov kiritish / 📒 Qarzdorlar / 👤 O'quvchi / ➕ Yangi o'quvchi\n"
               "• 🎓 Ta'lim bo'limi — nazoratlar (testlar ichida), imtihonlar (MOC, online, olimpiada, attestatsiya), "
               "reyting, murojaatlar, chop etish (kutubxona ichida)\n"
               "• 💼 Moliya bo'limi — kassa, hisobot, xarajat, xizmatlar, market, ombor\n"
               "• 🏢 Boshqaruv bo'limi — xodimlar, guruhlar, vazifalar, arizalar, ruxsatlar, sozlamalar\n\n"
               "💡 Hech narsa bosmasdan o'quvchi ismini yozsangiz — bot o'zi topib, to'lov ekranini ochadi."),
    "oqituvchi": ("ℹ️ <b>O'qituvchi menyusi</b>\n"
                  "• ⏳ Kutilayotganlar — sizdan kutilayotgan ishlar (testni ko'rib chiqish, murojaatlar) va rahbar javobini kutayotgan so'rovlaringiz\n"
                  "• 📋 Bugungi darslar — davomat → uy vazifasi → «🔔 Dars tugadi» (bitta dars bo'lsa, darhol ochiladi)\n"
                  "• 📝 Nazoratlar — reja, natijalar va testlar (so'rash, yuklash)\n"
                  "• 🎓 Imtihonlar — MOC, online MOC, olimpiada, PDF nazorat, tashqi test\n"
                  "• 📷 Skaner — javob varaqlarini kamera bilan tekshirish\n"
                  "• 🏆 Reyting · 📨 Murojaatlar — ota-onalar savollari\n"
                  "• 🖨 Chop etish — hujjat, kitobcha va kutubxona\n"
                  "• ✅ Vazifalarim · 💰 Oyligim"),
    "admin": ("ℹ️ <b>Administrator menyusi</b>\n"
              "• 👤 O'quvchi — karta, tahrirlash · ➕ Yangi o'quvchi · 🧲 Arizalar\n"
              "• 🛒 Xizmatlar — printer, sotuvlar · 🖨 Chop etish — navbat, kitobcha to'lovlari\n"
              "• 📦 Ombor · 🎓 Imtihonlar — qatnashchilar va to'lovlar\n\n"
              "💡 O'quvchi ismini yozsangiz — bot kartasini topib beradi."),
    "moliya": ("ℹ️ <b>Moliya menyusi</b>\n"
               "• 💵 To'lov kiritish — ism yozing → qarz tugmasi → to'lov usuli\n"
               "• 📒 Qarzdorlar · 👤 O'quvchi · ⚙️ Guruhlar\n"
               "• 🔐 Kassani yopish / 💼 Kassani topshirish — kun oxirida\n"
               "• 🧾 Xarajat · 🛒 Xizmatlar · 📦 Ombor · 🖨 Chop etish\n\n"
               "💡 O'quvchi ismini yozsangiz — to'lov ekrani darhol ochiladi."),
}
HELP["yordamchi"] = HELP["oqituvchi"]
HELP_PARENT = ("ℹ️ <b>Ota-ona menyusi</b>\n"
               "• 👦 Farzandim — davomat, nazoratlar, to'lovlar, coinlar\n"
               "• 🏆 Reyting — guruhdagi o'rni · 📚 Uy vazifasi\n"
               "• 💳 To'lov chekini yuborish — to'lovdan keyin chek rasmini yuboring\n"
               "• ✉️ Murojaat — ustozga yoki rahbariyatga savol, taklif, shikoyat\n"
               "• 🛍 Market — coinlar evaziga sovg'alar")
HELP_STUDENT = ("ℹ️ <b>O'quvchi menyusi</b>\n• 📊 Mening holatim · 🏆 Reyting · 📚 Uy vazifasi\n"
                "• 🛍 Market — coinlaringizga sovg'a · ✉️ Murojaat")


@router.message(F.text == K.B_HELP)
async def help_(m: Message) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
    if who.staff:
        txt = HELP.get(who.staff.current_role or "", HELP["oqituvchi"])
    elif who.parent:
        txt = HELP_PARENT
    elif who.student:
        txt = HELP_STUDENT
    else:
        txt = "Kursga yozilish uchun «✍️ Kursga yozilish», farzandingiz o'qisa — «📱 Raqamni yuborish»."
    await m.answer(txt + "\n\nMenyu yo'qolsa — /start yozing.")


@router.message(F.text.in_(K.SECTIONS.keys()))
async def open_section(m: Message) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
    if not who.staff or who.staff.current_role != "rahbar":
        return
    title, _ = K.SECTIONS[m.text]
    await m.answer(title + " — pastdagi tugmalardan tanlang. Qaytish: «⬅️ Asosiy menyu».",
                   reply_markup=K.section_menu(m.text))


@router.message(F.text == K.B_BACK)
async def back_main(m: Message) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
    if who.staff:
        roles = who.staff.role_list()
        await m.answer("Asosiy menyu", reply_markup=K.staff_menu(who.staff.current_role or roles[0],
                                                                 len(roles) > 1 or who.can_parent))
    else:
        await show_menu(m, who)


# ---------- tez qidiruv: xodim hech narsa bosmasdan o'quvchi ismini yozsa ----------
from aiogram.filters import StateFilter as _SF  # noqa: E402


@router.message(_SF(None), F.text, ~F.text.startswith("/"))
async def quick_search(m: Message, state: FSMContext) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
    if m.chat.type != "private":
        return
    if not who.staff or who.staff.current_role not in ("moliya", "rahbar", "admin"):
        if who.parent or who.student:
            return await m.answer("Xabaringiz ustozga yoki rahbariyatga yetib borishi uchun «✉️ Murojaat» tugmasidan "
                                  "foydalaning — u yerda javob ham keladi.",
                                  reply_markup=IM(inline_keyboard=[[IB(text="✉️ Murojaat yozish", callback_data="mjopen")]]))
        if who.staff:
            return await m.answer("Tushunmadim 🙂 Pastdagi menyudan tanlang. Qaysi tugma nima qilishi — «ℹ️ Yordam».")
        from app.bot.guest import offer
        return await offer(m)
    async with Session() as s:
        found = await S.search_students(s, m.text or "") if len((m.text or "").strip()) >= 2 else []
        labels = await S.student_labels(s, found) if found else {}
    role = who.staff.current_role
    if not found:
        await m.answer("Tushunmadim. Menyudagi tugmani tanlang yoki o'quvchi ismini yozing (kamida 2 harf).")
        return
    if role in ("moliya", "rahbar"):
        from app.bot.payments import Pay
        await state.set_state(Pay.search)       # tanlansa — darhol to'lov ekrani
        kb = [[IB(text=f"💵 {labels[x.id]}", callback_data=f"ps:{x.id}")] for x in found]
        await m.answer("🔎 Topildi — to'lov uchun tanlang (kartasi to'lov ekranida «👤 Kartasi»):",
                       reply_markup=IM(inline_keyboard=kb))
    else:
        kb = [[IB(text=labels[x.id], callback_data=f"st:{x.id}")] for x in found]
        await m.answer("🔎 Topildi — kartasini ochish uchun tanlang:", reply_markup=IM(inline_keyboard=kb))


# ---------- menyu yo'qolsa: noto'g'ri buyruq (/strat, /menu ...) yoki "menyu" so'zi — menyuni qayta chiqaradi ----------
@router.message(F.text.func(lambda t: bool(t) and (t.strip().startswith("/") or t.strip().lower() in ("menyu", "menu", "меню", "start"))))
async def any_command(m: Message, state: FSMContext) -> None:
    await start(m, state)


# ---------- kutilmagan rasm / fayl / ovoz (hech qanday jarayonsiz) ----------
@router.message(_SF(None), F.photo | F.document | F.voice | F.video | F.video_note | F.audio | F.sticker | F.location)
async def stray_media(m: Message) -> None:
    if m.chat.type != "private":
        return
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
    if not (who.staff or who.parent or who.student):
        from app.bot.guest import offer
        return await offer(m)
    if not (m.photo or m.document or m.voice or m.video):
        return
    if who.parent:
        await m.answer("Bu to'lov chekimi? Chekni «💳 To'lov chekini yuborish» tugmasi orqali yuboring — farzandingizni "
                       "tanlaysiz va chek moliyaga tasdiqqa boradi.\nSavol bo'lsa — «✉️ Murojaat».",
                       reply_markup=IM(inline_keyboard=[[IB(text="✉️ Murojaat yozish", callback_data="mjopen")]]))
    elif who.staff:
        await m.answer("Faylni qayerga qo'shmoqchisiz? Kerakli bo'limni avval menyudan oching "
                       "(PDF kitob bo'lsa — to'g'ridan-to'g'ri yuborsangiz kutubxonaga qo'shishni taklif qilaman).")


@router.callback_query(F.data == "noop")
async def noop(c: CallbackQuery) -> None:
    await c.answer()


# ---------- eskirgan tugmalar: Telegram «yuklanmoqda» bo'lib qolmasin ----------
@router.callback_query()
async def stale_button(c: CallbackQuery) -> None:
    await c.answer("Bu tugma eskirgan yoki jarayon tugagan — menyudan qaytadan oching.", show_alert=True)
