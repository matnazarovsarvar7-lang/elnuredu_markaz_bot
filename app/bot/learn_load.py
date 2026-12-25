"""/kontent — o'quv yo'liga ommaviy yuklash (faqat rahbar).

Shu rejimda botga yuboriladi: kontent fayli (.txt yoki .zip), kod izohli video (m2-87), kod nomli PDF (m2-87.pdf),
«m2-87 https://youtu.be/…» qatorlari. Matn fayl avval tekshiriladi, hisobot chiqadi va tasdiqdan keyin yoziladi."""
from __future__ import annotations

import re
import secrets
import time
from html import escape as _esc

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message
from sqlalchemy import func, select

from app import services as S
from app.db.models import LearnNote, LearnQuestion, LearnTest, LearnTopic, Setting, Staff
from app.db.session import Session
from app.learn_api import _videos
from app.learn_files import remove, restore, save, set_video
from app.logic import learn as L
from app.logic import learnfile as LF

router = Router(name="learn_load")
_wait: dict[str, dict] = {}
TTL = 1800


def escape(x: str) -> str:
    return _esc(x, quote=False)


class Kon(StatesGroup):
    on = State()


async def _boss(s, tg: int):
    who = await S.who_by_tg(s, tg)
    return who.staff if who.staff and who.staff.current_role == "rahbar" else None


async def _topics(s) -> list[LearnTopic]:
    return list((await s.execute(select(LearnTopic).where(LearnTopic.active).order_by(LearnTopic.pos))).scalars())


async def status(s) -> dict[str, list[tuple[LearnTopic, list[str]]]]:
    """Yo'l → [(mavzu, yetishmayotgan qismlar)]"""
    cnt = dict((await s.execute(select(LearnQuestion.topic, func.count(LearnQuestion.id)).where(LearnQuestion.active)
                                .group_by(LearnQuestion.topic))).all())
    out: dict = {k: [] for k in L.TRACKS}
    for t in await _topics(s):
        c, n = t.content or {}, cnt.get(t.code, 0)
        miss = [name for name, ok in (("dars", c.get("lesson")), ("misol", c.get("examples")), ("video", _videos(t) or c.get("tgv")),
                                      ("PDF", c.get("pdf")), (f"savol {n}/20", n >= 20)) if not ok]
        out.setdefault(t.track, []).append((t, miss))
    return out


HELP = ("📚 <b>Saytga kontent yuklash</b>\n\n{st}\n\n<b>Shu yerga yuboring:</b>\n"
        "• <b>.txt</b> yoki <b>.zip</b> fayl: dars, misol, savollar, bo'lim nazorati, sinov imtihoni, markaz ma'lumoti\n"
        "• <b>Video</b>, izohiga mavzu kodini yozing: <code>m2-87</code>\n"
        "• <b>YouTube havolalari</b>, har qatorda: <code>m2-87 havola</code>\n"
        "• <b>PDF</b>, nomi yoki izohi kod bilan: <code>m2-87.pdf</code>\n\n"
        "Mavzuni ko'rish, saytdan olish yoki oldingi holatga qaytarish: kodini yozing, masalan <code>m2-87</code>\n\nBir vaqtda ko'p fayl yuborsangiz ham bo'ladi. Tugatish: «tayyor».")
KB = IM(inline_keyboard=[[IB(text="📄 Namuna fayl", callback_data="lkt:tpl"), IB(text="🔎 Nima yetishmaydi", callback_data="lkt:miss")],
                         [IB(text="🔢 Mavzu kodlari", callback_data="lkt:codes"), IB(text="🏁 Nazorat namunasi", callback_data="lkt:test")]])


