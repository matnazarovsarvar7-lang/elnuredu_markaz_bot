"""Bot va baza orasidagi asosiy amallar (handlerlardan mustaqil, test qilinadi)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import (Attendance, AuditLog, CoinTx, Enrollment, Group, Lesson, Parent, Payment,
                           Setting, Staff, Student)
from app.logic import coins as C
from app.logic.calendar import is_lesson_day
from app.logic.money import round_to, DEFAULT_TIER_PRICES, Discount, month_due

ROLE_TITLES = {"rahbar": "Rahbar", "moliya": "Moliya", "admin": "Admin",
               "oqituvchi": "O'qituvchi", "yordamchi": "Yordamchi o'qituvchi", "otaona": "👪 Ota-ona (farzandim)"}


def norm_phone(raw: str | None) -> str | None:
    if not raw:
        return None
    d = re.sub(r"\D", "", raw)
    if len(d) == 9:
        d = "998" + d
    if len(d) != 12 or not d.startswith("998"):
        return None
    return "+" + d


def fmt_som(n: int) -> str:
    return f"{n:,}".replace(",", " ") + " so'm"


async def get_rules(s: AsyncSession) -> dict:
    row = await s.get(Setting, "coin_rules")
    return {**C.DEFAULT_RULES, **(row.value if row else {})}


async def tier_price_history(s: AsyncSession) -> list[dict]:
    """[{"from": "2026-01", "prices": {"1": 200000, ...}}, ...] — eskidan yangiga."""
    row = await s.get(Setting, "tier_prices")
    hist = (row.value or {}).get("history") if row else None
    return hist or [{"from": "2000-01", "prices": {str(k): v for k, v in DEFAULT_TIER_PRICES.items()}}]


async def get_tier_prices(s: AsyncSession, year: int | None = None, month: int | None = None) -> dict[int, int]:
    """Berilgan oy uchun amaldagi toifa narxlari (narx o'zgarsa o'tgan oylar eski narxda qoladi)."""
    hist = await tier_price_history(s)
    key = f"{year:04d}-{month:02d}" if year else "9999-12"
    cur = hist[0]
    for h in hist:
        if h["from"] <= key:
            cur = h
    return {int(k): v for k, v in cur["prices"].items()}


async def set_tier_price(s: AsyncSession, tier: int, price: int, from_month: str, by: Staff | None) -> None:
    hist = await tier_price_history(s)
    base = dict(hist[-1]["prices"])
    base[str(tier)] = price
    hist = [h for h in hist if h["from"] != from_month] + [{"from": from_month, "prices": base}]
    hist.sort(key=lambda h: h["from"])
    row = await s.get(Setting, "tier_prices") or Setting(key="tier_prices", value={})
    row.value = {"history": hist}
    s.add(row)
    await audit(s, by, "narx_toifa", tier=tier, price=price, from_month=from_month)


async def audit(s: AsyncSession, actor: Staff | None, action: str, /, **details) -> None:
    s.add(AuditLog(staff_id=actor.id if actor else None, role=actor.current_role if actor else None,
                   action=action, details=details))


# ---------- kim kirdi ----------
@dataclass
class Who:
    staff: Staff | None = None
    parent: Parent | None = None
    student: Student | None = None
    via_staff: Staff | None = None       # xodim hozir «ota-ona» rolida
    can_parent: bool = False             # xodimning o'z farzandi markazda o'qiydi


async def staff_parent(s: AsyncSession, st: Staff) -> Parent | None:
    """Xodimning ota-ona yozuvi (telefoni yoki Telegram akkaunti bir xil bo'lsa)."""
    conds = []
    if st.phone:
        conds.append(Parent.phone == st.phone)
    if st.tg_id:
        conds.append(Parent.tg_id == st.tg_id)
    if not conds:
        return None
    from sqlalchemy import or_
    return (await s.execute(select(Parent).where(or_(*conds)).options(selectinload(Parent.children))
                            .order_by(Parent.id))).scalars().first()


async def who_by_tg(s: AsyncSession, tg_id: int) -> Who:
    st = (await s.execute(select(Staff).where(Staff.tg_id == tg_id, Staff.active))).scalar_one_or_none()
    if st:
        par = await staff_parent(s, st)
        if st.current_role == "otaona" and par:
            return Who(parent=par, via_staff=st)
        return Who(staff=st, can_parent=bool(par and par.children))
    p = (await s.execute(select(Parent).where(Parent.tg_id == tg_id)
                         .options(selectinload(Parent.children)))).scalars().first()
    if p and p.children:
        return Who(parent=p)
    stu = (await s.execute(select(Student).where(Student.tg_id == tg_id))).scalars().first()
    if stu:
        return Who(student=stu)
    healed = await heal_by_phone(s, tg_id)                  # raqam keyin boshqa kartaga o'tgan bo'lsa — qayta ulaydi
    if healed:
        return healed
    return Who(parent=p) if p else Who()


async def known_phones(s: AsyncSession, tg_id: int) -> list[str]:
    """Shu Telegram akkaunt oldin ko'rsatgan raqamlar: kirish profili + (eski) ota-ona/o'quvchi kartasi."""
    out: list[str] = []
    row = await s.get(Setting, f"prof:{tg_id}")
    if row and isinstance(row.value, dict):
        out.append(row.value.get("phone"))
    out += list((await s.execute(select(Parent.phone).where(Parent.tg_id == tg_id))).scalars())
    out += list((await s.execute(select(Student.phone).where(Student.tg_id == tg_id))).scalars())
    seen: list[str] = []
    for x in out:
        n = norm_phone(x)
        if n and n not in seen:
            seen.append(n)
    return seen


async def heal_by_phone(s: AsyncSession, tg_id: int) -> Who | None:
    """Odam oldin ro'yxatdan o'tgan, keyin admin raqamni boshqa kartaga (ota-onadan o'quvchiga va h.k.) ko'chirgan:
    Telegram ulanishi uzilib qolgan. Raqam bo'yicha mos kartaga qayta bog'laymiz (ulanmagan yoki o'zining kartasiga)."""
    for ph in await known_phones(s, tg_id):
        for cand in {ph, ph[1:], ph[4:]}:                   # +998901234567 / 998... / 901234567 — eski yozuvlar uchun
            stu = (await s.execute(select(Student).where(Student.phone == cand, Student.status != "ketgan",
                                                         (Student.tg_id.is_(None)) | (Student.tg_id == tg_id)))).scalars().first()
            par = (await s.execute(select(Parent).where(Parent.phone == cand, (Parent.tg_id.is_(None)) | (Parent.tg_id == tg_id))
                                   .options(selectinload(Parent.children)))).scalars().first()
            if par and par.children:
                par.tg_id, par.bot_blocked_at = tg_id, None
                await s.commit()
                return Who(parent=par)
            if stu:
                stu.tg_id, stu.bot_blocked_at = tg_id, None
                await s.commit()
                return Who(student=stu)
    return None


async def adopt_phone(s: AsyncSession, student: Student) -> int | None:
    """Admin o'quvchining raqamini kiritdi/o'zgartirdi: shu raqam bilan botga oldin kirgan odam (eski ota-ona yozuvi
    yoki kirish profili) bo'lsa — darhol shu o'quvchiga bog'laydi. Bog'langan tg_id ni qaytaradi."""
    n = norm_phone(student.phone)
    if not n or student.tg_id:
        return None
    tg = None
    for par in (await s.execute(select(Parent).where(Parent.phone == n, Parent.tg_id.is_not(None)))).scalars():
        if not (await s.execute(select(Parent).where(Parent.id == par.id).options(selectinload(Parent.children)))).scalar_one().children:
            tg = par.tg_id                                  # ota-ona kartasidan chiqarilgan eski yozuv
            break
    if tg is None:
        for row in (await s.execute(select(Setting).where(Setting.key.like("prof:%")))).scalars():
            if isinstance(row.value, dict) and norm_phone(row.value.get("phone")) == n:
                tg = int(row.key.split(":", 1)[1])
                break
    if tg is None:
        return None
    if (await s.execute(select(Student.id).where(Student.tg_id == tg, Student.id != student.id))).first():
        return None                                         # bu akkaunt boshqa o'quvchiga bog'langan — tegmaymiz
    student.tg_id, student.bot_blocked_at = tg, None
    await s.flush()
    return tg


async def relink_staff(s: AsyncSession, tg_id: int) -> Staff | None:
    """Xodim raqami keyin kiritilgan: odam oldin o'zi (ota-ona/o'quvchi/kabinet profili sifatida) ro'yxatdan o'tgan.
    Telefon o'sha akkauntdan tugma orqali tasdiqlangan — shu raqamli xodim kartasiga bog'laymiz (faqat tg_id bo'sh bo'lsa)."""
    if (await s.execute(select(Staff.id).where(Staff.tg_id == tg_id, Staff.active))).first():
        return None
    phones: set[str] = set()
    row = await s.get(Setting, f"prof:{tg_id}")
    if row and isinstance(row.value, dict) and row.value.get("phone"):
        phones.add(row.value["phone"])
    phones |= set((await s.execute(select(Parent.phone).where(Parent.tg_id == tg_id))).scalars())
    phones |= set((await s.execute(select(Student.phone).where(Student.tg_id == tg_id))).scalars())
    phones = {n for n in (norm_phone(x) for x in phones if x) if n}
    if not phones:
        return None
    st = (await s.execute(select(Staff).where(Staff.phone.in_(phones), Staff.active, Staff.tg_id.is_(None)))).scalars().first()
    if st:
        st.tg_id = tg_id
        if not st.current_role and st.role_list():
            st.current_role = st.role_list()[0]
    return st


async def link_by_phone(s: AsyncSession, tg_id: int, phone: str) -> Who:
    """Telefon raqam bo'yicha topib, Telegram akkauntiga bog'laydi.
    Ma'lumot kartada qoladi — yangi akkauntdan kirilsa ham hammasi qaytadi."""
    st = (await s.execute(select(Staff).where(Staff.phone == phone, Staff.active))).scalars().first()
    if st:
        st.tg_id = tg_id
        if not st.current_role and st.role_list():
            st.current_role = st.role_list()[0]
        return Who(staff=st)
    p = (await s.execute(select(Parent).where(Parent.phone == phone)
                         .options(selectinload(Parent.children)))).scalars().first()
    if p and p.children:
        p.tg_id, p.bot_blocked_at = tg_id, None
        return Who(parent=p)
    stu = (await s.execute(select(Student).where(Student.phone == phone, Student.status != "ketgan"))).scalars().first()
    if not stu and p:
        p.tg_id, p.bot_blocked_at = tg_id, None
        return Who(parent=p)
    if stu:
        stu.tg_id, stu.bot_blocked_at = tg_id, None
        return Who(student=stu)
    return Who()


# ---------- guruh va darslar ----------
async def teacher_groups(s: AsyncSession, staff: Staff, role: str) -> list[Group]:
    q = select(Group).where(Group.active)
    if role == "yordamchi":
        q = q.where(Group.assistant_id == staff.id)
    elif role != "rahbar":
        q = q.where(Group.teacher_id == staff.id)
    return list((await s.execute(q.order_by(Group.start_time))).scalars())


def todays_groups(groups: list[Group], today: date) -> list[Group]:
    if holiday_cached(today) is not None:          # dam olish kuni — dars yo'q
        return []
    return [g for g in groups if is_lesson_day(today, g.days)]


# ---------- dam olish kunlari (butun markaz) ----------
# Setting «holidays»: {"items": [{"start": "2026-12-31", "end": "2027-01-02", "note": "Yangi yil", "by": staff_id}]}
# Dam olish kuni: darslar bo'lmaydi, nazoratlar bekor, jarima/bonus ballari yozilmaydi.
# O'quvchi to'lovi va o'qituvchi ulushi O'ZGARMAYDI (oylik narx dars kunlariga emas, to'lovga bog'liq).
HOLIDAY_KEY = "holidays"
_HOL: list[tuple[date, date, str]] = []


def holiday_cached(d: date) -> str | None:
    """Sinxron tekshiruv (oxirgi yuklangan ro'yxat bo'yicha): dam olish kuni bo'lsa izohi ('' ham bo'lishi mumkin), aks holda None."""
    for a, b, note in _HOL:
        if a <= d <= b:
            return note
    return None


async def load_holidays(s: AsyncSession) -> list[dict]:
    row = await s.get(Setting, HOLIDAY_KEY)
    items = list((row.value or {}).get("items", [])) if row else []
    _HOL[:] = [(date.fromisoformat(x["start"]), date.fromisoformat(x["end"]), x.get("note") or "") for x in items]
    return items


OPENING_FROM = (2027, 1)       # 2026-dekabr summalari o'zgarmaydi


async def month_opening_off(s: AsyncSession, year: int, month: int) -> frozenset[date]:
    """Oy BOSHIDAGI uzluksiz tatil kunlari (masalan 1–3-yanvar): darslar shundan keyin boshlanadi, ulush ham shu darslarga
    bo'linadi. Oy ichida keyin qo'shilgan dam olish kunlari kirmaydi — aytilgan summalar o'zidan o'zi o'zgarmasin."""
    out = set()
    if (year, month) >= OPENING_FROM:
        await load_holidays(s)
        d = date(year, month, 1)
        while d.month == month and holiday_cached(d) is not None:
            out.add(d)
            d += timedelta(days=1)
    return frozenset(out)


async def holiday_on(s: AsyncSession, d: date) -> str | None:
    await load_holidays(s)
    return holiday_cached(d)


async def attendance_roster(s: AsyncSession, group_id: int, on: date, holiday_ok: bool = False) -> tuple[list[Enrollment], set[int]]:
    """Davomat uchun: faol, qo'shilgan o'quvchilar — MUZLATILGANLAR HAM (qaytib kelsa o'qituvchi belgilay olsin).
    -> (ro'yxat, shu kuni alohida muzlatilganlar id si). Butun guruh to'xtatilgan bo'lsa — bo'sh.
    holiday_ok — markaz dam olish kunida ham ro'yxat qaytadi (guruhning o'zi to'xtatilgan bo'lsa — baribir bo'sh)."""
    from app.db.models import Freeze
    if await (group_frozen if holiday_ok else group_paused)(s, group_id, on):
        return [], set()
    q = (select(Enrollment).join(Student)
         .where(Enrollment.group_id == group_id, Enrollment.active, Enrollment.join_date <= on,
                Student.status != "ketgan")
         .options(selectinload(Enrollment.student)).order_by(Student.full_name))
    rows = list((await s.execute(q)).scalars())
    frozen = set((await s.execute(select(Freeze.enrollment_id).where(
        Freeze.enrollment_id.in_([e.id for e in rows] or [0]), Freeze.start <= on, Freeze.end >= on))).scalars())
    return rows, frozen


async def group_roster(s: AsyncSession, group_id: int, on: date) -> list[Enrollment]:
    """Shu kuni darsga kelishi kerak bo'lganlar: faol, qo'shilgan, muzlatilmagan (guruh to'xtatilmagan)."""
    rows, frozen = await attendance_roster(s, group_id, on)
    return [e for e in rows if e.id not in frozen]


async def group_members(s: AsyncSession, group_id: int, on: date) -> list[Enrollment]:
    """Guruh a'zolari — dam olish kunida ham (dars yo'q, lekin onlayn test, xabar va o'quvchilar soni uchun kerak)."""
    rows, frozen = await attendance_roster(s, group_id, on, holiday_ok=True)
    return [e for e in rows if e.id not in frozen]


async def get_or_create_lesson(s: AsyncSession, group_id: int, on: date) -> Lesson:
    les = (await s.execute(select(Lesson).where(Lesson.group_id == group_id, Lesson.date == on))).scalar_one_or_none()
    if not les:
        les = Lesson(group_id=group_id, date=on)
        s.add(les)
        await s.flush()
    return les


async def add_coins(s: AsyncSession, student: Student, amount: int, kind: str, reason: str,
                    by: Staff | None = None) -> None:
    if not amount:
        return
    if amount > 0 and await is_relative(s, student.id):
        return                      # yaqin qarindoshlarga coin berilmaydi
    student.coins += amount
    s.add(CoinTx(student_id=student.id, amount=amount, kind=kind, reason=reason,
                 by_staff_id=by.id if by else None))


async def save_attendance(s: AsyncSession, lesson: Lesson, marks: dict[int, str], by: Staff) -> dict[str, int]:
    """marks: {enrollment_id: 'k'|'l'|'y'}. Coinlar farq bo'yicha beriladi (qayta saqlansa ham to'g'ri)."""
    rules = await get_rules(s)
    counts = {"k": 0, "l": 0, "y": 0}
    for enr_id, mark in marks.items():
        att = (await s.execute(select(Attendance).where(Attendance.lesson_id == lesson.id,
                                                        Attendance.enrollment_id == enr_id))).scalar_one_or_none()
        old = att.mark if att else None
        if not att:
            att = Attendance(lesson_id=lesson.id, enrollment_id=enr_id)
            s.add(att)
        att.mark = mark
        counts[mark] += 1
        delta = C.attendance_coin(mark, rules) - C.attendance_coin(old, rules)
        if delta:
            enr = await s.get(Enrollment, enr_id, options=[selectinload(Enrollment.student)])
            if enr.student.status == "faol" and await coins_allowed(s, enr.student, lesson.date):
                await add_coins(s, enr.student, delta, "davomat", f"Davomat {lesson.date:%d.%m}", by)
    lesson.confirmed_at = lesson.confirmed_at or datetime.now()
    await audit(s, by, "davomat", lesson_id=lesson.id, **counts)
    return counts


async def save_homework(s: AsyncSession, lesson: Lesson, marks: dict[int, str], by: Staff) -> None:
    """Kelmaganlarga vazifa belgilanmaydi."""
    rules = await get_rules(s)
    for enr_id, hw in marks.items():
        att = (await s.execute(select(Attendance).where(Attendance.lesson_id == lesson.id,
                                                        Attendance.enrollment_id == enr_id))).scalar_one_or_none()
        if not att or att.mark == "y":
            continue
        delta = C.homework_coin(hw, rules) - C.homework_coin(att.homework, rules)
        att.homework = hw
        if delta:
            enr = await s.get(Enrollment, enr_id, options=[selectinload(Enrollment.student)])
            if await coins_allowed(s, enr.student, lesson.date):
                await add_coins(s, enr.student, delta, "vazifa", f"Vazifa {lesson.date:%d.%m}", by)
    await audit(s, by, "vazifa", lesson_id=lesson.id)


GRADES = ("alo", "yaxshi", "qoniqarli", "yomon")
GRADE_NAMES = {"alo": "A'lo", "yaxshi": "Yaxshi", "qoniqarli": "Qoniqarli", "yomon": "Yomon"}


async def save_grades(s: AsyncSession, lesson: Lesson, marks: dict[int, str | None], by: Staff) -> list[tuple[int, str]]:
    """Baholarni saqlaydi; «a'lo» uchun coin (qayta o'zgartirilsa farqi hisoblanadi). Yangi qo'yilgan baholarni qaytaradi."""
    rules = await get_rules(s)
    alo = int(rules.get("grade_alo", 1))
    changed = []
    for enr_id, g in marks.items():
        att = (await s.execute(select(Attendance).where(Attendance.lesson_id == lesson.id,
                                                        Attendance.enrollment_id == enr_id))).scalar_one_or_none()
        if not att or att.mark == "y" or att.grade == g:
            continue
        delta = (alo if g == "alo" else 0) - (alo if att.grade == "alo" else 0)
        att.grade = g
        enr = await s.get(Enrollment, enr_id, options=[selectinload(Enrollment.student)])
        if delta and await coins_allowed(s, enr.student, lesson.date):
            await add_coins(s, enr.student, delta, "baho", f"Baho {lesson.date:%d.%m}", by)
        if g:
            changed.append((enr.student_id, g))
    await audit(s, by, "baho", lesson_id=lesson.id)
    return changed


# ---------- to'lov va qarz ----------
async def enrollment_fee(s: AsyncSession, enr: Enrollment, year: int | None = None, month: int | None = None) -> int:
    if enr.price_override:
        return enr.price_override
    prices = await get_tier_prices(s, year, month)
    return prices[enr.tier or enr.student.tier]


async def paid_for_month(s: AsyncSession, enr_id: int, month: str) -> int:
    rows = (await s.execute(select(Payment.amount).where(Payment.enrollment_id == enr_id, Payment.month == month,
                                                         Payment.status == "tasdiq"))).scalars()
    return sum(rows)


async def prepaid_after(s: AsyncSession, enr_id: int, ym: str) -> dict[str, int]:
    """Oldindan to'langan keyingi oylar (ym dan KEYIN): {"2027-01": summa}. Faqat tasdiqlangan, qaytarilganini ayirib."""
    rows = (await s.execute(select(Payment.month, Payment.amount).where(
        Payment.enrollment_id == enr_id, Payment.month > ym, Payment.status == "tasdiq"))).all()
    out: dict[str, int] = {}
    for m, a in rows:
        out[m] = out.get(m, 0) + a
    return {m: a for m, a in out.items() if a > 0}


@dataclass
class MonthStatus:
    enrollment: Enrollment
    gross: int
    payable: int
    paid: int
    waived: bool = False        # «kelmadi» qoidasi: to'lov hisoblanmagan (pastga qarang)
    wn: tuple[int, int] | None = None   # waived bo'lsa: (kelgan, kelmagan) darslar soni
    base: int = 0               # «kelmagan» qoidasisiz to'lanishi kerak summa (waived bo'lsa ham to'lov qabul qilish uchun)
    by_att: tuple[int, int, int] | None = None   # «faqat kelgan kunlari uchun»: (kelgan, oydagi darslar, hali o'tilmagan darslar)
    forgiven: bool = False      # rahbar/moliya qarori: shu oy to'lovdan kechilgan (0 so'm)
    manual: bool = False        # shu oy summasi qo'lda belgilangan (set_month_amount)
    hol_days: int = 0           # by_att rejimida: dam olish kuniga tushgani uchun hisobga KIRMAGAN darslar

    @property
    def debt(self) -> int:
        return max(0, self.payable - self.paid)

    @property
    def state(self) -> tuple[str, str]:
        """(holat, izoh): qarz | paid | free. «To'langan» faqat haqiqatan pul tushgan bo'lsa; aks holda sababi aytiladi."""
        if self.debt > 0:
            return "qarz", ""
        if self.paid > 0:
            return "paid", ""
        if self.forgiven:
            return "free", "Bu oy to'lovdan kechilgan (rahbar/moliya qarori)"
        if self.waived:
            a, b = self.wn or (0, 0)
            return "free", f"Shu oyda {a} ta darsga keldi, {b} ta darsga kelmadi — to'lov hisoblanmagan. Agar u qatnashayotgan bo'lsa, davomatni tekshiring"
        kind = getattr(self.enrollment, "discount_kind", None)
        if kind == "ijtimoiy":
            return "free", "Ijtimoiy chegirma — to'lov yo'q"
        if kind == "qarindosh":
            return "free", "Yaqin qarindosh — to'lov yo'q"
        if not self.gross:
            return "free", "Bu oy hisoblanmagan (dars bo'lmagan yoki muzlatilgan)"
        return "free", "To'lov hisoblanmagan"


async def freezes_for(s: AsyncSession, enr: Enrollment, only_fee: bool = False) -> list:
    """Shu o'quvchi-guruhga ta'sir qiladigan muzlatishlar (o'zi yoki butun guruh)."""
    from app.db.models import Freeze
    q = select(Freeze).where((Freeze.enrollment_id == enr.id) | (Freeze.group_id == enr.group_id))
    if only_fee:
        q = q.where(Freeze.recalc.in_(("auto", "tasdiq")))
    return list((await s.execute(q)).scalars())


async def is_frozen(s: AsyncSession, enr: Enrollment, d: date) -> bool:
    return any(f.start <= d <= f.end for f in await freezes_for(s, enr))


async def group_paused(s: AsyncSession, group_id: int, d: date) -> bool:
    """Shu kuni guruhda dars yo'qmi: butun guruh to'xtatilgan yoki markaz dam olish kuni."""
    return await holiday_on(s, d) is not None or await group_frozen(s, group_id, d)


async def group_frozen(s: AsyncSession, group_id: int, d: date) -> bool:
    """Butun guruh to'xtatilganmi (dam olish kuni hisobga olinmaydi)."""
    from app.db.models import Freeze
    return (await s.execute(select(Freeze.id).where(Freeze.group_id == group_id, Freeze.start <= d,
                                                    Freeze.end >= d))).first() is not None


def _frozen_share(enr: Enrollment, year: int, month: int, periods: list, until: date | None = None,
                  off: frozenset[date] = frozenset()) -> tuple[int, int]:
    """(hisobga kiradigan darslar, oydagi darslar) — qo'shilgan sanadan, muzlatilganlarsiz, ketgan sanagacha."""
    from app.logic.calendar import lesson_dates
    start = enr.join_date.day if (year, month) == (enr.join_date.year, enr.join_date.month) else 1
    days = lesson_dates(year, month, enr.group.days, from_day=start, no_lesson=off)
    count = [d for d in days if not any(p.start <= d <= p.end for p in periods) and (until is None or d <= until)]
    return len(count), len(days)


def discount_pct(enr: Enrollment, fee: int) -> float:
    """Chegirma foizi. Summa bilan berilgan bo'lsa — oylik narxga nisbatan (to'liq oyda aynan shu summa ayiriladi,
    oy chala bo'lsa — mutanosib)."""
    if enr.discount_kind in ("markaz", "umumiy") and enr.discount_amount:
        return min(100.0, enr.discount_amount * 100 / fee) if fee else 0
    return enr.discount_percent or 0


def net_amount(enr: Enrollment, fee: int, part: int = 1, total: int = 1) -> int:
    """Chegirma ayirilgan summa: butun oy (fee) yoki uning ulushi (part/total — masalan kelgan darslar / oydagi darslar)."""
    net = Discount(enr.discount_kind, discount_pct(enr, fee)).payable(fee)
    return net if part == total else round_to(net * part / total)      # ulush chegirmali narxdan, bir marta yaxlitlanadi


def discount_label(enr: Enrollment) -> str:
    if enr.discount_kind == "none":
        return ""
    if enr.discount_kind == "ijtimoiy":
        return "ijtimoiy (100%)"
    if enr.discount_kind == "qarindosh":
        return "yaqin qarindosh (to'lovsiz, o'qituvchiga to'lanmaydi, coinsiz)"
    name = {"markaz": "markaz hisobidan", "umumiy": "umumiy"}.get(enr.discount_kind, enr.discount_kind)
    return f"{name} −{fmt_som(enr.discount_amount)}" if enr.discount_amount else f"{name} {enr.discount_percent}%"


NOSHOW_FROM = (2026, 12)       # qoida 1-dekabrdan: oldingi oylar tarixi tozalangan, ularning qarzi qo'lda kiritilgan
NOSHOW_MIN = 2                 # oyda kamida 2 darsga kelmagan o'quvchiga to'lov hisoblanmaydi (pastga qarang)
NOSHOW_ABSENT = 2              # joriy oyda: kelmagan darslari shuncha bo'lsa «chiqib ketdi» deb olinadi


def today() -> date:
    from app.bot.payments import today as _t
    return _t()


async def attendance_in_month(s: AsyncSession, enr_id: int, year: int, month: int) -> tuple[int, int]:
    """O'quvchining shu oydagi (kelgan = keldi/kechikdi, kelmagan) belgilangan darslari soni."""
    from sqlalchemy import func
    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)
    rows = (await s.execute(select(Attendance.mark, func.count(Attendance.id)).join(Lesson, Lesson.id == Attendance.lesson_id).where(
        Attendance.enrollment_id == enr_id, Lesson.date >= start, Lesson.date < end).group_by(Attendance.mark))).all()
    d = {m: n for m, n in rows}
    return d.get("k", 0) + d.get("l", 0), d.get("y", 0)


