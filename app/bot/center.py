"""Rahbar sozlamalari: «Markaz haqida» (manzil, aloqa, kurslar, ustozlar) va «Faol fanlar».

Ma'lumot Setting `site:info` da: bot (/aloqa), kabinet va sayt shuni ko'rsatadi. Bo'sh bo'lim hech qayerda chiqmaydi.
mrk:menu | mrk:f:<maydon> | mrk:add:<kurs|ustoz> | mrk:del:<kurs|ustoz>:<n> | mrk:see
fnl:menu | fnl:<n> — Maqsad ekranidagi fanlar (Setting `subjects_active`)
"""
from __future__ import annotations

import copy
from html import escape

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message

from app import services as S
from app.bot import keyboards as K
from app.db.models import Setting
from app.db.session import Session
from app.logic import goal as G

router = Router(name="center")
FIELDS = {"haqida": ("Markaz haqida", "2–4 gap bilan markazni tanishtiring."), "manzil": ("Manzil", "Masalan: Urganch shahri, … ko'chasi, …-uy."),
          "vaqt": ("Ish vaqti", "Masalan: Dushanba–shanba, 08:00–19:00."), "telefon": ("Telefon", "Bir nechta bo'lsa, vergul bilan."),
          "telegram": ("Telegram", "Kanal yoki admin manzili, masalan: @elnuredu."), "xarita": ("Xarita havolasi", "https:// bilan boshlanadigan havola.")}
LISTS = {"kurs": ("Kurs", ("nomi", "kimga", "kunlar", "narx"), "Har biri yangi qatorda:\n1) kurs nomi\n2) kimlar uchun\n3) kunlari va vaqti\n4) narxi\n\n"
                  "Faqat birinchi qator shart. Bo'sh qoldiriladigan qatorga «-» yozing."),
         "ustoz": ("Ustoz", ("ism", "fan", "matn"), "Har biri yangi qatorda:\n1) ism-familiya\n2) fani\n3) tajribasi yoki yutug'i\n\n"
                   "Faqat birinchi qator shart. Ustozning roziligini oling.")}


class Mk(StatesGroup):
    field = State()
    item = State()


async def _boss(tg: int) -> bool:
    async with Session() as s:
        who = await S.who_by_tg(s, tg)
    return bool(who.staff and who.staff.current_role == "rahbar")


async def _site(s) -> dict:
    row = await s.get(Setting, "site:info")
    return copy.deepcopy(row.value or {}) if row else {}


async def _save(s, tg: int, site: dict, what: str) -> None:
    row = await s.get(Setting, "site:info")
    if row:
        row.value = site
    else:
        s.add(Setting(key="site:info", value=site))
    await S.audit(s, (await S.who_by_tg(s, tg)).staff, "markaz_haqida", what=what)
    await s.commit()


async def _menu(m: Message, edit: bool = False) -> None:
    async with Session() as s:
        site = await _site(s)
    M = site.get("markaz") or {}
    b = [IB(text=f"{'✅' if M.get(k) else '▫️'} {t}", callback_data=f"mrk:f:{k}") for k, (t, _) in FIELDS.items()]
    kb = [b[i:i + 2] for i in range(0, len(b), 2)]
    for k, (t, keys, _) in LISTS.items():
        kb += [[IB(text=f"🗑 {t}: {x[keys[0]][:40]}", callback_data=f"mrk:del:{k}:{i}")] for i, x in enumerate((site.get(k) or [])[:20])]
        kb.append([IB(text=f"➕ {t} qo'shish", callback_data=f"mrk:add:{k}")])
    kb.append([IB(text="👁 Qanday ko'rinadi", callback_data="mrk:see")])
    text = ("🏫 <b>Markaz haqida</b>\nBu ma'lumot botda (/aloqa), kabinetda va saytda ko'rinadi. ✅ — to'ldirilgan, "
            "▫️ — bo'sh, bo'shi hech kimga ko'rinmaydi.")
    await (m.edit_text if edit else m.answer)(text, reply_markup=IM(inline_keyboard=kb))


