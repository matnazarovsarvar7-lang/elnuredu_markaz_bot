"""🌐 Onlayn test — xodim tugmalari: onlayn tasdiqlash, ochish (davomiylik + yopilish), holat, yopish."""
from __future__ import annotations

from datetime import datetime, time, timedelta

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message
from sqlalchemy import select

from app import test_online as TO
from app.bot import keyboards as K
from app.bot import tests_flow as TF
from app.db.models import Enrollment, Group, Student, Test, TestPaper
from app.db.session import Session

router = Router()
MINUTES = (15, 20, 30, 40, 60, 90)
CLOSES = {"h2": "2 soatdan keyin", "d0": "Bugun 23:00", "d1": "Ertaga 23:00", "d3": "3 kundan keyin 23:00",
          "d7": "7 kundan keyin 23:00"}


def open_kb(tid: int) -> IM:
    k = "d0" if TO.now().hour < 21 else "d1"                      # kech bo'lsa — ertaga 23:00 gacha
    return IM(inline_keyboard=[[IB(text=f"⚡ Tez ochish · 40 daq · {'bugun' if k == 'd0' else 'ertaga'} 23:00 gacha",
                                   callback_data=f"tod:{tid}:40:{k}")],
                               [IB(text="🌐 Vaqtni o'zim tanlayman", callback_data=f"tol:{tid}")]])


def close_time(key: str, at: datetime | None = None) -> datetime:
    at = at or TO.now()
    if key == "h2":
        return at + timedelta(hours=2)
    return datetime.combine(at.date() + timedelta(days=int(key[1:])), time(23, 0))


@router.callback_query(F.data.startswith("toa:"))
async def approve_online(c: CallbackQuery, bot: Bot) -> None:
    tid = int(c.data.split(":")[1])
    r = await TF.approve_test(bot, c.from_user.id, tid, c.message.chat.id, online=True)
    if r.get("err"):
        return await c.answer(r["err"], show_alert=True)
    await c.answer("Tasdiqlandi")
    await c.message.answer(f"✅ Test #{tid} tasdiqlandi (onlayn). Har bir o'quvchi uchun shaxsiy varaq tayyorlanmoqda...")


@router.callback_query(F.data.startswith("tol:"))
async def pick_minutes(c: CallbackQuery) -> None:
    tid = int(c.data.split(":")[1])
    await c.answer()
    await c.message.answer("⏱ Testga necha daqiqa beriladi? (boshlagandan keyin shu vaqt ichida topshiradi)",
                           reply_markup=IM(inline_keyboard=[[IB(text=f"{m} daq", callback_data=f"tom:{tid}:{m}")
                                                             for m in MINUTES[i:i + 3]] for i in (0, 3)]))


@router.callback_query(F.data.startswith("tom:"))
async def pick_close(c: CallbackQuery) -> None:
    _, tid, m = c.data.split(":")
    await c.answer()
    await c.message.edit_text(f"📅 Qachongacha ochiq tursin? ({m} daqiqa)",
                              reply_markup=IM(inline_keyboard=[[IB(text=v, callback_data=f"tod:{tid}:{m}:{k}")]
                                                               for k, v in CLOSES.items()]))


@router.callback_query(F.data.startswith("tod:"))
async def do_open(c: CallbackQuery, bot: Bot) -> None:
    _, tid, m, key = c.data.split(":")
    close = close_time(key)
    r = await TO.open_online(bot, c.from_user.id, int(tid), int(m), close)
    if r.get("err"):
        return await c.answer(r["err"], show_alert=True)
    await c.answer("Ochildi")
    await c.message.edit_text(f"🌐 Test #{tid} onlayn ochildi: {m} daqiqa · {close:%d.%m %H:%M} gacha.\n"
                              f"Xabar yuborildi: {r['sent']} ta (ota-ona/o'quvchi).\n"
                              + (f"⚠️ <b>Xabar BORMAGAN</b> (botga ulanmagan): {', '.join(r['unreached'][:25])}. "
                                 "Ota-onasiga botni /start qilib, «🌐 Onlayn test» tugmasini bosishni ayting.\n" if r.get("unreached") else "")
                              + f"Kirgan o'quvchining vaqti tugasa "
                              "saqlangan javoblari bilan avtomatik topshiriladi; muddatgacha kirmaganlarga natija 0 ball qo'yiladi.",
                              reply_markup=IM(inline_keyboard=[[IB(text="📊 Onlayn holat", callback_data=f"tov:{tid}")]]))


