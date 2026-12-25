import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from app.bot.handlers import router
from app.bot.terms import router as terms_router
from app.bot.payments import router as pay_router
from app.bot.edit import router as edit_router
from app.bot.manage import router as manage_router
from app.bot.holidays import router as holidays_router
from app.bot.exam_off import router as exam_off_router
from app.bot.att_full import router as att_full_router
from app.bot.prepay import router as prepay_router
from app.bot.fee_edit import router as fee_edit_router
from app.bot.leads import router as leads_router
from app.bot.register import router as register_router
from app.bot.homework import router as homework_router
from app.bot.exams import router as exams_router
from app.bot.delegate import router as delegate_router
from app.bot.tests_flow import router as tests_router, scan_router
from app.bot.attwatch import router as attwatch_router
from app.bot.late_att import router as late_router
from app.bot.outcome import router as outcome_router
from app.bot.wall import router as wall_router
from app.bot.test_online_bot import router as test_online_router
from app.bot.status import router as status_router
from app.bot.cash import router as cash_router
from app.bot.market import router as market_router
from app.bot.finance import router as finance_router
from app.bot.salary import router as salary_router
from app.bot.achieve import router as achieve_router
from app.bot.pin import router as pin_router
from app.bot.extra import router as extra_router
from app.bot.fixes import router as fixes_router
from app.bot.reports import router as reports_router
from app.bot.vault import router as vault_router
from app.bot.funds import router as funds_router
from app.bot.golive import router as golive_router
from app.bot.roster_export import router as roster_router
from app.bot.stock import router as stock_router
from app.bot.rating import router as rating_router
from app.bot.murojaat import router as murojaat_router
from app.bot.prints import router as prints_router
from app.bot.moc import router as moc_router
from app.bot.certs import router as certs_router
from app.bot.coach import router as coach_router
from app.bot.moc_ext import router as moc_ext_router
from app.bot.analysis import router as analysis_router
from app.bot.online import router as online_router
from app.bot.cabinet import router as cabinet_router
from app.bot.nur import router as nur_router
from app.bot.onboard import router as onboard_router
from app.bot.olymp import router as olymp_router
from app.bot.boss_pay import router as boss_pay_router
from app.bot.reklama import router as reklama_router
from app.bot.att_history import router as att_history_router
from app.config import settings
from app.db.session import init_db
from app.bot.jobs import setup as setup_jobs


async def ensure_owner() -> None:
    """Birinchi ishga tushirishda rahbar .env dagi OWNER_PHONE bilan kira olsin."""
    from sqlalchemy import select
    from app.db.models import Staff
    from app.db.session import Session
    from app.services import norm_phone
    phone = norm_phone(settings.owner_phone)
    if not phone:
        return
    async with Session() as s:
        st = (await s.execute(select(Staff).where(Staff.phone == phone))).scalar_one_or_none()
        if not st:
            s.add(Staff(full_name="Rahbar", phone=phone, roles="rahbar", current_role="rahbar"))
            await s.commit()


async def announce_scanner(bot: Bot) -> None:
    """Bir marta: o'qituvchilarga yangi menyu (📷 Skaner tugmasi bilan) yuboriladi."""
    from app.db.session import Session
    from sqlalchemy import select
    from app.db.models import Setting, Staff
    from app.bot import keyboards as K
    async with Session() as s:
        if await s.get(Setting, "menu_scan_v1"):
            return
        s.add(Setting(key="menu_scan_v1", value={"on": True}))
        staff = list((await s.execute(select(Staff).where(Staff.tg_id.is_not(None)))).scalars())
        await s.commit()
    for st in staff:
        if st.current_role not in ("oqituvchi", "yordamchi", "rahbar"):
            continue
        try:
            await bot.send_message(st.tg_id, "📷 <b>Yangi: jonli skaner</b>\nPastki menyudagi «📷 Skaner» tugmasini "
                                   "bosing — kamera ochiladi. Javob varaqlarini birin-ketin kameraga tuting: bot har "
                                   "bir varaqning o'quvchisi va guruhini QR koddan o'zi aniqlaydi. Tugatgach "
                                   "«✅ Tugatdim» — natijalar shu yerga keladi.",
                                   reply_markup=K.staff_menu(st.current_role, len(st.role_list()) > 1))
        except Exception:
            pass


