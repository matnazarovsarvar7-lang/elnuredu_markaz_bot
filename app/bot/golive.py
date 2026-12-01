"""🧪 Sinov rejimi va 🚀 Haqiqiy ishni boshlash.

Sinov rejimida: oy avtomatik yopilmaydi (oylik hisoblanmaydi), 1-sanadagi fond taqsimoti bo'lmaydi,
ota-onalarga qarz eslatmasi ketmaydi. Rahbar «🚀 Haqiqiy ishni boshlash» ni bosganda barcha SINOV PUL
yozuvlari o'chiriladi (o'quvchilar, guruhlar, xodimlar, davomat, vazifa, testlar saqlanadi) va bot haqiqiy ishga o'tadi."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message
from sqlalchemy import delete, func, or_, select

from app.db.models import (BonusLedger, CashClose, CashHandover, CoinTx, Expense, KassaMove, Payment, Payout,
                           Payroll, ServiceSale, Setting, Staff, Student)
from app.bot import keyboards as K
from app.db.session import Session
from app import services as S

router = Router()

WIPE = [(Payment, "to'lov"), (Expense, "xarajat"), (ServiceSale, "xizmat sotuvi"), (CashHandover, "kassa topshirish"),
        (CashClose, "kassa yopish"), (Payout, "oylik/avans"), (Payroll, "oylik hisobi"), (BonusLedger, "bonus yozuvi"),
        (KassaMove, "kassa/fond harakati")]
KEYS = ["cash_opening", "kassa_v2"]
LIKE = ["closed_%", "dist_%", "fund_%", "profit_%", "invest_%"]


async def is_test(s) -> bool:
    row = await s.get(Setting, "sinov")
    return bool(row and (row.value or {}).get("on"))


def coin_filter():
    return or_(CoinTx.kind == "tolov", (CoinTx.kind == "bonus") & CoinTx.reason.like("Bonus %"))


async def counts(s) -> list[tuple[str, int]]:
    out = []
    for model, name in WIPE:
        n = (await s.execute(select(func.count()).select_from(model))).scalar()
        if n:
            out.append((name, n))
    n = (await s.execute(select(func.count()).select_from(CoinTx).where(coin_filter()))).scalar()
    if n:
        out.append(("to'lov uchun berilgan coin", n))
    return out


async def _boss(tg: int):
    async with Session() as s:
        who = await S.who_by_tg(s, tg)
    return who.staff if who.staff and who.staff.current_role == "rahbar" else None


@router.callback_query(F.data == "gl")
async def golive_ask(c: CallbackQuery) -> None:
    if not await _boss(c.from_user.id):
        await c.answer("Faqat rahbar.", show_alert=True)
        return
    async with Session() as s:
        if not await is_test(s):
            await c.answer("Bot allaqachon haqiqiy ishda.", show_alert=True)
            return
        cnt = await counts(s)
        prev = await _clean_preview(s)
    await c.answer()
    await c.message.answer(_ask_text(cnt, prev), reply_markup=_ask_kb())


async def _clean_preview(s) -> list[str]:
    """Tarix tozalashda nima o'chishi (hech narsa o'chirilmaydi) — sinov guruh/o'quvchilari nomlari va yozuvlar soni."""
    from app.ops.dec1 import full_clean
    log = await full_clean(s, apply=False)
    await s.rollback()
    keep = [x for x in log if x.startswith(("Fizika", "Ko'chiriladi", "Ko'chdi", "❓", "Sinov", "  ", "⚠️", "O'chiriladigan"))]
    return keep[:45]


def _ask_kb() -> IM:
    return IM(inline_keyboard=[
        [IB(text="🗑 Ha, sinov pullarini o'chir va boshlash", callback_data="gly")],
        [IB(text="❌ Hozircha emas", callback_data="gln")]])


