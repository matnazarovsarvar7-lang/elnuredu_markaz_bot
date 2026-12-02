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
    kb = [[IB(text="🔁 Qayta ochish / muddatni uzaytirish", callback_data=f"tol:{tid}")]]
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