async def announce_menu_v2(bot: Bot) -> None:
    """Bir marta: hamma xodimga yangi (ixcham) menyu; rahbarga — bo'limlar haqida qisqa izoh."""
    from app.db.session import Session
    from sqlalchemy import select
    from app.db.models import Setting, Staff
    from app.bot import keyboards as K
    async with Session() as s:
        if await s.get(Setting, "menu_v2"):
            return
        s.add(Setting(key="menu_v2", value={"on": True}))
        staff = list((await s.execute(select(Staff).where(Staff.tg_id.is_not(None), Staff.active))).scalars())
        await s.commit()
    for st in staff:
        role = st.current_role or (st.role_list() or ["oqituvchi"])[0]
        text = ("✨ <b>Menyu yangilandi</b> — ixchamroq bo'ldi.\n" + (
            "Eng ko'p ishlatiladiganlar asosiy menyuda, qolganlari uchta bo'limda:\n"
            "🎓 Ta'lim · 💰 Moliya · 🏢 Boshqaruv. Qaytish — «⬅️ Asosiy menyu».\n"
            "Har tugma nima qilishi — «ℹ️ Yordam»." if role == "rahbar" else
            "Har tugma nima qilishi — «ℹ️ Yordam»."))
        try:
            await bot.send_message(st.tg_id, text, reply_markup=K.staff_menu(role, len(st.role_list()) > 1))
        except Exception:
            pass


