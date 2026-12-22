"""📈 Hisobot → ✅ 100% davomat: tanlangan oyda birorta ham darsni qoldirmagan o'quvchilar (guruhlar bo'yicha) va Excel.

Hisob: oyning belgilangan (bekor qilinmagan) darslari; «kelmadi» (y) bitta ham bo'lmasa — 100%. Kechikish (l) kelgan
hisoblanadi, lekin alohida ko'rsatiladi («⏱ 2 marta kechikdi»), shunda «kechikmasdan 100%» ni ham ajratsa bo'ladi.
Muzlatilgan kunlar davomatga yozilmaydi, shuning uchun hisobga kirmaydi.
"""
from __future__ import annotations

import io
from datetime import date, datetime
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM
from sqlalchemy import select

from app import services as S
from app.config import settings
from app.db.models import Attendance, Enrollment, Group, Lesson, Student
from app.db.session import Session

router = Router()
TZ = ZoneInfo(settings.timezone)
MONTH_UZ = ["", "yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentyabr", "oktyabr",
            "noyabr", "dekabr"]


def today() -> date:
    return datetime.now(TZ).date()


def _months(t: date, n: int = 6) -> list[tuple[int, int]]:
    out, y, m = [], t.year, t.month
    for _ in range(n):
        out.append((y, m))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out


async def full_attendance(s, year: int, month: int) -> dict:
    """{"groups": [(guruh nomi, [{"name", "n", "late"}])], "total": o'quvchilar soni (100%), "checked": davomati bor o'quvchilar}."""
    d1 = date(year, month, 1)
    d2 = date(year + (month == 12), month % 12 + 1, 1)
    rows = (await s.execute(select(Attendance.enrollment_id, Attendance.mark).join(Lesson, Lesson.id == Attendance.lesson_id)
                            .where(Lesson.date >= d1, Lesson.date < d2, Lesson.cancelled.is_not(True),
                                   Attendance.mark.is_not(None)))).all()
    stat: dict[int, dict] = {}
    for eid, mark in rows:
        x = stat.setdefault(eid, {"n": 0, "y": 0, "l": 0})
        x["n"] += 1
        x["y"] += mark == "y"
        x["l"] += mark == "l"
    good = [eid for eid, x in stat.items() if x["n"] and not x["y"]]
    by_group: dict[str, list[dict]] = {}
    if good:
        info = (await s.execute(select(Enrollment.id, Student.full_name, Student.status, Group.name)
                                .join(Student, Student.id == Enrollment.student_id).join(Group, Group.id == Enrollment.group_id)
                                .where(Enrollment.id.in_(good)))).all()
        for eid, name, status, gname in info:
            if status == "ketgan":
                continue
            by_group.setdefault(gname, []).append({"name": name, "n": stat[eid]["n"], "late": stat[eid]["l"]})
    groups = sorted(((g, sorted(v, key=lambda r: (r["late"], r["name"]))) for g, v in by_group.items()), key=lambda x: x[0])
    return {"groups": groups, "total": sum(len(v) for _, v in groups), "checked": len(stat),
            "strict": sum(1 for _, v in groups for r in v if not r["late"])}


def _kb(y: int, m: int) -> IM:
    ms = _months(today())
    chips = [IB(text=("• " if (yy, mm) == (y, m) else "") + f"{MONTH_UZ[mm][:3]} {str(yy)[2:]}",
                callback_data=f"afm:{yy}-{mm:02d}") for yy, mm in ms]
    return IM(inline_keyboard=[chips[:3], chips[3:], [IB(text="📥 Excel", callback_data=f"afx:{y}-{m:02d}")]])


def render(d: dict, y: int, m: int) -> str:
    head = [f"✅ <b>100% davomat · {MONTH_UZ[m]} {y}</b>",
            f"Birorta ham darsni qoldirmagan: <b>{d['total']}</b> ta (davomati bor {d['checked']} ta o'rindan)"
            + (f" · kechikmasdan: {d['strict']} ta" if d["total"] else ""), ""]
    if not d["groups"]:
        return "\n".join(head + ["Bu oyda 100% davomatli o'quvchi yo'q (yoki davomat olinmagan)."])
    lines = []
    for g, rows in d["groups"]:
        lines.append(f"<b>{g}</b> — {len(rows)} ta")
        lines += [f"• {r['name']} — {r['n']} dars" + (f" · ⏱ {r['late']} marta kechikdi" if r["late"] else "") for r in rows]
        lines.append("")
    text = "\n".join(head + lines)
    if len(text) > 3800:
        text = text[:3700].rsplit("\n", 1)[0] + "\n\n…ro'yxat uzun — to'liq ro'yxat «📥 Excel» da."
    return text


async def _allowed(tg: int) -> bool:
    async with Session() as s:
        who = await S.who_by_tg(s, tg)
    return bool(who.staff and who.staff.current_role in ("rahbar", "admin"))


def _ym(c: CallbackQuery) -> tuple[int, int]:
    arg = c.data.split(":")[1]
    if arg == "menu":
        t = today()
        return t.year, t.month
    y, m = map(int, arg.split("-"))
    return y, m


@router.callback_query(F.data.startswith("afm:"))
async def show(c: CallbackQuery) -> None:
    if not await _allowed(c.from_user.id):
        await c.answer("Faqat rahbar va admin.", show_alert=True)
        return
    y, m = _ym(c)
    async with Session() as s:
        d = await full_attendance(s, y, m)
    await c.answer()
    if c.data.endswith(":menu"):
        await c.message.answer(render(d, y, m), reply_markup=_kb(y, m))
    else:
        await c.message.edit_text(render(d, y, m), reply_markup=_kb(y, m))


@router.callback_query(F.data.startswith("afx:"))
async def excel(c: CallbackQuery) -> None:
    if not await _allowed(c.from_user.id):
        await c.answer("Faqat rahbar va admin.", show_alert=True)
        return
    from openpyxl import Workbook
    from openpyxl.styles import Font
    y, m = _ym(c)
    async with Session() as s:
        d = await full_attendance(s, y, m)
    wb = Workbook()
    ws = wb.active
    ws.title = f"{y}-{m:02d}"
    ws.append(["Guruh", "O'quvchi", "Darslar", "Kechikdi", "Kechikmasdan 100%"])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for g, rows in d["groups"]:
        for r in rows:
            ws.append([g, r["name"], r["n"], r["late"], "ha" if not r["late"] else ""])
    for col, w in zip("ABCDE", (24, 30, 10, 10, 18)):
        ws.column_dimensions[col].width = w
    buf = io.BytesIO()
    wb.save(buf)
    await c.answer()
    await c.message.answer_document(BufferedInputFile(buf.getvalue(), f"100_davomat_{y}-{m:02d}.xlsx"),
                                    caption=f"✅ 100% davomat · {MONTH_UZ[m]} {y}: {d['total']} ta o'quvchi")
