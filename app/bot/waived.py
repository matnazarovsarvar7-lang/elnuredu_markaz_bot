"""Moliya/rahbar: /hisoblanmagan — shu oy to'lovi «kelmagan» qoidasi bilan hisoblanmay turgan o'quvchilar.
Davomat xato belgilangan bo'lsa (o'quvchi aslida qatnashyapti) shu yerdan ko'rinib, tuzatiladi."""
from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app import services as S
from app.db.models import Enrollment, Group
from app.db.session import Session

router = Router()


async def waived_report() -> str:
    t = S.today()
    out: dict[str, list[str]] = {}
    async with Session() as s:
        enrs = (await s.execute(select(Enrollment).join(Group, Group.id == Enrollment.group_id).where(
            Enrollment.active, Group.active).options(selectinload(Enrollment.group), selectinload(Enrollment.student)))).scalars().all()
        for e in enrs:
            st = await S.month_status(s, e, t.year, t.month)
            if st.waived:
                last = await S.last_mark_in_month(s, e.id, t.year, t.month)
                a, b = st.wn or (0, 0)
                out.setdefault(e.group.name, []).append(
                    f"• {e.student.full_name}: keldi {a}, kelmadi {b}, oxirgi dars: {'keldi' if last in ('k', 'l') else 'kelmadi'}")
    if not out:
        return "✅ Shu oy «kelmagan» qoidasi bilan hisoblanmay turgan o'quvchi yo'q."
    n = sum(len(v) for v in out.values())
    body = "\n\n".join(f"<b>{g}</b>\n" + "\n".join(v) for g, v in sorted(out.items()))
    return (f"🔎 <b>To'lovi hisoblanmay turgan o'quvchilar ({n})</b> — {t:%m.%Y}\n\n{body}\n\n"
            "Agar ulardan biri aslida qatnashayotgan bo'lsa — o'qituvchi davomatni tuzatsin, to'lov o'zi hisoblanadi.")[:4000]


@router.message(Command("hisoblanmagan"))
async def cmd(m: Message) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
    if m.chat.type == "private" and who.staff and who.staff.current_role in ("rahbar", "moliya"):
        await m.answer(await waived_report())