@router.message(Command("kontent"))
async def begin(m: Message, state: FSMContext) -> None:
    async with Session() as s:
        if not await _boss(s, m.from_user.id):
            return
        st = await status(s)
        tests = list((await s.execute(select(LearnTest.code).where(LearnTest.active))).scalars())
    rows = []
    for k, l in st.items():
        rows.append(f"{L.TRACKS[k][0]}: reja hali berilmagan" if not l else f"{L.TRACKS[k][0]}: {sum(not [x for x in miss if x not in ('video', 'PDF')] for _, miss in l)} / {len(l)} mavzu to'liq")
    rows.append(f"Yuklangan nazorat: {sum(c.startswith('nz:') for c in tests)}, sinov imtihoni: {sum(c.startswith('im:') for c in tests)}")
    await state.clear()
    await state.set_state(Kon.on)
    await m.answer(HELP.format(st="\n".join(rows)), reply_markup=KB)


@router.callback_query(F.data.startswith("lkt:"))
async def info_cb(c: CallbackQuery) -> None:
    async with Session() as s:
        if not await _boss(s, c.from_user.id):
            return await c.answer("Faqat rahbar uchun", show_alert=True)
        st = await status(s)
    await c.answer()
    what = c.data.split(":")[1]
    if what == "tpl":
        await c.message.answer_document(BufferedInputFile(LF.TEMPLATE.encode(), "namuna-mavzu.txt"),
                                        caption="Shu ko'rinishda to'ldiring. Bitta faylga istalgancha mavzu yozsa bo'ladi.")
        return
    if what == "test":
        await c.message.answer_document(BufferedInputFile(LF.TEST_TEMPLATE.encode(), "namuna-nazorat.txt"),
                                        caption="Bo'lim nazorati va sinov imtihoni ko'rinishi. Har birida kamida 10 ta savol bo'lsin. "
                                                "Nazorat yuklanmagan bo'limda test mavzu savollaridan o'zi yig'iladi.")
        return
    for k, l in st.items():
        if not l:
            continue
        lines = [f"<code>{t.code}</code> {escape(t.title)}" + (f": {', '.join(miss)}" if what == "miss" else "")
                 for t, miss in l if miss or what == "codes"]
        lines = lines or ["Hammasi to'liq ✅"]
        for i in range(0, len(lines), 45):                   # Telegram xabari 4096 belgidan oshmasin
            await c.message.answer((f"<b>{L.TRACKS[k][0]}</b>\n" if not i else "") + "\n".join(lines[i:i + 45]))


# ======================= fayllar =======================
def _gc() -> None:
    for k in [k for k, v in _wait.items() if time.time() - v["t"] > TTL]:
        _wait.pop(k, None)