async def last_mark_in_month(s: AsyncSession, enr_id: int, year: int, month: int) -> str | None:
    """Oyning eng oxirgi belgilangan darsidagi holat (k/l/y). Hozir ham qatnashayotganini bilish uchun."""
    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)
    return (await s.execute(select(Attendance.mark).join(Lesson, Lesson.id == Attendance.lesson_id).where(
        Attendance.enrollment_id == enr_id, Attendance.mark.is_not(None), Lesson.date >= start, Lesson.date < end)
        .order_by(Lesson.date.desc(), Lesson.id.desc()).limit(1))).scalar()


def noshow_waived(attended: int, absent: int, over: bool, left: bool = False, active_now: bool = False) -> bool:
    """Oyda 2 darsdan kam kelgan (umuman kelmagan yoki 1 ta darsga kelib ketgan) o'quvchiga to'lov hisoblanmaydi.
    Oy tugagan bo'lsa — kelganlar soni 2 dan kam; joriy oyda — kamida 2 ta dars kelmagan (hali o'qiyotgan yangi o'quvchi
    to'lovi buzilmasin). Davomat umuman belgilanmagan bo'lsa (o'qituvchi unutgan) — hisoblanadi."""
    if attended >= NOSHOW_MIN:
        return False
    if left:                                   # shu oyda guruhdan chiqqan: 2 darsga yetmagan — hisoblanmaydi
        return True
    if attended + absent == 0:
        return False
    if not over and active_now:                # joriy oyda oxirgi darsga kelgan — qatnashyapti, to'lov hisoblanadi
        return False
    return over or absent >= NOSHOW_ABSENT


