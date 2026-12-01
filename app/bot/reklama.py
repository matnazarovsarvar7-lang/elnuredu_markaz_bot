"""📣 Reklama (rahbar): butun o'quvchilar bazasi (faol, muzlatilgan, ketgan, arizachilar) — hisob va Excel;
botga ulangan oila/arizachilarga reklama xabari. Baza hech qachon o'chirilmaydi: ketgan o'quvchi ham saqlanadi.
Reklamadan chiqqanlarga (/reklama_off) yoki botni bloklaganlarga xabar yuborilmaydi."""
from __future__ import annotations

import asyncio
import io
from datetime import date

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message
from sqlalchemy import select

from app import services as S
from app.bot import keyboards as K
from app.bot.notify import send
from app.db.models import Enrollment, Lead, Parent, Setting, Student, StudentParent
from app.db.session import Session

router = Router()
SEGMENTS = {"faol": "🟢 Faol o'quvchilar", "muz": "❄️ Muzlatilganlar", "ketgan": "🚪 Ketgan o'quvchilar",
            "lead": "🧲 Arizachilar (o'quvchi bo'lmagan)", "all": "👥 Hammasi"}
OPT_OUT = "\n\n<i>Reklamadan chiqish: /reklama_off</i>"
STATUS_UZ = {"faol": "Faol", "muzlatilgan": "Muzlatilgan", "ketgan": "Ketgan"}


class Rk(StatesGroup):
    text = State()


async def _boss(s, tg: int):
    st = (await S.who_by_tg(s, tg)).staff
    return st if st and st.current_role == "rahbar" else None


async def counts(s) -> dict:
    """Har bo'lim: jami odam va botga ulangan (xabar yuborish mumkin) soni."""
    out = {}
    studs = list((await s.execute(select(Student))).scalars())
    by_status = {"faol": [], "muz": [], "ketgan": []}
    for x in studs:
        by_status[{"faol": "faol", "muzlatilgan": "muz", "ketgan": "ketgan"}.get(x.status, "faol")].append(x.id)
    for k, ids in by_status.items():
        out[k] = {"total": len(ids), "reach": len(await recipients(s, k))}
    leads = (await s.execute(select(Lead).where(Lead.status != "oquvchi"))).scalars().all()
    out["lead"] = {"total": len(leads), "reach": len(await recipients(s, "lead"))}
    out["all"] = {"total": len(studs) + len(leads), "reach": len(await recipients(s, "all"))}
    return out


async def recipients(s, seg: str) -> list[int]:
    """Xabar oladigan Telegram id lar (takrorsiz): botga ulangan, bloklamagan, reklamadan chiqmagan."""
    tgs: set[int] = set()
    if seg in ("faol", "muz", "ketgan", "all"):
        q = select(Student.id, Student.tg_id, Student.status, Student.bot_blocked_at)
        rows = (await s.execute(q)).all()
        ids = {}
        for sid, tg, status, blocked in rows:
            key = {"faol": "faol", "muzlatilgan": "muz", "ketgan": "ketgan"}.get(status, "faol")
            if seg == "all" or key == seg:
                ids[sid] = (tg, blocked)
        for tg, blocked in ids.values():
            if tg and not blocked:
                tgs.add(tg)
        links = (await s.execute(select(StudentParent.student_id, Parent.tg_id, Parent.bot_blocked_at).join(
            Parent, Parent.id == StudentParent.parent_id))).all()
        for sid, tg, blocked in links:
            if sid in ids and tg and not blocked:
                tgs.add(tg)
    if seg in ("lead", "all"):
        for tg in (await s.execute(select(Lead.tg_id).where(Lead.status != "oquvchi", Lead.tg_id.is_not(None)))).scalars():
            tgs.add(tg)
    off = {int(k[8:]) for k in (await s.execute(select(Setting.key).where(Setting.key.like("adv_off_%")))).scalars()}
    return sorted(tgs - off)


def menu_kb(c: dict) -> IM:
    rows = [[IB(text=f"{SEGMENTS[k]} — {c[k]['total']} (botda {c[k]['reach']})", callback_data=f"rk:seg:{k}")] for k in SEGMENTS]
    rows.append([IB(text="📥 Butun baza — Excel (kelgan va ketgan)", callback_data="rk:xl")])
    return IM(inline_keyboard=rows)