def report(p: LF.Pack, have: dict[str, str]) -> str:
    """Tekshiruv hisoboti. have — bazadagi kod → nom."""
    out = []
    known = set(have)
    have = have | {c: n for secs in p.order.values() for _, l in secs for c, n in l if n}
    for t in p.topics.values():
        name = escape(t.title or have.get(t.code, ""))
        part = [f"{len(x)} {n}" for n, x in (("dars", t.lesson), ("misol", t.examples), ("video", [x for x in t.videos if x["v"]]), ("video savoli", t.quiz + [q for x in t.videos for q in x["quiz"]]), ("vazifa", [q for q in t.questions if q["part"] == "vazifa"]),
                                               ("chiqish savoli", [q for q in t.questions if q["part"] == "chiqish"]), ("savol", [q for q in t.questions if not q["part"]])) if x] + (["video"] if t.video else [])
        out.append(f"{'❌' if t.errors else '✅'} <code>{t.code}</code> {name}: {', '.join(part) or 'nomi yoki maqsadi'}")
        out += [f"   • {escape(e)}" for e in t.errors[:6]] + ([f"   • yana {len(t.errors) - 6} ta xato"] if len(t.errors) > 6 else [])
        out += [f"   ⚠️ {escape(w)}" for w in t.warnings if not t.errors]
    for t in p.tests.values():
        name = f"{t.title} ({L.TRACKS[t.ref[:2]][0]})" if t.kind == "imtihon" else f"Bo'lim nazorati, {t.ref} {have.get(t.ref, '')}"
        info = "saytdan olinadi" if t.closed else f"{len(t.questions)} savol" + (f", bir urinishda {t.count}" if t.count else "") + (f", {t.minutes} daqiqa" if t.minutes else "")
        out.append(f"{'❌' if t.errors else '✅'} 🏁 {escape(name)}: {info}")
        out += [f"   • {escape(e)}" for e in t.errors[:6]] + ([f"   • yana {len(t.errors) - 6} ta xato"] if len(t.errors) > 6 else [])
        out += [f"   ⚠️ {escape(w)}" for w in t.warnings if not t.errors]
    for k, secs in p.order.items():
        codes = {c for _, l in secs for c, _ in l}
        gone = sorted(c for c in known if c.startswith(k + "-") and c not in codes)
        out.append(f"🔢 {L.TRACKS[k][0]} tartibi: {len(secs)} bo'lim, {len(codes)} mavzu" + (f"\n   ⚠️ ro'yxatda yo'q, saytdan yashirinadi: {', '.join(gone)}" if gone else ""))
    if p.pdfs:
        out.append(f"📎 PDF: {', '.join(sorted(p.pdfs))}")
    names = {"markaz": "markaz ma'lumoti", "ustoz": "ustozlar", "kurs": "kurslar"}
    if p.site:
        out.append("🏫 " + ", ".join(names[k] + (f" ({len(v)})" if isinstance(v, list) else "") for k, v in p.site.items()))
    out += [f"❗️ {escape(e)}" for e in p.errors[:15]]
    txt = "\n".join(out)
    if len(txt) > 3600:
        both = [*p.topics.values(), *p.tests.values()]
        bad = sum(bool(t.errors) for t in both)
        keep = [x for x in out if not x.startswith("✅") and "⚠️" not in x]
        txt = f"✅ {len(both) - bad} qism to'g'ri, ❌ {bad} qismda xato\n" + "\n".join(keep)
        if len(txt) > 3600:
            txt = txt[:3600].rsplit("\n", 1)[0] + "\n…"
    return txt


def unknown(p: LF.Pack, have: dict, secs: dict) -> None:
    """Bazada ham, #TARTIB da ham yo'q mavzu yuklanmaydi."""
    new = {c for secs in p.order.values() for _, l in secs for c, _ in l}
    for t in p.topics.values():
        if t.code not in have and t.code not in new:
            t.errors.append("bunday mavzu yo'lda yo'q (#TARTIB bilan qo'shiladi)")
    seen: dict = {}
    for t in p.tests.values():
        if t.kind == "nazorat":
            if t.ref not in have and t.ref not in new:
                t.errors.append("bunday mavzu yo'lda yo'q")
            key = secs.get(t.ref, t.ref)
            if key in seen:
                t.errors.append(f"shu bo'limga faylda ikkita nazorat bor ({seen[key]})")
            seen[key] = t.ref
        lost = {q["link"] for q in t.questions if q["link"] and q["link"] not in have and q["link"] not in new}
        if lost:
            t.errors.append(f"savollardagi mavzu kodi topilmadi: {', '.join(sorted(lost))}")
    for k, order in p.order.items():
        for _, l in order:
            for c, name in l:
                if not name and c not in have:
                    p.errors.append(f"#TARTIB {k}: yangi mavzu {c} nomi yozilmagan")
    if any("nomi yozilmagan" in e for e in p.errors):
        p.order = {}
    for c in [c for c in p.pdfs if c not in have and c not in new]:
        p.pdfs.pop(c)
        p.errors.append(f"{c}.pdf: bunday mavzu yo'q")