async def _cap_transfer(s: AsyncSession, enr: Enrollment, fee: int, gross: int, year: int, month: int) -> int:
    """Guruhdan guruhga o'tish: shu oyda eski guruhdan chiqqan o'quvchining yangi guruhdagi hisobi eski guruhdagi ulushni
    chiqarib qolgan qismdan oshmaydi — ikki guruh jami oylik narxdan (ikkalasi bir xil narxda bo'lsa) oshmaydi."""
    prevs = (await s.execute(select(Enrollment).where(
        Enrollment.student_id == enr.student_id, Enrollment.id != enr.id, Enrollment.left_date.is_not(None),
        Enrollment.left_date < enr.join_date).options(selectinload(Enrollment.group)))).scalars().all()
    used = 0.0
    for pv in prevs:
        if (pv.left_date.year, pv.left_date.month) != (year, month):
            continue
        keep, total = _frozen_share(pv, year, month, await freezes_for(s, pv, only_fee=True), pv.left_date,
                                    await month_opening_off(s, year, month))
        used += keep / total if total else 0
    if not used:
        return gross
    return min(gross, round_to(fee * max(0.0, 1 - used)))


async def month_status(s: AsyncSession, enr: Enrollment, year: int, month: int) -> MonthStatus:
    fee = await enrollment_fee(s, enr, year, month)
    mode = await fee_mode(s, enr.id, year, month)
    if mode == "zero":                                   # shu oy to'lovdan kechilgan
        paid = await paid_for_month(s, enr.id, f"{year:04d}-{month:02d}")
        return MonthStatus(enr, 0, 0, paid, forgiven=True)
    fixed = await manual_amount(s, enr, year, month)
    if fixed is not None:                                # summa qo'lda belgilangan — avtomatik qoidalar qo'llanmaydi
        paid = await paid_for_month(s, enr.id, f"{year:04d}-{month:02d}")
        return MonthStatus(enr, fixed, fixed, paid, base=fixed, manual=True)
    off = await month_opening_off(s, year, month)
    gross = month_due(fee, enr.join_date, year, month, enr.group.days, no_lesson=off)
    if gross and (year, month) == (enr.join_date.year, enr.join_date.month):
        gross = await _cap_transfer(s, enr, fee, gross, year, month)
    periods = await freezes_for(s, enr, only_fee=True)
    if mode == "full":                                   # muzlatish bu oy hisobga olinmaydi — to'liq summa
        periods = [p for p in periods if p.group_id]
    until = enr.left_date if enr.left_date and (enr.left_date.year, enr.left_date.month) == (year, month) else None
    if gross and (periods or until):
        keep, total = _frozen_share(enr, year, month, periods, until, off)
        if total and keep < total:
            gross = round_to(gross * keep / total)
    if gross and until and (year, month) >= NOSHOW_FROM:      # ketgan oyda faqat o'zi kelgan darslar uchun to'laydi
        att, ab = await attendance_in_month(s, enr.id, year, month)
        keep, _ = _frozen_share(enr, year, month, periods, until, off)
        if keep and att + ab:                          # davomat umuman olinmagan bo'lsa — o'tilgan darslar bo'yicha qoladi
            gross = min(gross, round_to(gross * min(att, keep) / keep))
    by_att, cap, hol_days = None, None, 0
    if gross and await att_pay_on(s, enr.id, year, month):
        # rahbar/moliya qarori: shu oy faqat kelgan darslari uchun. Darslar soni tugma bosilganda qotirilgan (att_lock) —
        # keyingi davomat, muzlatish yoki tatil summani o'zi o'zgartirmaydi; qayta hisoblash — yana tugma bilan.
        # Guruhdan chiqsa — o'sha paytdagi haqiqiy hisob (faqat kelgan darslari).
        lk = (await s.get(Setting, att_pay_key(enr.id, year, month))).value or {}
        if "n" not in lk or lk.get("left") != (enr.left_date.isoformat() if enr.left_date else None):
            lk = await att_count(s, enr, year, month)
        if lk["n"]:
            part = min(lk["att"] + lk["future"], lk["n"])     # to'liq oylikdan oshmaydi
            gross, cap = round_to(fee * part / lk["n"]), net_amount(enr, fee, part, lk["n"])
            by_att, hol_days = (lk["att"], lk["n"], lk["future"]), lk.get("hol", 0)
    payable = Discount(enr.discount_kind, discount_pct(enr, fee)).payable(gross) if cap is None else cap
    paid = await paid_for_month(s, enr.id, f"{year:04d}-{month:02d}")
    base = payable
    waived, wn = False, None
    if payable and not paid and (year, month) >= NOSHOW_FROM and by_att is None:
        att, ab = await attendance_in_month(s, enr.id, year, month)
        td = today()
        left = bool(enr.left_date and (enr.left_date.year, enr.left_date.month) == (year, month))
        now_in = (await last_mark_in_month(s, enr.id, year, month)) in ("k", "l")
        if noshow_waived(att, ab, (year, month) < (td.year, td.month), left, now_in):
            payable, waived, wn = 0, True, (att, ab)
    return MonthStatus(enr, gross, payable, paid, waived, wn, base, by_att, hol_days=hol_days)


