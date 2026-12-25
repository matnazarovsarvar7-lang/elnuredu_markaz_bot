from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import settings
from app.db.models import Base

# Bazadagi vaqtlar (created_at = now()) har doim UTC da yoziladi — hisob-kitob shunga asoslangan.
_connect = {"server_settings": {"timezone": "UTC"}} if settings.database_url.startswith("postgresql+asyncpg") else {}
engine = create_async_engine(settings.database_url, pool_pre_ping=True, connect_args=_connect)
Session = async_sessionmaker(engine, expire_on_commit=False)


# Mavjud bazaga yangi ustunlar (create_all ularni qo'shmaydi)
MIGRATIONS = [
    "ALTER TABLE web_logins ADD COLUMN rozi VARCHAR(10)",
    "ALTER TABLE learn_questions ADD COLUMN link VARCHAR(20)",
    "ALTER TABLE learn_questions ADD COLUMN part VARCHAR(20)",
    "ALTER TABLE learn_progress ADD COLUMN rev_stage INTEGER",
    "ALTER TABLE learn_progress ADD COLUMN rev_due DATE",
    "ALTER TABLE moc_seats ADD COLUMN online JSON",
    "ALTER TABLE test_questions ADD COLUMN topic VARCHAR(120)",
    "ALTER TABLE cash_closes ADD COLUMN given INTEGER",
    "ALTER TABLE attendance ADD COLUMN absence_note VARCHAR(300)",
    "ALTER TABLE exam_results ADD COLUMN topics JSON",
    "ALTER TABLE print_books ADD COLUMN price INTEGER",
    "ALTER TABLE print_books ADD COLUMN bought BOOLEAN DEFAULT FALSE",
    "ALTER TABLE print_jobs ADD COLUMN auto_price INTEGER",
    "ALTER TABLE print_jobs ADD COLUMN bought BOOLEAN DEFAULT FALSE",
    "ALTER TABLE murojaatlar ADD COLUMN to_staff_id INTEGER REFERENCES staff(id)",
    "ALTER TABLE payments ADD COLUMN batch VARCHAR(36)",
    "ALTER TABLE enrollments ADD COLUMN tier INTEGER",
    # import paytida guruh narxi price_override ga yozilgan edi -> toifaga o'tkazamiz
    "UPDATE enrollments SET tier = CASE price_override WHEN 200000 THEN 1 WHEN 300000 THEN 2 WHEN 350000 THEN 3 END, "
    "price_override = NULL WHERE tier IS NULL AND price_override IN (200000, 300000, 350000)",
    "ALTER TABLE tasks ADD COLUMN file_id VARCHAR(200)",
    "ALTER TABLE tasks ADD COLUMN file_kind VARCHAR(10)",
    "ALTER TABLE tasks ADD COLUMN done_file_id VARCHAR(200)",
    "ALTER TABLE tasks ADD COLUMN done_file_kind VARCHAR(10)",
    "ALTER TABLE tasks ADD COLUMN recurring_id INTEGER",
    "ALTER TABLE lessons ADD COLUMN homework_file_id VARCHAR(200)",
    "ALTER TABLE lessons ADD COLUMN homework_file_kind VARCHAR(10)",
    "ALTER TABLE lessons ADD COLUMN homework_files JSON",
    "ALTER TABLE test_questions ADD COLUMN figure TEXT",
    "ALTER TABLE test_papers ADD COLUMN unsure JSON",
    "ALTER TABLE test_papers ADD COLUMN via VARCHAR(10)",
    "ALTER TABLE test_papers ADD COLUMN started_at TIMESTAMP",
    "ALTER TABLE test_papers ADD COLUMN submitted_at TIMESTAMP",
    "ALTER TABLE test_papers ADD COLUMN draft VARCHAR(100)",
    "ALTER TABLE test_papers ADD COLUMN leaves INTEGER DEFAULT 0",
    "ALTER TABLE parents ADD COLUMN relation VARCHAR(20)",
    "ALTER TABLE parents ADD COLUMN workplace VARCHAR(120)",
    "ALTER TABLE students ALTER COLUMN school TYPE VARCHAR(120)",
    "ALTER TABLE enrollments ADD COLUMN outcome VARCHAR(20)",
    "ALTER TABLE enrollments ADD COLUMN outcome_file VARCHAR(250)",
    "ALTER TABLE enrollments ADD COLUMN outcome_at DATE",
    "ALTER TABLE enrollments ADD COLUMN leave_debt INTEGER",
    "ALTER TABLE enrollments ADD COLUMN leave_debt_status VARCHAR(20)",
    "ALTER TABLE lessons ADD COLUMN homework_at TIMESTAMP",
    "ALTER TABLE lessons ADD COLUMN homework_by INTEGER",
    "ALTER TABLE exams ADD COLUMN monthly BOOLEAN DEFAULT FALSE",
    "ALTER TABLE exams ADD COLUMN test_id INTEGER",
    "ALTER TABLE tests ADD COLUMN students JSON",
    "ALTER TABLE enrollments ADD COLUMN discount_amount INTEGER",
    "ALTER TABLE lessons ADD COLUMN homework_parts JSON",
    "ALTER TABLE attendance ADD COLUMN left_at TIMESTAMP",
    "ALTER TABLE payments ADD COLUMN void_of INTEGER",
    "ALTER TABLE payments ADD COLUMN void_reason VARCHAR(300)",
    "ALTER TABLE payments ADD COLUMN void_req_by INTEGER",
    "ALTER TABLE payments ADD COLUMN voided_at TIMESTAMP",
    "ALTER TABLE expenses ADD COLUMN void_of INTEGER",
    "ALTER TABLE expenses ADD COLUMN void_reason VARCHAR(300)",
    "ALTER TABLE expenses ADD COLUMN void_req_by INTEGER",
    "ALTER TABLE expenses ADD COLUMN voided_at TIMESTAMP",
    "ALTER TABLE service_sales ADD COLUMN void_of INTEGER",
    "ALTER TABLE service_sales ADD COLUMN void_reason VARCHAR(300)",
    "ALTER TABLE service_sales ADD COLUMN void_req_by INTEGER",
    "ALTER TABLE service_sales ADD COLUMN voided_at TIMESTAMP",
    "ALTER TABLE lessons ADD COLUMN ended_at TIMESTAMP",
    "ALTER TABLE students ADD COLUMN region VARCHAR(80)",
    "ALTER TABLE lessons ADD COLUMN cancel_reason VARCHAR(200)",
    "ALTER TABLE lessons ADD COLUMN cancel_status VARCHAR(10)",
    "ALTER TABLE lessons ADD COLUMN makeup_date DATE",
    "ALTER TABLE lessons ADD COLUMN extra BOOLEAN DEFAULT FALSE",
    "ALTER TABLE lessons ADD COLUMN makeup_penalized BOOLEAN DEFAULT FALSE",
    "ALTER TABLE lessons ADD COLUMN cancelled BOOLEAN DEFAULT FALSE",
    "ALTER TABLE service_sales ADD COLUMN job_id INTEGER",
    "ALTER TABLE service_sales ADD COLUMN student_id INTEGER",
    "ALTER TABLE service_sales ADD COLUMN owner_id INTEGER",
    "ALTER TABLE exams ADD COLUMN cert_done BOOLEAN DEFAULT FALSE",
]


