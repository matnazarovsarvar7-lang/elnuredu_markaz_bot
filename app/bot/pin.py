"""🔐 Pul amallari uchun 4 xonali PIN-kod (rahbar). Bir marta kiritilsa — 10 daqiqa amal qiladi."""
from __future__ import annotations

import hashlib
import time

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from app.db.models import Setting
from app.db.session import Session
from app import services as S

router = Router()
TTL = 600
PIN_FROM = 1_000_000          # shundan kichik summalar PINsiz (kundalik mayda amallar tez bo'lsin)
_ok: dict[int, float] = {}


def _h(pin: str, tg: int) -> str:
    return hashlib.sha256(f"elnur:{tg}:{pin}".encode()).hexdigest()


class Pn(StatesGroup):
    enter = State()
    new = State()


_bad: dict[int, list[float]] = {}
MAX_BAD, LOCK = 5, 900


async def pin_needed(tg: int, amount: int | None = None) -> bool:
    """Mini App uchun: PIN so'rash kerakmi (bot bilan bir xil qoida, bir xil 10 daqiqalik oyna)."""
    if amount is not None and amount < PIN_FROM:
        return False
    async with Session() as s:
        row = await s.get(Setting, f"pin_{tg}")
    return bool(row) and time.time() - _ok.get(tg, 0) >= TTL


async def check_pin(tg: int, pin: str) -> tuple[bool, str]:
    """PINni tekshiradi. 5 ta xato urinishdan keyin 15 daqiqaga bloklanadi (4 xonali PIN terib topilmasligi uchun)."""
    now = time.time()
    fails = [x for x in _bad.get(tg, []) if now - x < LOCK]
    if len(fails) >= MAX_BAD:
        return False, "PIN ko'p marta noto'g'ri kiritildi. 15 daqiqadan keyin urinib ko'ring."
    async with Session() as s:
        row = await s.get(Setting, f"pin_{tg}")
    if row and row.value.get("h") == _h((pin or "").strip(), tg):
        _bad.pop(tg, None)
        _ok[tg] = now
        return True, ""
    fails.append(now)
    _bad[tg] = fails
    return False, f"PIN noto'g'ri. Qolgan urinish: {MAX_BAD - len(fails)}"


async def need_pin(c: CallbackQuery, state: FSMContext, amount: int | None = None) -> bool:
    """True — PIN so'raldi (amal bajarilmasin). PIN o'rnatilmagan bo'lsa — to'xtatmaydi.
    amount berilsa va PIN_FROM dan kichik bo'lsa — PIN so'ralmaydi."""
    if amount is not None and amount < PIN_FROM:
        return False
    async with Session() as s:
        row = await s.get(Setting, f"pin_{c.from_user.id}")
    if not row:
        return False
    if time.time() - _ok.get(c.from_user.id, 0) < TTL:
        return False
    await state.set_state(Pn.enter)
    await c.answer("🔐 PIN-kod kerak", show_alert=False)
    await c.message.answer("🔐 Pul amali: 4 xonali PIN-kodingizni yozing. Keyin tugmani qayta bosing.")
    return True


@router.message(Pn.enter)
async def pin_enter(m: Message, state: FSMContext) -> None:
    async with Session() as s:
        row = await s.get(Setting, f"pin_{m.from_user.id}")
    await state.clear()
    try:
        await m.delete()
    except Exception:
        pass
    if row and row.value.get("h") == _h((m.text or "").strip(), m.from_user.id):
        _ok[m.from_user.id] = time.time()
        await m.answer("✅ PIN to'g'ri. Endi tugmani qayta bosing (10 daqiqa amal qiladi).")
    else:
        await m.answer("❌ PIN noto'g'ri.")


@router.callback_query(F.data == "set:pin")
async def pin_set_ask(c: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(Pn.new)
    await c.answer()
    await c.message.answer("🔐 Yangi 4 xonali PIN-kodni yozing (oylik berish, pul qaytarish, katta xarajat va kassa "
                           "qarorlarida so'raladi). Xabaringiz darhol o'chiriladi.")


@router.message(Pn.new)
async def pin_set(m: Message, state: FSMContext) -> None:
    pin = (m.text or "").strip()
    try:
        await m.delete()
    except Exception:
        pass
    if not (pin.isdigit() and len(pin) == 4):
        await m.answer("PIN 4 ta raqamdan iborat bo'lsin.")
        return
    await state.clear()
    async with Session() as s:
        who = await S.who_by_tg(s, m.from_user.id)
        row = await s.get(Setting, f"pin_{m.from_user.id}")
        if row:
            row.value = {"h": _h(pin, m.from_user.id)}
        else:
            s.add(Setting(key=f"pin_{m.from_user.id}", value={"h": _h(pin, m.from_user.id)}))
        await S.audit(s, who.staff, "pin")
        await s.commit()
    await m.answer("✅ PIN-kod o'rnatildi.")