async def att_count(s: AsyncSession, enr: Enrollment, year: int, month: int, holidays_in: bool = False) -> dict:
    """«Kelgan kunlari» hisobi HOZIRGI holatga ko'ra: {att: kelgan, n: oydagi darslar, future: hali o'tiladigan, hol: tatildagi}.
    Faol o'quvchi: kelgan + qolgan darslar; muzlatilgan yoki guruhdan chiqqan: faqat kelgani. Tatil darslari na qolganlarda,
    na bo'luvchida (dekabrda 14 emas, 12). holidays_in — eski qoida (tatil darslari ham sanaladi), faqat `lock_old_att` uchun."""
    from app.logic.calendar import lesson_dates
    await load_holidays(s)
    g = await s.get(Group, enr.group_id)
    marked = set((await s.execute(select(Lesson.date).join(Attendance, Attendance.lesson_id == Lesson.id).where(
        Attendance.enrollment_id == enr.id, Attendance.mark.is_not(None), Lesson.date >= date(year, month, 1)))).scalars())
    every = lesson_dates(year, month, g.days)
    days = every if holidays_in else [d for d in every if d in marked or holiday_cached(d) is None]
    att, _ = await attendance_in_month(s, enr.id, year, month)
    future = 0
    if enr.active and not (enr.left_date and (enr.left_date.year, enr.left_date.month) == (year, month)):
        td = today()
        frozen = await freezes_for(s, enr, only_fee=holidays_in)
        future = sum(1 for d in days if (d >= td or holiday_cached(d) is not None) and d >= enr.join_date and d not in marked
                     and not any(p.start <= d <= p.end for p in frozen))
    return {"att": att, "n": len(days), "future": future, "hol": len(every) - len(days),
            "left": enr.left_date.isoformat() if enr.left_date else None}