@router.message(Kon.on, F.document)
async def got_doc(m: Message, bot: Bot) -> None:
    d = m.document
    name = d.file_name or ""
    async with Session() as s:
        if not await _boss(s, m.from_user.id):
            return
        ts = await _topics(s)
    have, secs = {t.code: t.title for t in ts}, {t.code: (t.track, t.sec_n) for t in ts}
    low = name.lower()
    if (d.mime_type or "").startswith("video/") or low.endswith((".mp4", ".mov", ".mkv")):
        return await _media(m, "tgv", d.file_id, name, have)
    if low.endswith(".pdf"):
        return await _media(m, "pdf", d.file_id, name, have)
    if not low.endswith((".txt", ".zip")):
        await m.answer("Bu yerda .txt, .zip, .pdf yoki video olinadi.")
        return
    if (d.file_size or 0) > 20 * 2 ** 20:
        await m.answer(f"{escape(name)}: 20 MB dan katta. Bir necha faylga bo'lib yuboring.")
        return
    p = LF.read(name, (await bot.download(d.file_id)).read())
    unknown(p, have, secs)
    head = f"📄 <b>{escape(name)}</b>\n\n" + report(p, have)
    if p.empty:
        await m.answer(head + "\n\nYuklanadigan narsa yo'q. Xatoni tuzatib, qayta yuboring.")
        return
    _gc()
    key = secrets.token_hex(5)
    _wait[key] = {"p": p, "tg": m.from_user.id, "t": time.time()}
    bad = any(t.errors for t in [*p.topics.values(), *p.tests.values()]) or p.errors
    await m.answer(head + "\n\nBerilgan qismlar eskisining o'rniga yoziladi." + (" Xatoli qismlar yuklanmaydi." if bad else ""),
                   reply_markup=IM(inline_keyboard=[[IB(text="✅ To'g'rilarini yuklash" if bad else "✅ Yuklash", callback_data=f"lko:{key}")],
                                                    [IB(text="❌ Bekor", callback_data=f"lkx:{key}")]]))


async def _media(m: Message, kind: str, fid: str, name: str, have: dict) -> None:
    cap = LF.norm(f"{m.caption or ''} {name}").lower()
    hit = re.search(r"(?<![a-z0-9])(m1|m2|gm|fz|bi)[-_ ]?(\d{2,3})(?!\d)", cap)
    code = f"{hit.group(1)}-{hit.group(2)}" if hit else ""
    if code not in have:
        await m.reply("Qaysi mavzu? Izohiga kodini yozib qayta yuboring, masalan: <code>m2-87</code>")
        return
    async with Session() as s:
        st = await _boss(s, m.from_user.id)
        t = (await s.execute(select(LearnTopic).where(LearnTopic.code == code))).scalar_one()
        t.content = {**(t.content or {}), kind: fid}
        await S.audit(s, st, "kontent", mavzu=code, qism="video" if kind == "tgv" else "PDF")
        await s.commit()
    await m.reply(f"✅ {'Video' if kind == 'tgv' else 'PDF'} qo'yildi: <code>{code}</code> {escape(have[code])}")


@router.message(Kon.on, F.video)
async def got_video(m: Message) -> None:
    async with Session() as s:
        if not await _boss(s, m.from_user.id):
            return
        have = dict((await s.execute(select(LearnTopic.code, LearnTopic.title).where(LearnTopic.active))).all())
    await _media(m, "tgv", m.video.file_id, m.video.file_name or "", have)


@router.message(Kon.on, F.text, ~F.text.startswith("/"))
async def got_text(m: Message, state: FSMContext) -> None:
    if LF.norm(m.text).strip().lower() in ("tayyor", "tugatdim", "bo'ldi"):
        await state.clear()
        await m.answer("✅ Yuklash rejimi yopildi. Qayta ochish: /kontent")
        return
    if LF.CODE.match(LF.norm(m.text).strip().lower()):
        async with Session() as s:
            if not await _boss(s, m.from_user.id):
                return
            txt, kb = await _card(s, LF.norm(m.text).strip().lower())
        await m.answer(txt, reply_markup=kb)
        return
    ok, bad = LF.links(m.text)
    async with Session() as s:
        st = await _boss(s, m.from_user.id)
        if not st:
            return
        rows = {t.code: t for t in (await s.execute(select(LearnTopic).where(LearnTopic.active, LearnTopic.code.in_({c.split(":")[0] for c in ok} or {"-"})))).scalars()}
        for c, v in ok.items():
            code, _, n = c.partition(":")
            if code in rows:
                rows[code].content = set_video(rows[code].content or {}, int(n or 1), v)
        if rows:
            await S.audit(s, st, "kontent", mavzu=", ".join(sorted(rows))[:300], qism="video")
        await s.commit()
    bad += [f"{c}: bunday mavzu yo'q" for c in ok if c.split(":")[0] not in rows]
    await m.answer((f"✅ {len(rows)} ta mavzuga video qo'yildi." if rows else "Video havolasi topilmadi.")
                   + ("\n\nTushunmadim:\n" + "\n".join("• " + escape(x) for x in bad[:10]) + "\n\nHar qator: <code>m2-87 https://youtu.be/…</code>" if bad else ""))


