"""/oquvchilar — rahbar uchun barcha o'quvchilar jadvali (Excel): ism-familiya, guruh, o'quvchi va ota-ona raqamlari.
So'rovnoma o'tkazib raqamlarni ota-ona bilan birga aniqlash uchun bo'sh ustunlar ham bor."""
from __future__ import annotations

from aiogram import Bot, Router
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, Message
from sqlalchemy import select

from app import services as S
from app.db.models import Enrollment, Group, Parent, Student, StudentParent
from app.db.session import Session

router = Router()

HEADERS = ["№", "Ism familiya", "Guruh(lar)", "O'quvchi raqami", "Ota-ona (1)", "Ota-ona raqami (1)", "Ota-ona (2)",
           "Ota-ona raqami (2)", "Bot ulangan", "Aniqlangan raqam", "Kimniki (ota/ona/o'zi)", "Izoh"]


async def roster_rows(s) -> list[list]:
    studs = list((await s.execute(select(Student).where(Student.status != "ketgan"))).scalars())
    ids = [x.id for x in studs] or [0]
    groups: dict[int, list[str]] = {}
    for sid, gname in (await s.execute(select(Enrollment.student_id, Group.name).join(Group, Group.id == Enrollment.group_id)
                                       .where(Enrollment.student_id.in_(ids), Enrollment.active).order_by(Group.name))).all():
        groups.setdefault(sid, []).append(gname)
    parents: dict[int, list[Parent]] = {}
    for sid, p in (await s.execute(select(StudentParent.student_id, Parent).join(Parent, Parent.id == StudentParent.parent_id)
                                   .where(StudentParent.student_id.in_(ids)).order_by(Parent.id))).all():
        parents.setdefault(sid, []).append(p)
    rows = []
    for st in studs:
        ps = parents.get(st.id, [])
        p1, p2 = (ps + [None, None])[:2]
        gl = ", ".join(groups.get(st.id, []))
        bot_on = "ha" if (st.tg_id or any(p.tg_id for p in ps)) else "yo'q"
        rows.append([st.full_name, gl, st.phone or "", p1.full_name if p1 and p1.full_name else "", p1.phone if p1 else "",
                     p2.full_name if p2 and p2.full_name else "", p2.phone if p2 else "", bot_on, "", "", ""])
    rows.sort(key=lambda r: ((r[1] or "~").lower(), r[0].lower()))
    return [[i + 1, *r] for i, r in enumerate(rows)]


def build_xlsx(rows: list[list]) -> bytes:
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "O'quvchilar"
    ws.append(HEADERS)
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0E2A47")
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for r in rows:
        ws.append(r)
    for col, w in zip("ABCDEFGHIJKL", (5, 30, 28, 17, 22, 18, 22, 18, 11, 18, 18, 24)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions
    bio = BytesIO()
    wb.save(bio)
    return bio.getvalue()


@router.message(Command("oquvchilar"))
async def roster_cmd(m: Message, bot: Bot) -> None:
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        if not (who.staff and who.staff.current_role == "rahbar"):
            return
        rows = await roster_rows(s)
    if not rows:
        await m.answer("Hozircha o'quvchi yo'q.")
        return
    nophone = sum(1 for r in rows if not (r[3] or r[5] or r[7]))
    await bot.send_document(m.chat.id, BufferedInputFile(build_xlsx(rows), "ELNUR_oquvchilar.xlsx"), caption=(
        f"📋 O'quvchilar: {len(rows)} ta" + (f"\n⚠️ Raqami yo'q: {nophone} ta" if nophone else "") +
        "\nOxirgi 3 ustun (Aniqlangan raqam, Kimniki, Izoh) so'rovnoma uchun bo'sh."))