async def init_db() -> None:
    from sqlalchemy import text
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    for sql in MIGRATIONS:
        try:
            async with engine.begin() as conn:
                await conn.execute(text(sql))
        except Exception:
            pass  # ustun allaqachon bor
    # Qisqa matn ustunlarini kengaytirish (Postgres uzunlikni qat'iy tekshiradi)
    if engine.dialect.name == "postgresql":
        async with engine.begin() as conn:
            rows = (await conn.execute(text(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND data_type = 'character varying' "
                "AND character_maximum_length < 20"))).all()
        for tname, cname in rows:
            try:
                async with engine.begin() as conn:
                    await conn.execute(text(
                        f'ALTER TABLE "{tname}" ALTER COLUMN "{cname}" TYPE VARCHAR(20)'))
            except Exception:
                pass
    await _one_time_fixes()
    await _enrollment_unique()


async def _enrollment_unique() -> None:
    """Bir o'quvchi bir guruhda ikki marta FAOL bo'lolmaydi: avval takrorlarni birlashtirib, keyin bazada qulf qo'yiladi."""
    from sqlalchemy import text
    from app import dedupe
    try:
        async with Session() as s:
            n = await dedupe.merge_enrollments(s)
            await s.commit()
            if n:
                import logging
                logging.getLogger(__name__).warning("Takror guruh yozuvlari birlashtirildi: %s", n)
        async with engine.begin() as conn:
            await conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ux_enr_active ON enrollments (student_id, group_id) WHERE active"))
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Takror yozuvlar qulfi o'rnatilmadi")