async def _card(s, code: str) -> tuple[str, IM | None]:
    t = (await s.execute(select(LearnTopic).where(LearnTopic.code == code, LearnTopic.active))).scalar_one_or_none()
    if not t:
        return "Bunday mavzu yo'q. Kodlar: /kontent, «Mavzu kodlari».", None
    c = t.content or {}
    n = (await s.execute(select(func.count(LearnQuestion.id)).where(LearnQuestion.topic == code, LearnQuestion.active))).scalar()
    rows = []
    if c.get("lesson") or c.get("examples") or n:
        rows.append([IB(text="🗑 Saytdan olish", callback_data=f"lkm:del:{code}")])
    if await s.get(Setting, f"learn:bak:{code}"):
        rows.append([IB(text="↩️ Oldingi holatga qaytarish", callback_data=f"lkm:back:{code}")])
    fk = list((await s.execute(select(LearnNote).where(LearnNote.topic == code).order_by(LearnNote.id.desc()).limit(10))).scalars())
    has = lambda k: "bor" if c.get(k) else "yo'q"                                       # noqa: E731
    return (f"<code>{code}</code> <b>{escape(t.title)}</b>\nDars: {len(c.get('lesson') or [])} ekran\nMisol: {len(c.get('examples') or [])}\nSavol: {n}\n"
            f"Video: {len(_videos(t)) or ('bor' if c.get('tgv') else "yo'q")}\nPDF: {has('pdf')}"
            + ("\n\n💬 Oxirgi fikrlar:" + "".join(f"\n• {escape(x.name or 'ismsiz')}{escape(f' ({x.place[:60]})' if x.place else '')}: {escape(x.text[:200])}" for x in fk) if fk else "")), IM(inline_keyboard=rows) if rows else None


@router.callback_query(F.data.startswith("lkm:"))
async def topic_cb(c: CallbackQuery) -> None:
    _, what, code = c.data.split(":")
    async with Session() as s:
        st = await _boss(s, c.from_user.id)
        t = (await s.execute(select(LearnTopic).where(LearnTopic.code == code, LearnTopic.active))).scalar_one_or_none()
        if not st or not t:
            return await c.answer("Faqat rahbar uchun" if t else "Mavzu topilmadi", show_alert=True)
        if what == "del":
            await remove(s, t)
        elif not await restore(s, t):
            return await c.answer("Oldingi holat saqlanmagan", show_alert=True)
        await S.audit(s, st, "kontent", mavzu=code, amal="olindi" if what == "del" else "qaytarildi")
        await s.commit()
        txt, kb = await _card(s, code)
    await c.answer("Saytdan olindi" if what == "del" else "Oldingi holat qaytdi")
    await c.message.edit_text(txt, reply_markup=kb)


@router.message(Kon.on, ~F.text)
async def got_other(m: Message) -> None:
    await m.answer("Bu yerda .txt, .zip, .pdf yoki video olinadi. Tugatish: «tayyor».")


# ======================= bazaga yozish =======================
@router.callback_query(F.data.startswith("lkx:"))
async def cancel(c: CallbackQuery) -> None:
    _wait.pop(c.data.split(":")[1], None)
    await c.answer()
    await c.message.edit_reply_markup(reply_markup=None)
    await c.message.answer("Bekor qilindi, hech narsa o'zgarmadi.")