def _ask_text(cnt, prev: list[str] | None = None) -> str:
    lines = ["🚀 <b>Haqiqiy ishni boshlash</b>", "",
             "Barcha <b>sinov pul yozuvlari o'chiriladi</b>:"] + [f"• {n}: {k} ta" for n, k in cnt] + [
             "", "Kassalar, fondlar, oy yopilishlari ham 0 dan boshlanadi.",
             "", "🧹 <b>Butun eski tarix ham tozalanadi</b> (1-dekabrdan oldingi darslar, davomat, nazorat, testlar, murojaatlar, "
             "ballar, coinlar va h.k.), sinov guruh/o'quvchilari; Fizika toq guruhi o'quvchilari juft guruhga o'tkaziladi:"] + (prev or []) + [
             "", "✅ Saqlanadi: <b>faqat haqiqiy guruhlar va o'quvchilar</b> (ota-onalar, xodimlar, arizalar ham).", "",
             "Keyin hamma kassa 0 dan boshlanadi — hech narsa sanash shart emas: moliya haqiqiy to'lovlarni kiritadi, "
             "siz topshirilgan pulni ✅ qabul qilasiz.",
             "", "Boshlangach barcha xodimlarga tantanali banner va shaxsiy xabar yuboriladi.",
             "", "⚠️ <b>Bu amalni qaytarib bo'lmaydi.</b>"]
    return "\n".join(lines)


@router.callback_query(F.data == "gln")
async def golive_no(c: CallbackQuery) -> None:
    await c.answer()
    await c.message.edit_text("Sinov rejimi davom etmoqda. 🧪")


@router.callback_query(F.data == "gly")
async def golive_do(c: CallbackQuery, state: FSMContext) -> None:
    from app.bot.pin import need_pin
    st = await _boss(c.from_user.id)
    if not st:
        await c.answer("Faqat rahbar.", show_alert=True)
        return
    if await need_pin(c, state):
        return
    async with Session() as s:
        if not await is_test(s):
            await c.answer("Allaqachon bajarilgan.", show_alert=True)
            return
        cnt = await counts(s)
        # to'lov coinlarini o'quvchilardan qaytarib olish
        rows = (await s.execute(select(CoinTx.student_id, func.sum(CoinTx.amount)).where(coin_filter())
                                .group_by(CoinTx.student_id))).all()
        for sid, total in rows:
            stu = await s.get(Student, sid)
            if stu:
                stu.coins = max(0, (stu.coins or 0) - int(total or 0))
        await s.execute(delete(CoinTx).where(coin_filter()))
        for model, _ in WIPE:
            await s.execute(delete(model))
        await s.execute(delete(Setting).where(Setting.key.in_(KEYS)))
        for pat in LIKE:
            await s.execute(delete(Setting).where(Setting.key.like(pat)))
        row = await s.get(Setting, "sinov")
        row.value = {"on": False, "ended_by": st.id, "at": datetime.now().isoformat(timespec="seconds")}
        await S.audit(s, st, "haqiqiy_ish", deleted=dict((n, k) for n, k in cnt))
        await s.commit()
    await c.answer()
    from app.bot.vault import ensure_started
    await ensure_started()                       # barcha kassalar shu daqiqadan 0 dan
    from app.ops.dec1 import full_clean
    async with Session() as s:
        clog = await full_clean(s, apply=True)
    await set_banner()
    await _celebrate(c.bot, c.from_user.id)
    await c.message.edit_text("✅ <b>Bot haqiqiy ishga o'tdi.</b>\nSinov pul yozuvlari va butun eski tarix o'chirildi, barcha kassalar 0 dan boshlandi.\n"
                              + "\n".join(x for x in clog if x.startswith(("Fizika", "Ko'chdi", "Sinov", "Tozalash")))[:900] + "\n\n"
                              "Endi:\n1. Moliya haqiqiy to'lovlarni kiritadi.\n"
                              "2. Moliya pulni topshiradi — siz ✅ Qabul qildim.\n"
                              "3. Moliyaga xarajat uchun pul bersangiz — 🏦 Kassa → 💳 Moliyaga xarajat puli berish.")


