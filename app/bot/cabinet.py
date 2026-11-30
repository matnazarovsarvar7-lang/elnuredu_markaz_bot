"""Qatnashchi kabineti (bot tomoni): to'liq natija tugmasi, ustoz yechimlari, sertifikat uchun rasm.

- result_kb(z)        — natija xabari ostidagi tugmalar: «📊 To'liq natija» (mini-ilova), «🖼 Sertifikatga rasm»
- msol:<moc>          — ustoz yechimlar PDF'i va/yoki video havolasini yuklaydi (faqat MOC yaratuvchilari)
- cph                 — qatnashchi sertifikat uchun rasmini yuboradi; mavjud sertifikatlari rasm bilan qayta chiziladi
"""
from __future__ import annotations

import logging
import re

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message, WebAppInfo
from sqlalchemy import or_, select

from app.config import settings
from app.db.models import Certificate, Moc, MocSeat, Setting, Student
from app.db.session import Session
from app.logic import moc as M

router = Router(name="cabinet")
log = logging.getLogger(__name__)
_UNAME: dict[str, str] = {}


class Cab(StatesGroup):
    sol = State()
    photo = State()


def result_url(zid: int, uname: str = "") -> str:
    if not settings.print_host:
        return ""
    return f"https://{settings.print_host}/o/r?z={zid}" + (f"&b={uname}" if uname else "")


def cabinet_url(uname: str = "") -> str:
    if not settings.print_host:
        return ""
    return f"https://{settings.print_host}/o/c" + (f"?b={uname}" if uname else "")


async def _uname(bot: Bot) -> str:
    if "u" not in _UNAME:
        try:
            _UNAME["u"] = (await bot.get_me()).username or ""
        except Exception:
            return ""
    return _UNAME["u"]


async def result_kb(bot: Bot, z: MocSeat, cert_photo: bool = True) -> IM | None:
    rows = []
    url = result_url(z.id, await _uname(bot))
    if url:
        rows.append([IB(text="📊 To'liq natija va tahlil", web_app=WebAppInfo(url=url))])
    if cert_photo and z.tg_id and not z.student_id:
        rows.append([IB(text="🖼 Sertifikatga rasmimni qo'yish", callback_data="cph")])
    return IM(inline_keyboard=rows) if rows else None


# ======================= sertifikat uchun rasm =======================
def photo_key(tg: int) -> str:
    return f"cphoto:{tg}"


async def photo_file_id(s, tg: int | None) -> str | None:
    if not tg:
        return None
    row = await s.get(Setting, photo_key(tg))
    return (row.value or {}).get("file_id") if row else None


async def owner_tg(s, c: Certificate) -> int | None:
    """Sertifikat egasining Telegram ID si (rasm shu odamniki bo'ladi)."""
    if c.seat_id:
        z = await s.get(MocSeat, c.seat_id)
        if z and z.tg_id:
            return z.tg_id
    if c.student_id:
        st = await s.get(Student, c.student_id)
        if st and st.tg_id:
            return st.tg_id
    return None


async def photo_start(m: Message, state: FSMContext) -> bool:
    """Kabinet Profilidagi «Sertifikat uchun rasm» → /start cph: rasm so'rash oqimi (faqat o'rni borlar)."""
    async with Session() as s:
        has = (await s.execute(select(MocSeat.id).where(MocSeat.tg_id == m.from_user.id).limit(1))).first()
    if not has:
        return False
    await state.set_state(Cab.photo)
    await m.answer(_PHOTO_ASK)
    return True


_PHOTO_ASK = ("🖼 <b>Sertifikat uchun rasm</b>\n\nYuzingiz aniq ko'ringan, och fondagi rasmingizni yuboring "
              "(pasport yoki hujjat rasmi kabi). Rasm barcha sertifikatlaringizga qo'yiladi.\n\n"
              "Bekor qilish: /start")