MENU_TEXT = ("📣 <b>Reklama</b>\n\nO'quvchilar bazasi saqlanadi: kelgan, muzlatilgan va ketgan barcha o'quvchilar hamda arizachilar.\n"
             "• Bo'limni tanlang — shu bo'limga botda reklama xabari yuborasiz (faqat botga ulanganlarga).\n"
             "• Telefonlari bor butun bazani Excel qilib olasiz (SMS yoki qo'ng'iroq uchun).")


@router.message(F.text == K.B_AD)
async def ad_menu(m: Message, state: FSMContext) -> None:
    await state.clear()
    async with Session() as s:
        if not await _boss(s, m.from_user.id):
            return
        c = await counts(s)
    await m.answer(MENU_TEXT, reply_markup=menu_kb(c))


@router.callback_query(F.data.startswith("rk:seg:"))
async def ad_segment(c: CallbackQuery, state: FSMContext) -> None:
    seg = c.data.split(":")[2]
    async with Session() as s:
        if not await _boss(s, c.from_user.id) or seg not in SEGMENTS:
            await c.answer("Faqat rahbar.", show_alert=True)
            return
        n = len(await recipients(s, seg))
    if not n:
        await c.answer("Bu bo'limda botga ulangan odam yo'q — Excel orqali SMS/qo'ng'iroq qiling.", show_alert=True)
        return
    await state.set_state(Rk.text)
    await state.update_data(seg=seg)
    await c.answer()
    await c.message.answer(f"📣 <b>{SEGMENTS[seg]}</b> — {n} ta odamga.\nReklama matnini yozing (rasm yubormang, faqat matn):")


@router.message(Rk.text)
async def ad_preview(m: Message, state: FSMContext) -> None:
    text = (m.text or "").strip()
    if len(text) < 5 or len(text) > 3500:
        await m.answer("Matn 5 dan 3500 belgigacha bo'lsin.")
        return
    d = await state.get_data()
    async with Session() as s:
        n = len(await recipients(s, d["seg"]))
    await state.update_data(text=text)
    await m.answer(f"👀 <b>Ko'rinishi</b> ({SEGMENTS[d['seg']]}, {n} ta odam):\n\n{text}{OPT_OUT}", reply_markup=IM(inline_keyboard=[
        [IB(text=f"✅ {n} ta odamga yuborish", callback_data="rk:go"), IB(text="❌ Bekor", callback_data="rk:no")]]))