ROLE_STEPS = {
    "oqituvchi": ["Dars boshida davomatni belgilang", "Uy vazifasini kiriting va tekshiring", "«Dars tugadi» ni bosing"],
    "yordamchi": ["Sizga biriktirilgan ishlarni vaqtida kiriting", "Davomat va vazifani nazorat qiling", "Savol bo'lsa — Yordam tugmasi"],
    "moliya": ["Har to'lovni darrov kiriting", "Kun oxirida kassani yoping", "Naqd pulni rahbarga topshiring"],
    "admin": ["Kelmagan o'quvchi ota-onasiga qo'ng'iroq qiling", "Sababini botga kiriting", "Yangi arizalarga javob bering"],
    "rahbar": ["Tasdiqlarni kun davomida ko'rib chiqing", "Kechki natija kartasini kuzating", "Hisobot va oylikni nazorat qiling"],
}
LAUNCH_QUOTE = "Birgalikda, tartib bilan, o'quvchilarimiz uchun."


def launch_card(role: str) -> bytes:
    from app.logic.banner import render
    return render("launch", "Rasman ishga tushdik!", f"{date.today():%d.%m.%Y} · yangi davr boshlandi",
                  steps=ROLE_STEPS.get(role, ROLE_STEPS["oqituvchi"]), quote=LAUNCH_QUOTE)


def launch_caption(name: str, role: str) -> str:
    steps = "\n".join(f"  {i}. {x}" for i, x in enumerate(ROLE_STEPS.get(role, ROLE_STEPS["oqituvchi"]), 1))
    return (f"🎉 <b>Hurmatli {name}!</b>\n\n"
            "ELNUR EDU bugundan <b>yangi davrga</b> o'tdi: davomat, uy vazifasi, nazorat, to'lov, kassa, oylik va bonus — "
            "hammasi shu bot orqali, <b>0 dan</b>, adolatli va shaffof hisoblanadi.\n\n"
            f"✨ <b>Bugun sizdan:</b>\n{steps}\n\n"
            "📖 Yo'riqnoma videolari — «ℹ️ Yordam» tugmasida.\n"
            "<i>Har bir to'g'ri va o'z vaqtidagi ish — jamoamiz yutug'i. Omad! 🚀</i>")


async def _celebrate(bot, boss_tg: int) -> None:
    """Tantanali xabar: har bir xodimga o'z roliga mos banner va shaxsiy murojaat (rahbarning o'ziga ham)."""
    from app.bot.notify import send_card
    cards: dict[str, bytes] = {}
    async with Session() as s:
        staff = [x for x in (await s.execute(select(Staff).where(Staff.active))).scalars() if x.tg_id]
    seen = set()
    for st in staff:
        if st.tg_id in seen:
            continue
        seen.add(st.tg_id)
        role = st.current_role or (st.role_list()[0] if st.role_list() else "oqituvchi")
        if role not in cards:
            cards[role] = launch_card(role)
        name = (st.full_name or "").split()[-1] if st.full_name else ""
        try:
            await send_card(bot, st.tg_id, cards[role], launch_caption(name or "hamkasb", role))
            await _mark_sent(st.id)
        except Exception:
            pass


LAUNCH_HOURS = 72       # veb bosh sahifadagi e'lon ko'rinish muddati


async def set_banner() -> None:
    """Veb bosh sahifadagi «Rasman ishga tushdik» e'loni — shu daqiqadan 72 soat."""
    async with Session() as s:
        row = await s.get(Setting, "launch_banner")
        val = {"at": datetime.now().isoformat(timespec="seconds")}
        if row:
            row.value = val
        else:
            s.add(Setting(key="launch_banner", value=val))
        await s.commit()