@router.callback_query(F.data == "cph")
async def photo_ask(c: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(Cab.photo)
    await c.answer()
    await c.message.answer(_PHOTO_ASK)


@router.message(Cab.photo, F.photo)
async def photo_got(m: Message, state: FSMContext, bot: Bot) -> None:
    fid = m.photo[-1].file_id
    tg = m.from_user.id
    async with Session() as s:
        row = await s.get(Setting, photo_key(tg))
        if row:
            row.value = {"file_id": fid}
        else:
            s.add(Setting(key=photo_key(tg), value={"file_id": fid}))
        seat_ids = list((await s.execute(select(MocSeat.id).where(MocSeat.tg_id == tg))).scalars())
        ids = list((await s.execute(select(Certificate.id).where(Certificate.seat_id.in_(seat_ids or [-1]))))
                   .scalars())
        await s.commit()
    await state.clear()
    if not ids:
        await m.answer("✅ Rasm saqlandi. Keyingi sertifikatlaringizga shu rasm qo'yiladi.")
        return
    await m.answer(f"✅ Rasm saqlandi. {len(ids)} ta sertifikatingiz rasm bilan qayta tayyorlanmoqda…")
    from app.bot.certs import deliver
    try:
        await deliver(bot, ids, "Sertifikat (rasm bilan)", [], resend=True)
    except Exception:
        log.exception("sertifikatni rasm bilan qayta yuborish")


@router.message(Cab.photo, ~F.text.startswith("/"))
async def photo_wrong(m: Message) -> None:
    await m.answer("Iltimos, rasm yuboring (fayl emas, oddiy rasm). Bekor qilish: /start")


# ======================= ustoz yechimlari =======================
async def _maker(s, tg: int) -> bool:
    from app.bot.moc import MAKERS, _role, _staff
    return _role(await _staff(s, tg)) in MAKERS


@router.callback_query(F.data.startswith("msol:"))
async def sol_ask(c: CallbackQuery, state: FSMContext) -> None:
    mid = int(c.data.split(":")[1])
    async with Session() as s:
        if not await _maker(s, c.from_user.id):
            return await c.answer("Faqat imtihon tuzuvchilar uchun", show_alert=True)
        moc = await s.get(Moc, mid)
    sl = (moc.meta or {}).get("sol") or {}
    await state.set_state(Cab.sol)
    await state.update_data(mid=mid)
    await c.answer()
    now = []
    if sl.get("pages"):
        now.append(f"PDF: {sl['pages']} sahifa")
    if sl.get("video"):
        now.append("video havola bor")
    if sl.get("vmap"):
        now.append(f"video vaqtlari: {len(sl['vmap'])} savol")
    await c.message.answer(
        f"📘 <b>{moc.title} — yechimlar</b>\n" + (f"Hozir: {', '.join(now)}\n" if now else "")
        + "\nYechimlar <b>PDF faylini</b> yuboring va/yoki <b>video havolasini</b> (YouTube) yozing. Savol-savol havola uchun make_video.py bergan "
        "<b>savol_xaritasi.json</b> faylini ham yuboring.\n"
        "Qatnashchilar ularni faqat imtihon yakunlangach, natija sahifasida ko'radi.\n\n"
        "Tugatish: «tayyor» deb yozing. O'chirish: «o'chir».")


@router.message(Cab.sol, F.document)
async def sol_pdf(m: Message, state: FSMContext, bot: Bot) -> None:
    doc = m.document
    if (doc.file_name or "").lower().endswith(".json"):
        return await sol_vmap(m, state, bot)
    if not (doc.mime_type == "application/pdf" or (doc.file_name or "").lower().endswith(".pdf")):
        return await m.answer("Faqat PDF (yechim) yoki savol_xaritasi.json (video vaqtlari) qabul qilinadi.")
    from app.logic.printing import pdf_pages
    buf = await bot.download(doc.file_id)
    pages = pdf_pages(buf.read())
    if not pages:
        return await m.answer("PDF faylni o'qib bo'lmadi. Boshqa fayl yuboring.")
    await _save_sol(m, state, bot, {"file_id": doc.file_id, "pages": pages})


async def sol_vmap(m: Message, state: FSMContext, bot: Bot) -> None:
    """make_video.py yozgan savol_xaritasi.json: savol raqami → videodagi soniya."""
    import json
    from app.logic import result_view as RV
    if (m.document.file_size or 0) > 50_000:
        return await m.answer("Fayl juda katta — bu savol_xaritasi.json bo'lishi kerak.")
    mid = (await state.get_data()).get("mid")
    async with Session() as s:
        moc = await s.get(Moc, mid)
        n_q = M.parse_spec(moc.spec).n_questions if moc else 0
    buf = await bot.download(m.document.file_id)
    try:
        raw = json.loads(buf.read().decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError):
        return await m.answer("Faylni o'qib bo'lmadi (JSON emas).")
    vmap, err = RV.parse_vmap(raw, n_q or 100)
    if vmap is None:
        return await m.answer("⚠️ " + err)
    await _save_sol(m, state, bot, {"vmap": vmap})


@router.message(Cab.sol, F.text, ~F.text.startswith("/"))
async def sol_text(m: Message, state: FSMContext, bot: Bot) -> None:
    t = (m.text or "").strip()
    if t.lower() in ("tayyor", "bo'ldi", "boldi"):
        await state.clear()
        return await m.answer("✅ Yechimlar saqlandi.")
    if t.lower() in ("o'chir", "ochir", "o‘chir"):
        return await _save_sol(m, state, bot, None)
    url = re.search(r"https?://\S+", t)
    if not url:
        return await m.answer("Havola topilmadi. PDF yuboring, video havolasini yozing yoki «tayyor» deng.")
    await _save_sol(m, state, bot, {"video": url.group(0)[:300]})


async def _save_sol(m: Message, state: FSMContext, bot: Bot, part: dict | None) -> None:
    mid = (await state.get_data()).get("mid")
    async with Session() as s:
        moc = await s.get(Moc, mid)
        if not moc:
            await state.clear()
            return
        meta = dict(moc.meta or {})
        if part is None:
            meta.pop("sol", None)
        else:
            meta["sol"] = {**(meta.get("sol") or {}), **part}
        done = moc.status == "yakun"
        title = moc.title
        notify = done and part is not None and not meta.get("sol_sent")
        seats = list((await s.execute(select(MocSeat).where(MocSeat.moc_id == mid, MocSeat.result.is_not(None),
                                                            or_(MocSeat.tg_id.is_not(None), MocSeat.student_id.is_not(None))))
                      ).scalars()) if notify else []
        if seats:
            meta["sol_sent"] = True
        moc.meta = meta
        targets = []
        for z in seats:
            from app import services as S
            tgs = await S.parent_tg_ids(s, z.student_id) if z.student_id else []
            if z.tg_id and z.tg_id not in tgs:
                tgs.append(z.tg_id)
            targets.append((z, tgs))
        await s.commit()
    if part is None:
        await m.answer("🗑 Yechimlar o'chirildi. Yangisini yuborishingiz mumkin yoki «tayyor» deng.")
        return
    await m.answer("✅ Qabul qilindi. Yana qo'shasizmi? Yo'q bo'lsa — «tayyor».")
    sent = 0
    for z, tgs in targets:
        kb = await result_kb(bot, z, cert_photo=False)
        for t in tgs:
            try:
                await bot.send_message(t, f"📘 <b>{title}</b> — ustoz yechimlari yuklandi. Natija sahifasida ko'ring.",
                                       reply_markup=kb)
                sent += 1
            except Exception:
                pass
    if sent:
        await m.answer(f"📨 {sent} ta qatnashchiga yechimlar haqida xabar yuborildi.")
