"""Rahbar: /takrorlar — ikki marta ochilgan o'quvchilarni topish va xavfsiz birlashtirish."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message
from sqlalchemy import func, select

from app import dedupe as D
from app import services as S
from app.db.models import Enrollment, Group, Payment
from app.db.session import Session

router = Router()


async def _boss(tg: int) -> bool:
    async with Session() as s:
        who = await S.who_by_tg(s, tg)
    return bool(who.staff and who.staff.current_role in ("rahbar", "moliya"))


async def _weight(s, st) -> tuple[int, str]:
    gn = (await s.execute(select(Group.name).join(Enrollment, Enrollment.group_id == Group.id)
                          .where(Enrollment.student_id == st.id, Enrollment.active))).scalars().all()
    pays = (await s.execute(select(func.count(Payment.id)).join(Enrollment, Enrollment.id == Payment.enrollment_id)
                            .where(Enrollment.student_id == st.id))).scalar() or 0
    return len(gn) + pays, f"#{st.id} {st.full_name} · {', '.join(gn) or 'guruhsiz'} · to'lov: {pays}"


async def show(msg: Message) -> None:
    async with Session() as s:
        groups = await D.find_dup_students(s)
        rows, kb = [], []
        for grp in groups[:10]:
            ws = [(await _weight(s, x), x) for x in grp]
            ws.sort(key=lambda z: (-z[0][0], z[1].id))
            keep = ws[0][1]
            rows.append("\n".join(f"{'✅ saqlanadi' if x is keep else '↪️ qo‘shiladi'}: {w[1]}" for w, x in ws))
            for w, x in ws[1:]:
                kb.append([IB(text=f"🔗 #{x.id} → #{keep.id} ({keep.full_name[:18]})", callback_data=f"dd:{keep.id}:{x.id}")])
    if not rows:
        await msg.answer("✅ Takror o'quvchi topilmadi (ism va ota-ona raqami bo'yicha).")
        return
    await msg.answer("🔎 <b>Ikki marta ochilgan bo'lishi mumkin bo'lgan o'quvchilar</b>\n\n" + "\n\n".join(rows) +
                     "\n\nBirlashtirsangiz davomat, to'lov, tanga va guruhlar saqlanadi — faqat takror yozuv o'chadi.",
                     reply_markup=IM(inline_keyboard=kb))


@router.message(Command("takrorlar"))
async def cmd(m: Message) -> None:
    if m.chat.type == "private" and await _boss(m.from_user.id):
        await show(m)


@router.callback_query(F.data.startswith("dd:"))
async def merge(c: CallbackQuery) -> None:
    if not await _boss(c.from_user.id):
        await c.answer()
        return
    _, keep, dup = c.data.split(":")
    async with Session() as s:
        who = await S.who_by_tg(s, c.from_user.id)
        r = await D.merge_students(s, int(keep), int(dup))
        if r["moved"]:
            await S.audit(s, who.staff, "oquvchi_birlashtirish", keep=int(keep), dup=int(dup))
        await s.commit()
    await c.answer("Birlashtirildi" if r["moved"] else "Topilmadi", show_alert=True)
    await show(c.message)
