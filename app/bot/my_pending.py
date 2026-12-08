"""«⏳ Kutilayotganlar» — o'qituvchi/yordamchi uchun: sizdan kutilayotgan ishlar va rahbar javobini kutayotgan so'rovlaringiz."""
from __future__ import annotations

from datetime import date, timedelta

from aiogram.types import InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message
from sqlalchemy import select

from app.db.models import Exam, Expense, Group, Murojaat, Payout, Staff, Test

WD = ["Du", "Se", "Chor", "Pay", "Ju", "Sha", "Yak"]
TEST_ST = {"sorov": "rahbar hali yuklamagan", "qaytarildi": "rahbar qayta ishlayapti",
           "korib": "sizning ko'rib chiqishingiz kutilmoqda", "tasdiq": ""}


def _fmt(n: int) -> str:
    return f"{n:,}".replace(",", " ") + " so'm"


async def build(s, st: Staff, today: date | None = None) -> tuple[str, list[list[IB]]]:
    """(matn, tugmalar). Bo'sh bo'lsa matn «hammasi joyida» bilan qaytadi."""
    today = today or date.today()
    gids = set((await s.execute(select(Group.id).where(
        Group.active, (Group.teacher_id == st.id) | (Group.assistant_id == st.id)))).scalars())
    gname = {g.id: g.name for g in (await s.execute(select(Group))).scalars()}
    kb: list[list[IB]] = []
    mine: list[str] = []          # sizdan kutilmoqda
    wait: list[str] = []          # boshqalarning javobini kutmoqda

    # --- testlar (imtihon materiallari): tasdiqlanmaganlari ---
    tests = list((await s.execute(select(Test).where(
        Test.status != "tasdiq", (Test.requested_by == st.id) | (Test.group_id.in_(gids))).order_by(Test.id))).scalars())
    exams = {e.id: e for e in (await s.execute(select(Exam).where(
        Exam.id.in_([t.exam_id for t in tests if t.exam_id] or [0])))).scalars()}
    for t in tests:
        e = exams.get(t.exam_id)
        if e and e.status != "reja":
            continue                                   # o'tib ketgan/bekor imtihon
        when = f" · {WD[e.date.weekday()]} {e.date:%d.%m}" if e else ""
        line = f"• #{t.id} {gname.get(t.group_id, '')}{when} — {(t.topic or '')[:28]}: {TEST_ST.get(t.status, t.status)}"
        if t.status == "korib":
            mine.append(line)
            kb.append([IB(text=f"👀 #{t.id} ni ko'rib chiqish", callback_data=f"trv:{t.id}")])
        else:
            wait.append(line)

    # --- yaqin imtihonlar: test materiali umuman so'ralmagan ---
    soon = list((await s.execute(select(Exam).where(
        Exam.group_id.in_(gids or {0}), Exam.status == "reja", Exam.kind == "test", Exam.test_id.is_(None),
        Exam.date >= today, Exam.date <= today + timedelta(days=7)).order_by(Exam.date))).scalars())
    for e in soon:
        mine.append(f"• {gname.get(e.group_id, '')} · {WD[e.date.weekday()]} {e.date:%d.%m}: test materiali so'ralmagan")

    # --- javobsiz murojaatlar (ota-onalar sizga yozgan) ---
    n_m = len((await s.execute(select(Murojaat.id).where(
        Murojaat.status == "yangi", Murojaat.to_staff_id == st.id))).all())
    if n_m:
        mine.append(f"• {n_m} ta ota-ona murojaati javob kutmoqda — «📨 Murojaatlar»")

    # --- o'z so'rovlari: avans/oylik, xarajat ---
    for p in (await s.execute(select(Payout).where(Payout.staff_id == st.id, Payout.status == "kutilmoqda"))).scalars():
        kind = "Avans" if p.kind == "avans" else "Oylik" if p.kind == "oylik_sorov" else "To'lov"
        wait.append(f"• {kind} so'rovi: {_fmt(p.amount)} — rahbar tasdig'i kutilmoqda")
    for x in (await s.execute(select(Expense).where(Expense.by_id == st.id, Expense.status == "kutilmoqda"))).scalars():
        wait.append(f"• Xarajat: {x.category} {_fmt(x.amount)} — rahbar tasdig'i kutilmoqda")

    if not mine and not wait:
        return "⏳ <b>Kutilayotganlar</b>\n\nHozircha hammasi joyida ✅ — kutilayotgan ish yo'q.", []
    out = ["⏳ <b>Kutilayotganlar</b>"]
    if mine:
        out.append(f"\n🔔 <b>Sizdan kutilmoqda ({len(mine)}):</b>\n" + "\n".join(mine))
    if wait:
        out.append(f"\n🕓 <b>Rahbar/yuklovchi javobini kutmoqda ({len(wait)}):</b>\n" + "\n".join(wait))
    return "\n".join(out), kb


async def show(m: Message, who) -> None:
    """«⏳ Kutilayotganlar» tugmasi (o'qituvchi/yordamchi) — payments.pending shuni chaqiradi."""
    from app.db.session import Session
    async with Session() as s:
        st = await s.get(Staff, who.staff.id)
        text, rows = await build(s, st)
    await m.answer(text, reply_markup=IM(inline_keyboard=rows) if rows else None)