async def banner_for(s, role: str) -> dict | None:
    """Xodimning veb bosh sahifasi uchun e'lon (72 soat ichida), aks holda None."""
    row = await s.get(Setting, "launch_banner")
    at = (row.value or {}).get("at") if row else None
    if not at:
        return None
    left = timedelta(hours=LAUNCH_HOURS) - (datetime.now() - datetime.fromisoformat(at))
    if left.total_seconds() <= 0:
        return None
    return {"title": "Rasman ishga tushdik!", "text": "ELNUR EDU bugundan yangi davrga o'tdi: davomat, uy vazifasi, nazorat, to'lov, "
            "kassa, oylik va bonus — hammasi shu yerda va botda, 0 dan, adolatli va shaffof.",
            "steps": ROLE_STEPS.get(role, ROLE_STEPS["oqituvchi"]), "quote": LAUNCH_QUOTE,
            "hours_left": int(left.total_seconds() // 3600) + 1}


WELCOME_DAYS = 3        # ishga tushgandan keyin shu muddat ichida ulangan xodimga ham banner boradi


async def _mark_sent(staff_id: int) -> None:
    async with Session() as s:
        if not await s.get(Setting, f"launch_sent_{staff_id}"):
            s.add(Setting(key=f"launch_sent_{staff_id}", value={"at": datetime.now().isoformat(timespec="seconds")}))
            await s.commit()


async def welcome_new_staff(bot, st) -> bool:
    """Xodim ishga tushgandan KEYIN (WELCOME_DAYS kun ichida) birinchi marta ulansa — unga ham tantanali banner.
    Bir xodimga bir marta. Sinov rejimida yoki muddat o'tgan bo'lsa — yubormaydi."""
    from app.bot.notify import send_card
    if not st or not st.tg_id:
        return False
    async with Session() as s:
        row = await s.get(Setting, "sinov")
        v = (row.value or {}) if row else {}
        if v.get("on", True) or not v.get("at"):
            return False
        if datetime.now() - datetime.fromisoformat(v["at"]) > timedelta(days=WELCOME_DAYS):
            return False
        if await s.get(Setting, f"launch_sent_{st.id}"):
            return False
    role = st.current_role or (st.role_list()[0] if st.role_list() else "oqituvchi")
    name = (st.full_name or "").split()[-1] if st.full_name else "hamkasb"
    ok = await send_card(bot, st.tg_id, launch_card(role), launch_caption(name, role))
    if ok:
        await _mark_sent(st.id)
    return ok


@router.message(F.text == K.B_LAUNCH)
@router.message(Command("boshlash"))
async def launch_menu(m: Message) -> None:
    """/boshlash — «Haqiqiy ishni boshlash» (yoki ishga tushgan bo'lsa «🧹 tozalash») oynasini ochadi. Asosiy menyudan olib tashlangan."""
    if not await _boss(m.from_user.id):
        return
    async with Session() as s:
        if not await is_test(s):
            prev = await _clean_preview(s)
            await m.answer("✅ Bot allaqachon haqiqiy ishda.\n\n🧹 <b>Eski tarixni tozalash</b> (faqat 1-dekabrdan OLDINGI yozuvlar; "
                           "bugungi va keyingi ishlarga tegilmaydi):\n" + "\n".join(prev or ["o'chiriladigan narsa yo'q"])
                           + "\n\nTozalagach tantanali xabar xodimlarga qayta yuboriladi va veb bosh sahifada yana 72 soat ko'rinadi.",
                           reply_markup=IM(inline_keyboard=[[IB(text="🧹 Tozalash va e'lonni qayta yuborish", callback_data="glc")],
                                                            [IB(text="❌ Hozircha emas", callback_data="gln")]]))
            return
        cnt = await counts(s)
    await m.answer(_ask_text(cnt), reply_markup=_ask_kb())


@router.callback_query(F.data == "glc")
async def golive_clean(c: CallbackQuery, state: FSMContext) -> None:
    """Allaqachon ishda: eski tarixni tozalash + e'lonni qayta yuborish (pul yozuvlariga tegilmaydi)."""
    from app.bot.pin import need_pin
    st = await _boss(c.from_user.id)
    if not st:
        await c.answer("Faqat rahbar.", show_alert=True)
        return
    if await need_pin(c, state):
        return
    from app.ops.dec1 import full_clean
    async with Session() as s:
        clog = await full_clean(s, apply=True)
        await S.audit(s, st, "tarix_tozalash")
        await s.commit()
    await c.answer()
    await set_banner()
    await _celebrate(c.bot, c.from_user.id)
    await c.message.edit_text("✅ <b>Eski tarix tozalandi.</b> Tantanali xabar qayta yuborildi, veb'da yana 72 soat ko'rinadi.\n\n"
                              + "\n".join(x for x in clog if x.startswith(("Fizika", "Ko'chdi", "Sinov", "Tozalash", "O'chiriladigan")))[:1500])