@router.callback_query(F.data == "rk:no")
async def ad_cancel(c: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await c.answer("Bekor qilindi")
    await c.message.edit_reply_markup(reply_markup=None)


@router.callback_query(F.data == "rk:go")
async def ad_send(c: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    d = await state.get_data()
    await state.clear()
    if not d.get("text"):
        await c.answer("Qaytadan boshlang.", show_alert=True)
        return
    async with Session() as s:
        st = await _boss(s, c.from_user.id)
        if not st:
            await c.answer("Faqat rahbar.", show_alert=True)
            return
        tgs = await recipients(s, d["seg"])
        await S.audit(s, st, "reklama", segment=d["seg"], recipients=len(tgs), text=d["text"][:200])
        await s.commit()
    await c.answer("Yuborilmoqda…")
    await c.message.edit_reply_markup(reply_markup=None)
    ok = 0
    for tg in tgs:
        ok += bool(await send(bot, tg, d["text"] + OPT_OUT))
        await asyncio.sleep(0.06)                          # Telegram chegarasi (≈ 20 xabar/soniya)
    await c.message.answer(f"✅ Reklama yuborildi: {ok} ta yetib bordi, {len(tgs) - ok} ta yetmadi (bloklagan yoki o'chirgan).")


@router.message(Command("reklama_off"))
async def ad_off(m: Message) -> None:
    async with Session() as s:
        if not await s.get(Setting, f"adv_off_{m.from_user.id}"):
            s.add(Setting(key=f"adv_off_{m.from_user.id}", value={"on": True}))
            await s.commit()
    await m.answer("Reklama xabarlari o'chirildi. Davomat, to'lov va vazifa xabarlari kelaveradi. Qayta yoqish: /reklama_on")


@router.message(Command("reklama_on"))
async def ad_on(m: Message) -> None:
    async with Session() as s:
        row = await s.get(Setting, f"adv_off_{m.from_user.id}")
        if row:
            await s.delete(row)
            await s.commit()
    await m.answer("Reklama xabarlari yoqildi.")


async def base_rows(s) -> list[list]:
    """Butun baza (ketganlar ham): bitta qator — bitta o'quvchi."""
    studs = list((await s.execute(select(Student).order_by(Student.full_name))).scalars())
    par: dict[int, list[Parent]] = {}
    for sid, p in (await s.execute(select(StudentParent.student_id, Parent).join(Parent, Parent.id == StudentParent.parent_id))).all():
        par.setdefault(sid, []).append(p)
    from sqlalchemy.orm import selectinload
    enrs: dict[int, list[Enrollment]] = {}
    for e in (await s.execute(select(Enrollment).options(selectinload(Enrollment.group)).order_by(Enrollment.join_date))).scalars():
        enrs.setdefault(e.student_id, []).append(e)
    rows = []
    for x in studs:
        es = enrs.get(x.id, [])
        ps = par.get(x.id, [])
        rows.append([x.full_name, STATUS_UZ.get(x.status, x.status), x.grade or "", x.school or "", x.region or "", x.source or "",
                     "; ".join(f"{e.group.name} ({e.join_date:%d.%m.%Y}" + (f" – {e.left_date:%d.%m.%Y}" if e.left_date else "") + ")" for e in es),
                     min((e.join_date for e in es), default=None) and f"{min(e.join_date for e in es):%d.%m.%Y}" or "",
                     max((e.left_date for e in es if e.left_date), default=None) and f"{max(e.left_date for e in es if e.left_date):%d.%m.%Y}" or "",
                     "; ".join(p.phone for p in ps) or (x.phone or ""), "; ".join(p.full_name or "" for p in ps if p.full_name),
                     "Ha" if (x.tg_id or any(p.tg_id for p in ps)) else "Yo'q", f"{x.created_at:%d.%m.%Y}" if x.created_at else ""])
    return rows


@router.callback_query(F.data == "rk:xl")
async def ad_excel(c: CallbackQuery, bot: Bot) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    async with Session() as s:
        if not await _boss(s, c.from_user.id):
            await c.answer("Faqat rahbar.", show_alert=True)
            return
        rows = await base_rows(s)
        leads = list((await s.execute(select(Lead).order_by(Lead.created_at.desc()))).scalars())
    await c.answer("Tayyorlanmoqda…")
    wb = Workbook()
    ws = wb.active
    ws.title = "O'quvchilar"
    head = ["Ism", "Holat", "Sinf", "Maktab", "Hudud", "Qayerdan bildi", "Guruhlar (kirgan – ketgan)", "Birinchi kelgan",
            "Oxirgi ketgan", "Telefon (ota-ona)", "Ota-ona ismi", "Botda", "Bazaga qo'shilgan"]
    ws.append(head)
    for r in rows:
        ws.append(r)
    ws2 = wb.create_sheet("Arizachilar")
    ws2.append(["Ism", "Telefon", "Fan", "Holat", "Sana"])
    for x in leads:
        ws2.append([x.child_name, x.phone or "", x.subject or "", x.status, f"{x.created_at:%d.%m.%Y}" if x.created_at else ""])
    for sh in (ws, ws2):
        for cell in sh[1]:
            cell.font = Font(bold=True)
        sh.freeze_panes = "A2"
        for col in sh.columns:
            sh.column_dimensions[col[0].column_letter].width = min(40, max(10, max(len(str(v.value or "")) for v in col[:60]) + 2))
    buf = io.BytesIO()
    wb.save(buf)
    await c.message.answer_document(BufferedInputFile(buf.getvalue(), f"elnur_baza_{date.today():%Y-%m-%d}.xlsx"),
                                    caption=f"📥 Butun baza: {len(rows)} o'quvchi (faol, muzlatilgan, ketgan) va {len(leads)} arizachi. "
                                            "Faylni begonalarga bermang — unda telefon raqamlari bor.")