@router.callback_query(F.data.startswith("mrk:"))
async def center(c: CallbackQuery, state: FSMContext) -> None:
    if not await _boss(c.from_user.id):
        return await c.answer("Faqat rahbar.", show_alert=True)
    p = c.data.split(":")
    await c.answer()
    await state.clear()
    if p[1] == "f" and p[2] in FIELDS:
        async with Session() as s:
            cur = ((await _site(s)).get("markaz") or {}).get(p[2])
        await state.set_state(Mk.field)
        await state.update_data(mk=p[2])
        t, hint = FIELDS[p[2]]
        return await c.message.answer(f"✍️ <b>{t}</b>\n{hint}" + (f"\n\nHozir: {escape(cur)}\nO'chirish uchun «-» yozing." if cur else ""))
    if p[1] == "add" and p[2] in LISTS:
        await state.set_state(Mk.item)
        await state.update_data(mk=p[2])
        return await c.message.answer(f"➕ <b>{LISTS[p[2]][0]}</b>\n{LISTS[p[2]][2]}")
    if p[1] == "del" and p[2] in LISTS:
        async with Session() as s:
            site = await _site(s)
            lst = site.get(p[2]) or []
            if int(p[3]) < len(lst):
                x = lst.pop(int(p[3]))
                site[p[2]] = lst
                await _save(s, c.from_user.id, site, f"o'chirildi: {x[LISTS[p[2]][1][0]]}")
        return await _menu(c.message, True)
    if p[1] == "see":
        from app.bot.guest import _info
        return await _info(c.message)
    await _menu(c.message)


@router.message(Mk.field, F.text, ~F.text.startswith("/"), ~F.text.in_(K.menu_texts()))
async def got_field(m: Message, state: FSMContext) -> None:
    k, v = (await state.get_data())["mk"], m.text.strip()
    if k == "xarita" and v != "-" and not (v.startswith("https://") and " " not in v):
        return await m.answer("Havola https:// bilan boshlansin. Google yoki Yandex xaritadan «Ulashish» orqali oling.")
    if len(v) > 600:
        return await m.answer(f"600 belgidan oshmasin (hozir {len(v)}).")
    await state.clear()
    async with Session() as s:
        site = await _site(s)
        M = site.setdefault("markaz", {})
        if v == "-":
            M.pop(k, None)
        else:
            M[k] = v
        await _save(s, m.from_user.id, site, k)
    await m.answer("✅ Saqlandi.")
    await _menu(m)


@router.message(Mk.item, F.text, ~F.text.startswith("/"), ~F.text.in_(K.menu_texts()))
async def got_item(m: Message, state: FSMContext) -> None:
    k = (await state.get_data())["mk"]
    keys = LISTS[k][1]
    rows = [x.strip() for x in m.text.strip().split("\n") if x.strip()]
    rows = rows[:len(keys) - 1] + ([" ".join(rows[len(keys) - 1:])] if len(rows) >= len(keys) else [])
    item = {a: b[:600] for a, b in zip(keys, rows) if b != "-"}
    if keys[0] not in item:
        return await m.answer("Birinchi qatorda nomi bo'lsin.")
    await state.clear()
    async with Session() as s:
        site = await _site(s)
        lst = site.setdefault(k, [])
        if len(lst) >= 20:
            return await m.answer("20 tadan ko'p bo'lmaydi. Avval keraksizini o'chiring.")
        lst.append(item)
        await _save(s, m.from_user.id, site, f"qo'shildi: {item[keys[0]]}")
    await m.answer("✅ Qo'shildi.")
    await _menu(m)


# ---------- faol fanlar ----------
def _subj_kb(on: list[str]) -> IM:
    return IM(inline_keyboard=[[IB(text=f"{'✅' if x in on else '▫️'} {x}", callback_data=f"fnl:{i}")] for i, x in enumerate(G.ALL_SUBJECTS)])


@router.callback_query(F.data.startswith("fnl:"))
async def subjects(c: CallbackQuery) -> None:
    if not await _boss(c.from_user.id):
        return await c.answer("Faqat rahbar.", show_alert=True)
    v = c.data.split(":")[1]
    async with Session() as s:
        row = await s.get(Setting, "subjects_active")
        on = G.active_subjects(row.value if row else None)
        if v == "menu":
            await c.answer()
            return await c.message.answer("🎯 <b>Faol fanlar</b>\nKabinetdagi «Maqsad» ekranida shu fanlar chiqadi. Faqat imtihoni yoki darsi bor fanni yoqing.",
                                          reply_markup=_subj_kb(on))
        x = G.ALL_SUBJECTS[int(v)]
        on = [y for y in G.ALL_SUBJECTS if (y in on) != (y == x)]
        if not on:
            return await c.answer("Kamida bitta fan yoqilgan bo'lsin.", show_alert=True)
        if row:
            row.value = {"list": on}
        else:
            s.add(Setting(key="subjects_active", value={"list": on}))
        await S.audit(s, (await S.who_by_tg(s, c.from_user.id)).staff, "faol_fanlar", list=on)
        await s.commit()
    await c.answer("Saqlandi")
    await c.message.edit_reply_markup(reply_markup=_subj_kb(on))