async def status_text(tid: int) -> tuple[str, IM] | None:
    async with Session() as s:
        t = await s.get(Test, tid)
        if not t:
            return None
        pr = await TO.progress(s, t)
        g = await s.get(Group, t.group_id)
        names = {"new": [], "going": [], "done": [], "missed": []}
        at = TO.now()
        for p in (await s.execute(select(TestPaper).where(TestPaper.test_id == tid))).scalars():
            e = await s.get(Enrollment, p.enrollment_id)
            stu = await s.get(Student, e.student_id)
            names[TO.state_of(t, p, at) if TO.cfg(t) else "new"].append(
                stu.full_name + ("" if await TO.reachable(s, stu.id) else " 📵"))
    if not pr["configured"]:
        return f"🌐 Test #{tid} hali onlayn ochilmagan.", open_kb(tid)
    head = (f"🌐 <b>Onlayn test #{tid}</b> · {g.name} · {t.topic[:40]}\n"
            f"{'🟢 ochiq' if pr['open'] else '🔴 yopilgan'} · {pr['minutes']} daq · {datetime.fromisoformat(pr['close']):%d.%m %H:%M} gacha\n"
            f"✅ topshirdi {pr['done']} · ⏳ yechyapti {pr['going']} · 🕓 boshlamagan {pr['new']} · ❌ o'tkazib yubordi {pr['missed']}")
    for k, lab in (("new", "Boshlamagan"), ("missed", "O'tkazib yuborgan"), ("going", "Yechyapti")):
        if names[k]:
            head += f"\n\n{lab}: " + ", ".join(names[k][:20]) + (f" va yana {len(names[k]) - 20}" if len(names[k]) > 20 else "")
    kb = []
    if pr["done"]:
        kb.append([IB(text="📊 Natijalar va sarflangan vaqt", callback_data=f"tor:{tid}")])
    kb.append([IB(text="🔁 Qayta ochish / muddatni uzaytirish", callback_data=f"tol:{tid}")])
    if pr["open"]:
        kb.append([IB(text="🔒 Hozir yopish", callback_data=f"toc:{tid}")])
    kb.append([IB(text="🔄 Yangilash", callback_data=f"tov:{tid}")])
    return head, IM(inline_keyboard=kb)


@router.callback_query(F.data.startswith("tov:"))
async def status(c: CallbackQuery) -> None:
    r = await status_text(int(c.data.split(":")[1]))
    await c.answer()
    if r:
        try:
            await c.message.edit_text(r[0], reply_markup=r[1])
        except Exception:
            await c.message.answer(r[0], reply_markup=r[1])


# ---------------- natijalar va sarflangan vaqt ----------------
def _pct(x: float | None) -> str:
    return "—" if x is None else (f"{x:.1f}".rstrip("0").rstrip(".") + "%")


async def _can_view(s, tg: int, t: Test) -> bool:
    return bool(t and await TF._can_review(s, await TF._staff(s, tg), t))