async def announce_menu_v3(bot: Bot) -> None:
    """Bir marta: imtihonlar bo'limi va soddalashgan Ta'lim menyusi haqida xabar + yangi klaviatura."""
    from app.db.session import Session
    from sqlalchemy import select
    from app.db.models import Setting, Staff
    from app.bot import keyboards as K
    async with Session() as s:
        if await s.get(Setting, "menu_v3"):
            return
        s.add(Setting(key="menu_v3", value={"on": True}))
        staff = list((await s.execute(select(Staff).where(Staff.tg_id.is_not(None), Staff.active))).scalars())
        await s.commit()
    for st in staff:
        role = st.current_role or (st.role_list() or ["oqituvchi"])[0]
        if role not in ("rahbar", "oqituvchi", "yordamchi", "admin", "moliya"):
            continue
        maker = role in ("rahbar", "oqituvchi", "yordamchi")
        text = ("✨ <b>Menyu soddalashdi</b>\n"
                + ("• «🎓 Imtihonlar» — ichida: MOC, Online MOC, Olimpiada, Attestatsiya, PDF nazorat, Tashqi test "
                   "(har biri bitta bosishda boshlanadi)\n" if maker else
                   "• «🎓 MOC imtihonlar» endi «🎓 Imtihonlar» deb ataladi\n")
                + ("• «🧪 Testlar» endi «📝 Nazoratlar» ichida\n" if role in ("rahbar", "oqituvchi", "yordamchi") else "")
                + "• «📖 Kutubxona» endi «🖨 Chop etish» ichida")
        try:
            await bot.send_message(st.tg_id, text, reply_markup=K.staff_menu(role, len(st.role_list()) > 1))
        except Exception:
            pass


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    await init_db()
    await ensure_owner()
    from app.learn_api import ensure_seed
    await ensure_seed()
    from app.learn_files import load_repo
    try:
        new_topics = await load_repo()                 # repodagi tayyor mavzular saytga o'zi qo'yiladi
    except Exception:
        new_topics = []
        logging.exception("Mavzu fayllari qo'yilmadi")
    from app.db.session import Session as _Sess
    from app import payroll as _PR, services as _S
    async with _Sess() as _s:                      # dam olish kunlari va oylik sanasi — sinxron tekshiruvlar uchun
        await _S.load_holidays(_s)
        await _PR.load_payday(_s)
    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    if new_topics:
        from app.bot.learn_load import tell_boss
        await tell_boss(bot, new_topics)
    from app.bot.style import Colors
    bot.session.middleware(Colors())                   # tasdiqlash yashil, rad etish qizil
    dp = Dispatcher()
    from app.bot.notify import menu_reset_middleware
    dp.message.outer_middleware(menu_reset_middleware)
    # /start har doim birinchi: boshlangan amal (to'lov, tahrir) o'rtasida ham ishlaydi
    from app.bot.handlers import start as start_handler
    from aiogram import Router
    from aiogram.filters import CommandStart
    top = Router()
    top.message.register(start_handler, CommandStart())
    dp.include_router(top)
    from app.bot import nav
    nav.setup(dp, bot)
    from app.bot.money_digest import router as money_digest_router
    dp.include_router(money_digest_router)
    from app.bot.dup_students import router as dup_router
    dp.include_router(dup_router)
    from app.bot.waived import router as waived_router
    dp.include_router(waived_router)
    dp.include_router(nav.router)
    dp.include_router(cabinet_router)
    dp.include_router(nur_router)
    dp.include_router(terms_router)
    from app.bot import center, guest, revise
    for r in (guest.router, center.router, revise.router):
        dp.include_router(r)
    dp.include_router(onboard_router)
    from app.bot.weblogin import router as weblogin_router
    dp.include_router(weblogin_router)
    from app.bot.learn_load import router as learn_load_router
    dp.include_router(learn_load_router)
    dp.include_router(online_router)
    dp.include_router(olymp_router)
    dp.include_router(scan_router)
    dp.include_router(pin_router)
    dp.include_router(pay_router)
    dp.include_router(manage_router)
    dp.include_router(holidays_router)
    dp.include_router(exam_off_router)
    dp.include_router(att_full_router)
    dp.include_router(prepay_router)
    dp.include_router(fee_edit_router)
    dp.include_router(coach_router)
    dp.include_router(leads_router)
    dp.include_router(register_router)
    dp.include_router(homework_router)
    dp.include_router(status_router)
    dp.include_router(cash_router)
    dp.include_router(market_router)
    dp.include_router(finance_router)
    dp.include_router(salary_router)
    dp.include_router(boss_pay_router)
    dp.include_router(reklama_router)
    dp.include_router(att_history_router)
    dp.include_router(achieve_router)
    dp.include_router(extra_router)
    dp.include_router(fixes_router)
    dp.include_router(reports_router)
    dp.include_router(vault_router)
    dp.include_router(funds_router)
    dp.include_router(golive_router)
    dp.include_router(roster_router)
    dp.include_router(stock_router)
    dp.include_router(rating_router)
    dp.include_router(murojaat_router)
    dp.include_router(prints_router)
    dp.include_router(moc_router)
    dp.include_router(moc_ext_router)
    dp.include_router(analysis_router)
    dp.include_router(certs_router)
    dp.include_router(tests_router)
    dp.include_router(attwatch_router)
    dp.include_router(outcome_router)
    dp.include_router(wall_router)
    dp.include_router(test_online_router)
    dp.include_router(late_router)
    dp.include_router(exams_router)
    dp.include_router(delegate_router)
    dp.include_router(edit_router)
    dp.include_router(router)
    setup_jobs(bot)
    await guest.setup_profile(bot)
    await announce_scanner(bot)
    await announce_menu_v2(bot)
    await announce_menu_v3(bot)
    from app.bot.holidays import apply_dec28
    await apply_dec28(bot)
    from app.bot.exam_off import apply_exam_off
    await apply_exam_off(bot)
    from app.bot.att_history import lock_old
    await lock_old(bot)
    from app import agent_api
    await agent_api.start(bot)          # printer dasturi uchun API (faqat ichki port, tashqariga Caddy orqali)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