async def _fix_kassa_2026_11_10(s) -> None:
    """10-noyabr: kassa kech (21:38) ochilgani uchun shu kuni rahbar qabul qilgan pullar hisobga kirmay qolgan.
    Kassa boshini 10-noyabr 00:00 ga suramiz: bugungi barcha topshirishlar, avanslar, karta to'lovlari joyiga tushadi.
    Xarajat puliga xato yozilgan 550 000 (bu o'quvchilar puli edi) olib tashlanadi — xarajat puli 0 dan boshlanadi."""
    from datetime import datetime, timedelta
    from sqlalchemy import delete, func, select
    from app.db.models import Expense, KassaMove, Setting
    if await s.get(Setting, "fix_2026_11_10_kassa"):
        return
    s.add(Setting(key="fix_2026_11_10_kassa", value={"done": True}))
    row, test = await s.get(Setting, "kassa_v2"), await s.get(Setting, "sinov")
    if row and test and (test.value or {}).get("on"):
        at = datetime.fromisoformat(row.value["at"])
        if (at + timedelta(hours=5)).date() == datetime(2026, 11, 10).date():
            new = datetime(2026, 11, 9, 19, 0)                   # 10.11 00:00 mahalliy = 09.11 19:00 UTC
            row.value = {**row.value, "at": new.isoformat(), "moved_from": row.value["at"]}
            await s.execute(delete(KassaMove).where(KassaMove.kassa == "kichik", KassaMove.kind == "boshlang"))
            spent = (await s.execute(select(func.coalesce(func.sum(Expense.amount), 0)).where(
                Expense.source == "kichik", Expense.method == "naqd", Expense.status == "tasdiq",
                Expense.created_at >= new, Expense.created_at < at))).scalar() or 0
            # kassa ochilishidan oldingi xarajatlar eski tartibda edi — xarajat puli manfiyga tushmasin
            s.add(KassaMove(kassa="kichik", amount=int(spent), kind="boshlang", note="10.11 tuzatish"))
    await s.commit()


async def _fix_petty_2026_11_11(s) -> None:
    """Rahbar aniqlik kiritdi: 10.11 dagi 550 000 — o'quvchilar puli emas, rahbar bergan XARAJAT PULI.
    Moliyadagi o'quvchilar pulidan olib, xarajat puliga o'tkazamiz (rahbar kassasi o'zgarmaydi)."""
    from app.db.models import KassaMove, Setting
    if await s.get(Setting, "fix_2026_11_11_petty"):
        return
    s.add(Setting(key="fix_2026_11_11_petty", value={"done": True}))
    test, op, v2 = await s.get(Setting, "sinov"), await s.get(Setting, "cash_opening"), await s.get(Setting, "kassa_v2")
    if test and (test.value or {}).get("on") and op and v2:
        op.value = {**op.value, "amount": int(op.value["amount"]) - 550_000}
        s.add(KassaMove(kassa="kichik", amount=550_000, kind="tuzatish",
                        note="10.11: rahbar bergan xarajat puli (o'quvchilar pulidan ajratildi)"))
    await s.commit()


async def _one_time_fixes() -> None:
    """Rahbar qarorlarini bir marta qo'llash (keyin rahbar sozlamadan o'zgartirsa — qayta tegilmaydi)."""
    from sqlalchemy import select
    from app.db.models import Setting, Staff
    async with Session() as s:
        if not await s.get(Setting, "fix_2026_11_sinov"):
            # noyabrdagi barcha summalar sinov uchun: avtomatik oy yopish, taqsimot va qarz eslatmalari to'xtaydi,
            # rahbar «🚀 Haqiqiy ishni boshlash» ni bosguncha
            s.add(Setting(key="sinov", value={"on": True}))
            s.add(Setting(key="fix_2026_11_sinov", value={"done": True}))
            await s.commit()
        await _fix_kassa_2026_11_10(s)
        await _fix_petty_2026_11_11(s)
        if await s.get(Setting, "fix_2026_11_pay"):
            return
        for st in (await s.execute(select(Staff))).scalars():
            roles = (st.roles or "").split(",")
            if "moliya" in roles and st.oklad:
                st.oklad = 0            # moliya bo'limi okladi o'rniga barcha tushumning 2%
            if "rahbar" in roles and st.percent == 70:
                st.percent = 50         # rahbarning o'qituvchilik ulushi 50%
        s.add(Setting(key="fix_2026_11_pay", value={"done": True}))
        await s.commit()