async def lock_old_att(s: AsyncSession) -> list[dict]:
    """Bot ishga tushganda: ilgari (summa hali qotirilmaydigan paytda) yoqilgan «kelgan kunlari» yozuvlarini o'sha kungi
    summasi bilan qotiradi — yangilanish hech kimning summasini o'zgartirmasin. Yangi qoida bo'yicha summa to'lab bo'lingan
    bo'lsa — yangisi olinadi (yo'qdan qarz chiqmasin). Qaytaradi: qotirilganlar [{name, group, eid, month, now, new}]."""
    out = []
    rows = (await s.execute(select(Setting).where(Setting.key.like("attpay\\_%", escape="\\")))).scalars().all()
    for row in rows:
        if "n" in (row.value or {}):
            continue
        _, eid, ym_ = row.key.split("_")
        y, m = map(int, ym_.split("-"))
        e = (await s.execute(select(Enrollment).where(Enrollment.id == int(eid)).options(
            selectinload(Enrollment.group), selectinload(Enrollment.student)))).scalar_one_or_none()
        if not e:
            continue
        by = (row.value or {}).get("by")
        new_lock = {"by": by, **await att_count(s, e, y, m)}
        old_lock = {"by": by, **await att_count(s, e, y, m, holidays_in=True)}
        row.value = new_lock
        await s.flush()
        new = await month_status(s, e, y, m)
        row.value = old_lock
        await s.flush()
        now = await month_status(s, e, y, m)
        if now.payable > now.paid >= new.payable > 0:
            row.value = new_lock
            await s.flush()
            now = new
        out.append({"name": e.student.full_name, "group": e.group.name, "eid": e.id, "month": ym_,
                    "now": now.payable, "new": new.payable})
    return out


def fee_mode_key(eid: int, year: int, month: int) -> str:
    return f"feemode_{eid}_{year:04d}-{month:02d}"


async def fee_mode(s: AsyncSession, eid: int, year: int, month: int) -> str | None:
    """Shu oy uchun qo'lda qaror: «zero» — kechildi (0), «full» — muzlatishsiz to'liq; «sum» — aniq summa (manual_amount); None — odatdagi.
    «Faqat kelgan kunlari» alohida (att_pay_on)."""
    row = await s.get(Setting, fee_mode_key(eid, year, month))
    return (row.value or {}).get("mode") if row else None


async def set_fee_decision(s: AsyncSession, actor: Staff, enr: Enrollment, year: int, month: int, mode: str) -> None:
    """Muzlatilgan o'quvchi oyi bo'yicha qaror: zero (0 so'm) | att (faqat kelgan kunlari) | full (to'liq) | auto (odatdagi)."""
    for key in (fee_mode_key(enr.id, year, month), att_pay_key(enr.id, year, month)):
        row = await s.get(Setting, key)
        if row:
            await s.delete(row)
    await s.flush()
    if mode in ("zero", "full"):
        s.add(Setting(key=fee_mode_key(enr.id, year, month), value={"mode": mode, "by": actor.id if actor else None}))
    elif mode == "att":
        s.add(Setting(key=att_pay_key(enr.id, year, month), value={
            "by": actor.id if actor else None, **await att_count(s, enr, year, month)}))      # summa shu paytdagi holat bilan qotadi
    await audit(s, actor, "oy_tolov_qarori", enrollment=enr.id, month=f"{year:04d}-{month:02d}", mode=mode)


async def manual_amount(s: AsyncSession, enr: Enrollment, year: int, month: int) -> int | None:
    """Shu oy uchun qo'lda belgilangan summa. Belgilangandan keyin o'quvchi guruhdan chiqsa (yoki boshqa guruhga o'tsa)
    yoki to'lovsiz chegirma olsa — kuchini yo'qotadi va oy odatdagi qoida bilan hisoblanadi."""
    if enr.id is None or enr.discount_kind in ("ijtimoiy", "qarindosh"):
        return None
    row = await s.get(Setting, fee_mode_key(enr.id, year, month))
    v = (row.value or {}) if row else {}
    if v.get("mode") != "sum":
        return None
    left = enr.left_date.isoformat() if enr.left_date else None
    return int(v["amount"]) if v.get("left") == left else None


async def set_month_amount(s: AsyncSession, actor: Staff, enr: Enrollment, year: int, month: int, amount: int | None,
                           old: int | None = None) -> None:
    """Shu oy to'lov summasini qo'lda belgilash: None — avtomatik hisob, 0 — kechish, aks holda aniq summa."""
    await set_fee_decision(s, actor, enr, year, month, "zero" if amount == 0 else "auto")
    if amount:
        await s.flush()
        s.add(Setting(key=fee_mode_key(enr.id, year, month), value={
            "mode": "sum", "amount": amount, "left": enr.left_date.isoformat() if enr.left_date else None,
            "by": actor.id if actor else None}))
    await audit(s, actor, "oy_summasi", enrollment=enr.id, month=f"{year:04d}-{month:02d}", old=old, new=amount)


def att_pay_key(eid: int, year: int, month: int) -> str:
    return f"attpay_{eid}_{year:04d}-{month:02d}"


async def att_pay_on(s: AsyncSession, eid: int, year: int, month: int) -> bool:
    """Shu oy uchun «faqat kelgan kunlari uchun to'lov» yoqilganmi (Setting attpay_<eid>_<YYYY-MM>)."""
    return await s.get(Setting, att_pay_key(eid, year, month)) is not None