async def results_pages(tid: int, tg: int) -> tuple[list[str], IM] | str:
    """Onlayn test natijalari: o'rin, ism, to'g'ri/jami, %, sarflangan vaqt. Matn Telegram chegarasidan oshsa, bo'laklarga bo'linadi."""
    async with Session() as s:
        t = await s.get(Test, tid)
        if not await _can_view(s, tg, t):
            return "Huquq yo'q."
        if not TO.cfg(t):
            return "Test onlayn ochilmagan."
        g = await s.get(Group, t.group_id)
        R = await TO.results(s, t)
    sm, rows = R["sum"], R["rows"]
    head = [f"📊 <b>Onlayn test #{tid} natijalari</b> · {g.name}", f"{t.topic[:50]}",
            f"Ajratilgan vaqt: {sm['minutes']} daq · topshirdi {sm['done']}/{sm['total']}"]
    if sm["done"]:
        head.append(f"O'rtacha natija: <b>{_pct(sm['avg'])}</b> · o'rtacha vaqt: <b>{TO.fmt_dur(sm['avg_secs'])}</b>")
        if sm["fast"]:
            head.append(f"⚡ Eng tez: {sm['fast']} ({TO.fmt_dur(sm['min_secs'])}) · 🐢 Eng sekin: {sm['slow']} ({TO.fmt_dur(sm['max_secs'])})")
        if sm["auto"]:
            head.append(f"⏰ Vaqti tugab avtomatik topshirilgan: {sm['auto']} ta")
    lines, k = [], 0
    for r in rows:
        if r["state"] == "done":
            k += 1
            lines.append(f"{k}. {r['name']} — <b>{r['correct']}/{r['n']}</b> · {_pct(r['pct'])} · ⏱ {r['dur']}"
                         + (" ⏰" if r["auto"] else "") + (f" · ↗{r['leaves']}" if r["leaves"] else ""))
    rest = [f"• {r['name']} — " + {"missed": "kirmadi (0)", "going": "yechyapti", "new": "boshlamagan"}.get(r["state"], r["state"])
            for r in rows if r["state"] != "done"]
    if rest:
        lines.append("\n<b>Topshirmaganlar:</b>")
        lines += rest
    lines.append("\n⏱ vaqt — boshlagandan topshirguncha · ⏰ vaqt tugab avtomatik topshirilgan · ↗ ilovadan chiqishlar soni")
    pages, cur = [], "\n".join(head) + "\n"
    for ln in lines:
        if len(cur) + len(ln) + 1 > 3800:
            pages.append(cur)
            cur = ""
        cur += "\n" + ln
    pages.append(cur)
    kb = IM(inline_keyboard=[[IB(text="📥 Excel", callback_data=f"tox:{tid}"), IB(text="🔄 Yangilash", callback_data=f"tor:{tid}")],
                             [IB(text="⬅️ Holatga qaytish", callback_data=f"tov:{tid}")]])
    return pages, kb


@router.callback_query(F.data.startswith("tor:"))
async def results_view(c: CallbackQuery) -> None:
    tid = int(c.data.split(":")[1])
    r = await results_pages(tid, c.from_user.id)
    if isinstance(r, str):
        return await c.answer(r, show_alert=True)
    pages, kb = r
    await c.answer()
    try:
        await c.message.edit_text(pages[0], reply_markup=kb if len(pages) == 1 else None)
    except Exception:
        await c.message.answer(pages[0], reply_markup=kb if len(pages) == 1 else None)
    for i, pg in enumerate(pages[1:], 2):
        await c.message.answer(pg, reply_markup=kb if i == len(pages) else None)