@router.callback_query(F.data.startswith("lko:"))
async def confirm(c: CallbackQuery, bot: Bot) -> None:
    _gc()
    key = c.data.split(":")[1]
    w = _wait.get(key)
    if not w or w["tg"] != c.from_user.id:
        return await c.answer("Eskirgan. Faylni qayta yuboring.", show_alert=True)
    _wait.pop(key)
    await c.answer("Yuklanmoqda…")
    await c.message.edit_reply_markup(reply_markup=None)
    p: LF.Pack = w["p"]
    ids, lost = {}, []
    for code, data in p.pdfs.items():                    # Telegram saqlaydi: ovozsiz yuborib, darhol o'chiramiz
        try:
            msg = await bot.send_document(c.from_user.id, BufferedInputFile(data, f"{code}.pdf"), disable_notification=True)
            ids[code] = msg.document.file_id
            await bot.delete_message(c.from_user.id, msg.message_id)
        except Exception:
            if code not in ids:
                lost.append(code)
    async with Session() as s:
        st = await _boss(s, c.from_user.id)
        if not st:
            return
        r = await save(s, p, ids)
        await S.audit(s, st, "kontent", mavzu=", ".join([t.code for t in p.good] + [t.code for t in p.tests.values() if not t.errors])[:300], savol=r["q"])
        await s.commit()
    await c.message.answer("✅ Yuklandi, saytda ko'rinadi.\n" + "\n".join(x for x in (
        f"Mavzu: {r['topics']}" if r["topics"] else "", f"Nazorat va imtihon: {r['tests']}" if r["tests"] else "", f"Savol: {r['q']}" if r["q"] else "", f"PDF: {r['pdf']}" if r["pdf"] else "",
        "Tartib yangilandi" if p.order else "", "Markaz ma'lumoti yangilandi" if p.site else "",
        f"⚠️ PDF yuborilmadi, qayta yuboring: {', '.join(lost)}" if lost else "") if x))


async def send_video(m: Message, arg: str) -> bool:
    """/start vm2-87 — saytdagi «Videoni ko'rish» tugmasi: video shu chatga keladi."""
    code = arg[1:]
    if not LF.CODE.match(code):
        return False
    async with Session() as s:
        t = (await s.execute(select(LearnTopic).where(LearnTopic.code == code, LearnTopic.active))).scalar_one_or_none()
    fid = (t.content or {}).get("tgv") if t else None
    if not fid:
        await m.answer("Bu mavzu videosi hali yuklanmagan.")
        return True
    cap = f"🎬 {escape(t.title)}"
    try:
        await m.answer_video(fid, caption=cap, protect_content=True)
    except Exception:                                    # hujjat qilib yuborilgan video
        await m.answer_document(fid, caption=cap, protect_content=True)
    return True


async def tell_boss(bot: Bot, names: list[str]) -> None:
    """Server yangilanganda saytga o'zi qo'yilgan mavzular haqida rahbarga bitta xabar."""
    txt = (f"📚 Saytga {len(names)} ta yangi mavzu yoki test qo'yildi:\n" + "\n".join("• " + escape(x) for x in names[:25])
           + (f"\n… yana {len(names) - 25} ta" if len(names) > 25 else "") + "\n\nKo'rish: /sayt. Yoqmasa: /kontent, keyin mavzu kodini yozing.")
    await _to_boss(bot, txt)


async def _to_boss(bot: Bot, txt: str) -> None:
    async with Session() as s:
        ids = list((await s.execute(select(Staff.tg_id).where(Staff.active, Staff.tg_id.is_not(None), Staff.current_role == "rahbar"))).scalars())
    for i in ids:
        try:
            await bot.send_message(i, txt)
        except Exception:
            pass


async def tell_note(bot: Bot, code: str, title: str, name: str, place: str, text: str) -> None:
    """Saytdagi mavzudan kelgan kamchilik yoki taklif."""
    await _to_boss(bot, f"💬 Saytdan fikr: <b>{escape(title)}</b> (<code>{code}</code>)\n" + (f"Joyi: {escape(place)}\n" if place else "")
                   + f"Kimdan: {escape(name or 'ismsiz')}\n\n{escape(text)}\n\nHammasini ko'rish: /kontent, keyin mavzu kodini yozing.")