async def set_att_pay(s: AsyncSession, actor: Staff, enr: Enrollment, year: int, month: int, on: bool) -> None:
    await set_fee_decision(s, actor, enr, year, month, "att" if on else "auto")


DEBT_FIRST_MONTH = (2026, 12)             # hisob-kitob 1-dekabrdan: eski (noyabr va oldingi) qarzlar o'chirilgan, hisoblanmaydi
DEBT_START = date(2026, 12, 5)             # qarzdorlik 5-dekabrdan hisoblanadi: shu sanagacha hech kim qarzdor emas


DEBT_DAY = 5                               # har oyning 5-sanasidan shu oyning to'lanmagan summasi qarz hisoblanadi


def debts_started(d: date | None = None) -> bool:
    return (d or today()) >= DEBT_START


def debt_open(year: int, month: int, d: date | None = None) -> bool:
    """Shu oy bo'yicha qarz ko'rinadimi: o'tgan oylar — ha; joriy oy — faqat 5-sanadan; 1-dekabrdan oldin — yo'q."""
    d = d or today()
    if (year, month) < DEBT_FIRST_MONTH or (year, month) > (d.year, d.month):
        return False
    return (year, month) < (d.year, d.month) or (d.day >= DEBT_DAY and debts_started(d))


async def billing_floor(s: AsyncSession) -> tuple[int, int] | None:
    """Hisob-kitob boshlangan oy (Setting «billing_start»: {"month": "2026-11"}). Undan oldingi oylar tarixi tozalangan —
    ular uchun «qarz» hisoblanmaydi (aks holda Sentabr/Oktabr to'lovlari yo'qligi uchun hamma qarzdor ko'rinardi)."""
    row = await s.get(Setting, "billing_start")
    try:
        y, m = map(int, str((row.value or {}).get("month", "")).split("-"))
        return max((y, m), DEBT_FIRST_MONTH)
    except (AttributeError, ValueError):
        return DEBT_FIRST_MONTH


def floor_month(floor: tuple[int, int] | None, y: int, m: int) -> tuple[int, int]:
    return max((y, m), floor) if floor else (y, m)


async def owed_months(s: AsyncSession, enr: Enrollment, d: date | None = None) -> list[tuple[int, int, int]]:
    """Shu o'quvchi-guruh bo'yicha ko'rinadigan qarzlar: [(yil, oy, summa)] — qaysi oydan qarz borligi bilan.
    O'tgan oylar doim, joriy oy — 5-sanadan; qarz bo'lmasa — bo'sh (hech narsa ko'rsatilmaydi)."""
    d = d or today()
    y, m = max((enr.join_date.year, enr.join_date.month), DEBT_FIRST_MONTH)
    out = []
    while (y, m) <= (d.year, d.month):
        if debt_open(y, m, d):
            st = await month_status(s, enr, y, m)
            if st.debt > 0:
                out.append((y, m, st.debt))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


async def has_closed_month_debt(s: AsyncSession, student: Student, today: date) -> bool:
    """Oldingi oylardan qarz bormi (oy qarz bilan yopilgan bo'lsa coin berilmaydi)."""
    floor = await billing_floor(s)
    for enr in student.enrollments if student.enrollments else []:
        if not enr.active:
            continue
        y, m = floor_month(floor, enr.join_date.year, enr.join_date.month)
        while (y, m) < (today.year, today.month):
            st = await month_status(s, enr, y, m)
            if st.debt > 0:
                return True
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return False


async def is_relative(s: AsyncSession, student_id: int) -> bool:
    """Yaqin qarindosh: faol guruhlaridan birida «qarindosh» chegirmasi bor."""
    return bool((await s.execute(select(Enrollment.id).where(
        Enrollment.student_id == student_id, Enrollment.active, Enrollment.discount_kind == "qarindosh"))).first())


async def coins_allowed(s: AsyncSession, student: Student, on: date) -> bool:
    if await is_relative(s, student.id):
        return False
    await s.refresh(student, ["enrollments"])
    for e in student.enrollments:
        await s.refresh(e, ["group", "student"])
    return not await has_closed_month_debt(s, student, on)


async def record_payment(s: AsyncSession, enr: Enrollment, amount: int, method: str, paid_date: date,
                         month: str, by: Staff | None, status: str = "tasdiq",
                         receipt_file_id: str | None = None, receipt_hash: str | None = None,
                         batch: str | None = None) -> Payment:
    pay = Payment(enrollment_id=enr.id, month=month, amount=amount, method=method, status=status,
                  paid_date=paid_date, entered_by=by.id if by else None,
                  receipt_file_id=receipt_file_id, receipt_hash=receipt_hash, batch=batch)
    s.add(pay)
    await s.flush()
    if status == "tasdiq":
        await apply_payment_coins(s, pay, enr)
    await audit(s, by, "tolov", payment_id=pay.id, amount=amount, method=method)
    return pay


async def apply_payment_coins(s: AsyncSession, pay: Payment, enr: Enrollment) -> int:
    """Shu oy uchun shu oy ichida to'langan bo'lsa — coin (har 20 000 so'm).
    +5 bonus o'quvchiga oyiga BIR MARTA: barcha guruhlari bo'yicha qarz 5-sanagacha to'liq yopilsa."""
    rules = await get_rules(s)
    y, m = map(int, pay.month.split("-"))
    if (pay.paid_date.year, pay.paid_date.month) > (y, m):
        return 0  # keyingi oyga o'tgan qarz — coin yo'q
    # coin o'quvchining shu oydagi BARCHA to'lovlari yig'indisidan (guruhlarga bo'linganda kasr yo'qolmasin)
    enr_ids = list((await s.execute(select(Enrollment.id).where(Enrollment.student_id == enr.student_id))).scalars())
    total = sum([await paid_for_month(s, eid, pay.month) for eid in enr_ids])
    before = total - pay.amount
    got = C.payment_coins(before, pay.amount, rules)
    await s.refresh(enr, ["student"])
    await add_coins(s, enr.student, got, "tolov", f"To'lov {fmt_som(pay.amount)}", None)
    bonus = 0
    if pay.paid_date.day <= 5 and rules["pay_bonus"]:
        already = (await s.execute(select(CoinTx.id).where(CoinTx.student_id == enr.student_id, CoinTx.kind == "bonus",
                                                           CoinTx.reason == f"Bonus {pay.month}"))).first()
        if not already:
            enrs = (await s.execute(select(Enrollment).where(Enrollment.student_id == enr.student_id,
                                                             Enrollment.active)
                                    .options(selectinload(Enrollment.group)))).scalars().all()
            debt = 0
            for e in enrs:
                debt += (await month_status(s, e, y, m)).debt
            if debt == 0:
                bonus = rules["pay_bonus"]
                await add_coins(s, enr.student, bonus, "bonus", f"Bonus {pay.month}", None)
    pay.coins_given = got + bonus
    return got + bonus


# ---------- qidiruv, karta tasdig'i, qarzdorlar ----------
async def search_students(s: AsyncSession, q: str, limit: int = 10) -> list[Student]:
    q = q.strip()
    if len(q) < 2:
        return []
    rows = (await s.execute(select(Student).where(Student.status != "ketgan", Student.full_name.ilike(f"%{q}%"))
                            .order_by(Student.full_name).limit(limit))).scalars()
    return list(rows)


def name_key(name: str) -> str:
    """Ism yozilishidagi farqlarni tekislaydi: x/h, o'/o, g'/g, yo/e, so'zlar tartibi (Hasanov = Xasanov)."""
    n = (name or "").lower()
    for ch in "ʻ‘’`ʼ":
        n = n.replace(ch, "'")
    n = n.replace("x", "h").replace("o'", "o").replace("g'", "g").replace("'", "").replace("yo", "e").replace("iy", "i")
    return " ".join(sorted(n.split()))


async def similar_students(s: AsyncSession, name: str) -> list[Student]:
    key = name_key(name)
    rows = (await s.execute(select(Student))).scalars().all()
    return [x for x in rows if name_key(x.full_name) == key]