def results_xlsx(t_topic: str, group: str, rows: list[dict], minutes) -> bytes:
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Natijalar"
    ws.append(["O'rin", "O'quvchi", "Holat", "To'g'ri", "Savollar", "Foiz (%)", "Vaqt (daqiqa)", "Vaqt", "Boshladi", "Topshirdi",
               "Avtomatik (vaqt tugadi)", "Ilovadan chiqish"])
    names = {"done": "Topshirdi", "missed": "Kirmadi (0)", "going": "Yechyapti", "new": "Boshlamagan"}
    k = 0
    for r in rows:
        place = ""
        if r["state"] == "done":
            k += 1
            place = k
        ws.append([place, r["name"], names.get(r["state"], r["state"]), r["correct"], r["n"], r["pct"],
                   round(r["secs"] / 60, 2) if r["secs"] is not None else None, r["dur"] if r["secs"] is not None else "",
                   r["start"] or "", r["end"] or "", "ha" if r["auto"] else "", r["leaves"] or ""])
    ws.insert_rows(1)
    ws["A1"] = f"{group} · {t_topic} · ajratilgan vaqt: {minutes} daq"
    ws["A1"].font = Font(bold=True)
    for c in ws[2]:
        c.font = Font(bold=True)
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(42, max(10, max(len(str(c.value or "")) for c in col[1:]) + 2))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@router.callback_query(F.data.startswith("tox:"))
async def results_excel(c: CallbackQuery, bot: Bot) -> None:
    from aiogram.types import BufferedInputFile
    tid = int(c.data.split(":")[1])
    async with Session() as s:
        t = await s.get(Test, tid)
        if not await _can_view(s, c.from_user.id, t):
            return await c.answer("Huquq yo'q.", show_alert=True)
        if not TO.cfg(t):
            return await c.answer("Test onlayn ochilmagan.", show_alert=True)
        g = await s.get(Group, t.group_id)
        R = await TO.results(s, t)
    await c.answer("Tayyorlanmoqda…")
    data = results_xlsx(t.topic, g.name, R["rows"], R["sum"]["minutes"])
    await bot.send_document(c.from_user.id, BufferedInputFile(data, filename=f"onlayn-test-{tid}-natijalar.xlsx"),
                            caption=f"📊 Onlayn test #{tid} · {g.name} — natijalar va sarflangan vaqt")


@router.callback_query(F.data.startswith("toc:"))
async def close(c: CallbackQuery, bot: Bot) -> None:
    tid = int(c.data.split(":")[1])
    r = await TO.close_now(bot, c.from_user.id, tid)
    if r.get("err"):
        return await c.answer(r["err"], show_alert=True)
    await c.answer("Yopildi")
    await c.message.answer(f"🔒 Test #{tid} yopildi. Boshlaganlar saqlangan javoblari bilan yakunlandi.")


@router.message(F.text == K.B_OTEST)
async def my_online_tests(m: Message) -> None:
    """Ota-ona / o'quvchi: ochiq onlayn testlar ro'yxati — har biriga to'g'ridan-to'g'ri «Boshlash» tugmasi."""
    from aiogram.types import WebAppInfo
    from app.family_api import family_url
    async with Session() as s:
        items = await TO.my_tests(s, m.from_user.id)
    base = family_url()
    if not items:
        who_ok = False
        async with Session() as s:
            who_ok = bool(await TO._allowed_sids(s, m.from_user.id))
        await m.answer("Hozircha ochiq onlayn test yo'q. Ustoz test ochsa, bu yerga xabar keladi." if who_ok else
                       "Bu bo'lim ota-ona va o'quvchilar uchun. Farzandingiz biriktirilmagan bo'lsa, admin bilan bog'laning.")
        return
    todo = [x for x in items if x["state"] in ("new", "going")]
    lines = ["🌐 <b>Onlayn testlar</b>"]
    kb = []
    for x in items[:10]:
        st = {"new": "🕓 boshlanmagan", "going": "⏳ davom etyapti", "done": f"✅ {x.get('correct')}/{x['n']}",
              "missed": "⛔ 0 ball (muddati o'tgan)"}[x["state"]]
        lines.append(f"\n{x['name']} · {x['group']}\n<b>{x['topic'][:50]}</b> — {st}\n⏱ {x['minutes']} daq · 📅 {x['close']} gacha")
    for x in todo[:8]:
        if base:
            kb.append([IB(text=f"▶️ {x['name'].split()[0]}: {x['topic'][:28]}", web_app=WebAppInfo(url=f"{base}?tab=test"))])
    if not base:
        lines.append("\n⚠️ Ilova havolasi sozlanmagan — adminga ayting.")
    elif not todo:
        kb.append([IB(text="📖 Natijalar", web_app=WebAppInfo(url=f"{base}?tab=test"))])
    await m.answer("\n".join(lines), reply_markup=IM(inline_keyboard=kb) if kb else None)