async def student_labels(s: AsyncSession, students: list[Student]) -> dict[int, str]:
    """Bir xil ismli o'quvchilarni adashtirmaslik uchun tugma yozuvi: ism · guruh(lar) · ota-ona tel. oxirgi 4 raqami."""
    from app.db.models import StudentParent
    ids = [x.id for x in students] or [0]
    groups: dict[int, list[str]] = {}
    for sid, gname in (await s.execute(select(Enrollment.student_id, Group.name).join(Group, Group.id == Enrollment.group_id)
                                       .where(Enrollment.student_id.in_(ids), Enrollment.active))).all():
        groups.setdefault(sid, []).append(gname)
    phones: dict[int, str] = {}
    for sid, ph in (await s.execute(select(StudentParent.student_id, Parent.phone).join(
            Parent, Parent.id == StudentParent.parent_id).where(StudentParent.student_id.in_(ids)))).all():
        phones.setdefault(sid, ph)
    names = [x.full_name.strip().lower() for x in students]
    out = {}
    for x in students:
        g = ", ".join(groups.get(x.id, [])) or "guruhsiz"
        tail = (phones.get(x.id) or x.phone or "")[-4:]
        extra = f" · {x.grade}-sinf" if names.count(x.full_name.strip().lower()) > 1 and x.grade and x.grade <= 11 else ""
        out[x.id] = f"{x.full_name} · {g}" + (f" · ☎…{tail}" if tail else "") + extra
    return out


async def student_enrollments(s: AsyncSession, student_id: int) -> list[Enrollment]:
    q = (select(Enrollment).where(Enrollment.student_id == student_id, Enrollment.active)
         .options(selectinload(Enrollment.group), selectinload(Enrollment.student))
         .execution_options(populate_existing=True))
    return list((await s.execute(q)).scalars())


async def duplicate_receipt(s: AsyncSession, receipt_hash: str) -> bool:
    return (await s.execute(select(Payment.id).where(Payment.receipt_hash == receipt_hash,
                                                     Payment.status != "rad"))).first() is not None


async def receipt_uses(s: AsyncSession, receipt_hash: str) -> list[tuple[int, str, int]]:
    """Shu chek bilan avval kiritilgan to'lovlar: (student_id, ism, summa) — o'quvchi bo'yicha jamlangan."""
    base = (await s.execute(select(Payment.id, Payment.batch).where(
        Payment.receipt_hash == receipt_hash, Payment.status != "rad", Payment.amount > 0,
        Payment.voided_at.is_(None)))).all()
    ids = [i for i, _ in base] or [0]
    batches = [b for _, b in base if b] or ["-"]
    rows = (await s.execute(select(Enrollment.student_id, Student.full_name, Payment.amount)
                            .join(Enrollment, Enrollment.id == Payment.enrollment_id)
                            .join(Student, Student.id == Enrollment.student_id)
                            .where(Payment.id.in_(ids) | Payment.batch.in_(batches), Payment.status != "rad",
                                   Payment.amount > 0, Payment.voided_at.is_(None)))).all()
    agg: dict[int, list] = {}
    for sid, name, amt in rows:
        agg.setdefault(sid, [sid, name, 0])[2] += amt
    return [tuple(v) for v in agg.values()]


async def are_siblings(s: AsyncSession, a: int, b: int) -> bool:
    """Ikki o'quvchining umumiy ota-onasi (telefoni) bormi."""
    from app.db.models import StudentParent
    pa = set((await s.execute(select(StudentParent.parent_id).where(StudentParent.student_id == a))).scalars())
    pb = set((await s.execute(select(StudentParent.parent_id).where(StudentParent.student_id == b))).scalars())
    return bool(pa & pb)


async def _shift_late_confirm(s: AsyncSession, pay: Payment) -> None:
    """To'lov oy yopilishidan oldin yuborilgan, lekin keyin tasdiqlangan: yopilgan oylikka kirmagan — tasdiq vaqti bilan
    keyingi oy oyligiga o'tadi (aks holda ustoz ulushi ikkala oyda ham hisoblanmay qolardi)."""
    from datetime import datetime
    from app import payroll as PR
    if pay.created_at is None:
        return
    month = PR.current_month(pay.created_at + PR.UTC_SHIFT)
    if await s.get(Setting, f"closed_{month}"):
        pay.created_at = datetime.utcnow()


async def confirm_payment(s: AsyncSession, pay: Payment, by: Staff) -> int:
    enr = await s.get(Enrollment, pay.enrollment_id, options=[selectinload(Enrollment.group),
                                                             selectinload(Enrollment.student)])
    pay.status, pay.confirmed_by = "tasdiq", by.id
    await _shift_late_confirm(s, pay)
    await s.flush()
    got = await apply_payment_coins(s, pay, enr)
    await audit(s, by, "karta_tasdiq", payment_id=pay.id)
    return got


async def reject_payment(s: AsyncSession, pay: Payment, by: Staff, reason: str = "") -> None:
    pay.status, pay.confirmed_by = "rad", by.id
    await audit(s, by, "karta_rad", payment_id=pay.id, reason=reason)


async def pending_payments(s: AsyncSession) -> list[Payment]:
    return list((await s.execute(select(Payment).where(Payment.status == "kutilmoqda")
                                 .order_by(Payment.created_at))).scalars())


async def debtors(s: AsyncSession, year: int, month: int) -> list[MonthStatus]:
    if not debt_open(year, month):
        return []
    first = date(year, month, 1)
    q = (select(Enrollment).join(Student)
         .where(Enrollment.active | (Enrollment.left_date >= first))      # oy ichida ketganlar ham (qarzi qolsa)
         .options(selectinload(Enrollment.group), selectinload(Enrollment.student)))
    out = []
    for e in (await s.execute(q)).scalars():
        if e.leave_debt_status == "kechirildi":
            continue
        st = await month_status(s, e, year, month)
        if st.debt > 0:
            out.append(st)
    out.sort(key=lambda x: (x.enrollment.group.name, x.enrollment.student.full_name))
    return out


async def parent_tg_ids(s: AsyncSession, student_id: int) -> list[int]:
    """Ota-ona(lar) va o'quvchining o'zi (botga ulangan bo'lsa). Aniq so'rov — sessiyadagi eski obyektga bog'liq emas."""
    from app.db.models import StudentParent
    ids = list((await s.execute(select(Parent.tg_id).join(StudentParent, StudentParent.parent_id == Parent.id)
                                .where(StudentParent.student_id == student_id, Parent.tg_id.is_not(None)))).scalars())
    own = (await s.execute(select(Student.tg_id).where(Student.id == student_id))).scalar()
    if own:
        ids.append(own)
    return ids


async def staff_with_role(s: AsyncSession, role: str) -> list[Staff]:
    rows = (await s.execute(select(Staff).where(Staff.active, Staff.roles.like(f"%{role}%")))).scalars()
    return [x for x in rows if role in x.role_list()]


DEBT_FROM_DAY = 25      # qarzdorlar ro'yxati moliyaga oyning shu kunidan KEYIN (26-sanadan) ochiladi


async def admin_may_see_debts() -> bool:
    """Admin qarzdorlarni ko'rmaydi (oldingi rahbar sozlamasi endi hisobga olinmaydi)."""
    return False


def debt_list_state(role: str, d: date) -> tuple[bool, str]:
    """Qarzdorlar RO'YXATI kimga va qachon ochiq: rahbar — doim; moliya — oyning 25-sanasidan keyin; boshqalar — hech qachon.
    (o'quvchi kartasidagi bitta o'quvchining qarzi bundan mustasno: to'lov qabul qilishda kerak.)"""
    if role == "rahbar":
        return True, ""
    if role == "moliya":
        if d.day > DEBT_FROM_DAY:
            return True, ""
        return False, f"Qarzdorlar ro'yxati oyning {DEBT_FROM_DAY + 1}-sanasidan ochiladi."
    return False, "Qarzdorlar ro'yxati faqat moliya va rahbar uchun."



# ---------- o'quvchi bo'yicha umumiy qarz va to'lovni taqsimlash ----------
@dataclass
class StudentDebt:
    student: Student
    parts: list[MonthStatus]

    @property
    def debt(self) -> int:
        return sum(p.debt for p in self.parts)

    @property
    def payable(self) -> int:
        return sum(p.payable for p in self.parts)


async def debt_enrollments(s: AsyncSession, student_id: int, year: int, month: int) -> list[Enrollment]:
    """Shu oy hisobiga kiradigan o'rinlar: faollar + shu oy ichida guruhdan chiqqanlar."""
    first = date(year, month, 1)
    q = (select(Enrollment).where(Enrollment.student_id == student_id,
                                  Enrollment.active | (Enrollment.left_date >= first))
         .options(selectinload(Enrollment.group), selectinload(Enrollment.student))
         .execution_options(populate_existing=True))
    return list((await s.execute(q)).scalars())


async def student_debt(s: AsyncSession, student_id: int, year: int, month: int) -> StudentDebt:
    enrs = await debt_enrollments(s, student_id, year, month)
    enrs = [e for e in enrs if e.leave_debt_status != "kechirildi"]   # kechirilgan qarz hisobga kirmaydi
    parts = [await month_status(s, e, year, month) for e in enrs]
    stu = enrs[0].student if enrs else await s.get(Student, student_id)
    return StudentDebt(stu, parts)


async def record_student_payment(s: AsyncSession, student_id: int, amount: int, method: str, paid_date: date,
                                 month: str, by: Staff | None, status: str = "tasdiq",
                                 receipt_file_id: str | None = None, receipt_hash: str | None = None,
                                 include_waived: bool = False) -> list[tuple[Enrollment, Payment]]:
    """Bitta to'lov — o'quvchining barcha guruhlariga qarziga mutanosib taqsimlanadi.
    include_waived: «kelmagan» qoidasi bilan hisoblanmay turgan guruh ham to'lansa — u ham taqsimotga kiradi
    (to'lov tushgach qoida o'sha guruh uchun o'z-o'zidan bekor bo'ladi)."""
    import uuid
    from app.logic.money import split_payment
    y, m = map(int, month.split("-"))
    sd = await student_debt(s, student_id, y, m)
    parts = [p for p in sd.parts if p.payable > 0 or (include_waived and p.waived)] or sd.parts
    shares = split_payment(amount, [p.base if (include_waived and p.waived) else p.debt for p in parts])
    batch = str(uuid.uuid4())
    out = []
    for p, share in zip(parts, shares):
        if share <= 0:
            continue
        pay = await record_payment(s, p.enrollment, share, method, paid_date, month, by, status,
                                   receipt_file_id, receipt_hash if not out else None, batch)
        out.append((p.enrollment, pay))
    return out


async def batch_payments(s: AsyncSession, pay: Payment) -> list[Payment]:
    if not pay.batch:
        return [pay]
    return list((await s.execute(select(Payment).where(Payment.batch == pay.batch))).scalars())


async def student_debtors(s: AsyncSession, year: int, month: int) -> list[StudentDebt]:
    if not debt_open(year, month):
        return []
    by_student: dict[int, list[MonthStatus]] = {}
    for st in await debtors(s, year, month):
        by_student.setdefault(st.enrollment.student_id, []).append(st)
    out = [StudentDebt(v[0].enrollment.student, v) for v in by_student.values()]
    out.sort(key=lambda x: x.student.full_name)
    return out



# ---------- guruhdan ketgan o'quvchining qarzi ----------
async def left_debts(s: AsyncSession, student_id: int | None = None, before: date | None = None
                     ) -> list[MonthStatus]:
    """«Keyinroq to'laydi» deb belgilangan, hali yopilmagan qarzlar (ketgan oyi bo'yicha hisob)."""
    if not debts_started():
        return []
    q = (select(Enrollment).where(Enrollment.leave_debt_status == "kutilmoqda",
                                  Enrollment.left_date >= date(*DEBT_FIRST_MONTH, 1))     # 1-dekabrdan oldin ketganlarning qarzi o'chirilgan
         .options(selectinload(Enrollment.group), selectinload(Enrollment.student))
         .execution_options(populate_existing=True))
    if student_id:
        q = q.where(Enrollment.student_id == student_id)
    if before:
        q = q.where(Enrollment.left_date < before)
    out = []
    for e in (await s.execute(q)).scalars():
        st = await month_status(s, e, e.left_date.year, e.left_date.month)
        if st.debt > 0:
            out.append(st)
        else:
            e.leave_debt_status = "tolandi"
    return out


async def settle_left_debts(s: AsyncSession, student_id: int) -> list[str]:
    """To'lovdan keyin: ketgan o'quvchining qarzi yopilgan bo'lsa — «to'landi». Qaytaradi: yopilgan guruhlar."""
    q = select(Enrollment).where(Enrollment.student_id == student_id, Enrollment.leave_debt_status == "kutilmoqda"
                                 ).options(selectinload(Enrollment.group))
    done = []
    for e in (await s.execute(q)).scalars():
        st = await month_status(s, e, e.left_date.year, e.left_date.month)
        if st.debt <= 0:
            e.leave_debt_status = "tolandi"
            done.append(e.group.name)
    return done


# ---- kursni tugatish natijasi (sertifikat imtihoni) ----
OUTCOME_LABEL = {"kutilmoqda": "⏳ natija kutilmoqda", "bitirdi": "🎓 muvaffaqiyatli tugatdi", "olmadi": "sertifikat olmadi"}


async def pending_outcomes(s: AsyncSession, teacher: Staff | None = None) -> list[Enrollment]:
    """Natijasi kutilayotgan (imtihon topshirib ketgan) o'quvchilar; o'qituvchi uchun — faqat o'z guruhlari."""
    q = select(Enrollment).options(selectinload(Enrollment.student), selectinload(Enrollment.group)).where(
        Enrollment.outcome == "kutilmoqda").order_by(Enrollment.left_date)
    if teacher is not None:
        q = q.join(Group, Group.id == Enrollment.group_id).where(Group.teacher_id == teacher.id)
    return list((await s.execute(q)).scalars())


async def recent_leavers(s: AsyncSession, days: int = 90, teacher: Staff | None = None) -> list[Enrollment]:
    """Yaqinda ketgan, natijasi belgilanmagan o'quvchilar (avval ketganlarni «natija kutilmoqda» ga o'tkazish uchun)."""
    q = select(Enrollment).options(selectinload(Enrollment.student), selectinload(Enrollment.group)).where(
        Enrollment.left_date.is_not(None), Enrollment.left_date >= today() - timedelta(days=days),
        Enrollment.outcome.is_(None)).order_by(Enrollment.left_date.desc()).limit(40)
    if teacher is not None:
        q = q.join(Group, Group.id == Enrollment.group_id).where(Group.teacher_id == teacher.id)
    return list((await s.execute(q)).scalars())


async def set_outcome(s: AsyncSession, enr: Enrollment, outcome: str, by: Staff, file_id: str | None = None,
                      level: str | None = None) -> "Achievement | None":
    """Natijani belgilash. «bitirdi» + sertifikat fayli — «Yutuq» (milliy sertifikat) yaratiladi: rahbar tasdiqlagach
    reklama/yutuqlar bazasiga tushadi (rahbar o'zi belgilasa — darhol tasdiqlanadi)."""
    from app.db.models import Achievement
    assert outcome in OUTCOME_LABEL
    enr.outcome, enr.outcome_at = outcome, today()
    ach = None
    if outcome == "bitirdi" and file_id:
        enr.outcome_file = file_id
        boss = by.current_role == "rahbar"
        y = today().year if today().month >= 9 else today().year - 1
        ach = Achievement(student_id=enr.student_id, group_id=enr.group_id, teacher_id=enr.group.teacher_id,
                          kind="sertifikat", level=level, detail=enr.group.name, file_id=file_id,
                          points={"A+": 5, "A": 5, "B+": 3, "B": 3, "C+": 2, "C": 2}.get(level or "", 0),
                          year=f"{y}-{y + 1}", status="tasdiq" if boss else "kutilmoqda", by_id=by.id,
                          approved_by=by.id if boss else None)
        s.add(ach)
    await audit(s, by, "natija", student=enr.student.full_name, group=enr.group.name, outcome=outcome)
    await s.flush()
    return ach


async def achievement_wins(s: AsyncSession, year: str | None = None) -> list[dict]:
    """Tasdiqlangan yutuqlar (Yutuqlar devori): [{name, group, kind, level, detail, year, word}]; year=None — hammasi."""
    from app.db.models import Achievement
    from app.logic.achv_card import word_of
    q = (select(Achievement, Student.full_name, Group.name).join(Student, Student.id == Achievement.student_id)
         .outerjoin(Group, Group.id == Achievement.group_id).where(Achievement.status == "tasdiq"))
    if year:
        q = q.where(Achievement.year == year)
    return [{"name": n, "group": g or "", "kind": a.kind, "level": a.level, "detail": a.detail or "", "year": a.year,
             "word": word_of(a.kind, a.level, a.detail)} for a, n, g in (await s.execute(q)).all()]
