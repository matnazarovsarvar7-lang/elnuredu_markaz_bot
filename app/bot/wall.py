"""🏆 Yutuqlar devori: tasdiqlangan barcha yutuqlar (milliy sertifikat darajalari, OTM, prezident/ixtisoslashtirilgan
maktab, litsey, olimpiada) — chiroyli rasm + tur bo'yicha to'liq ro'yxat. Hamma xodimga ko'rinadi."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message

from app import services as S
from app.bot import keyboards as K
from app.bot.achieve import KINDS, academic_year, today
from app.db.session import Session
from app.logic import achv_card as C

router = Router()
STAFF = ("rahbar", "admin", "moliya", "oqituvchi", "yordamchi")
ICON = {"sertifikat": "🎓", "otm": "🏛", "maktab": "🏫", "litsey": "🎖", "olimpiada": "🥇"}


async def _years(s) -> list[str]:
    return sorted({w["year"] for w in await S.achievement_wins(s)}, reverse=True)


def _kb(years: list[str], cur: str, wins: list[dict]) -> IM:
    rows = [[IB(text=("• " if y == cur else "") + y, callback_data=f"aw:y:{y}") for y in years[:3]]
            + [IB(text=("• " if cur == "all" else "") + "Hammasi", callback_data="aw:y:all")]]
    kinds = [k for k in KINDS if any(w["kind"] == k for w in wins)]
    rows += [[IB(text=f"{ICON[k]} {C.KIND_NAME[k]} ro'yxati ({sum(1 for w in wins if w['kind'] == k)})",
                 callback_data=f"aw:k:{k}:{cur}")] for k in kinds]
    return IM(inline_keyboard=rows)


async def _send(msg: Message, cur: str | None, edit: bool = False) -> None:
    async with Session() as s:
        years = await _years(s)
        cur = cur or (academic_year(today()) if academic_year(today()) in years else (years[0] if years else "all"))
        wins = await S.achievement_wins(s, None if cur == "all" else cur)
    if not wins:
        await msg.answer("🏆 Hali tasdiqlangan yutuq yo'q.\nNatija kelgach «🎓 Natijalar» orqali sertifikat yuklang yoki "
                         "«🥇 Yutuq kiritish» dan foydalaning — rahbar tasdiqlagach shu yerda chiqadi.")
        return
    label = "barcha yillar" if cur == "all" else f"{cur} o'quv yili"
    png = C.render(label, f"{today():%d.%m.%Y}", [C.Win(w["name"], w["group"], w["kind"], w["word"], w["detail"]) for w in wins])
    cap = f"🏆 <b>Yutuqlar devori</b> — {label}: <b>{len(wins)}</b> ta yutuq"
    await msg.answer_photo(BufferedInputFile(png, "yutuqlar.png"), caption=cap, reply_markup=_kb(years, cur, wins))


async def _is_staff(tg: int) -> bool:
    async with Session() as s:
        who = await S.who_by_tg(s, tg)
    return bool(who.staff and who.staff.current_role in STAFF)


@router.message(F.text == K.B_WALL)
async def wall(m: Message) -> None:
    if await _is_staff(m.from_user.id):
        await _send(m, None)


@router.callback_query(F.data.startswith("aw:y:"))
async def wall_year(c: CallbackQuery) -> None:
    if not await _is_staff(c.from_user.id):
        return await c.answer("Ruxsat yo'q.", show_alert=True)
    await c.answer()
    await _send(c.message, c.data.split(":")[2])


@router.callback_query(F.data.startswith("aw:k:"))
async def wall_kind(c: CallbackQuery) -> None:
    if not await _is_staff(c.from_user.id):
        return await c.answer("Ruxsat yo'q.", show_alert=True)
    _, _, kind, cur = c.data.split(":")
    async with Session() as s:
        wins = [w for w in await S.achievement_wins(s, None if cur == "all" else cur) if w["kind"] == kind]
    await c.answer()
    wins.sort(key=lambda w: (C.LEVEL_ORDER.index(w["word"]) if w["word"] in C.LEVEL_ORDER else 9, w["name"]))
    lines = [f"{ICON[kind]} <b>{C.KIND_NAME[kind]}</b> — {len(wins)} ta"]
    for i, w in enumerate(wins, 1):
        det = f" — {w['detail']}" if w["detail"] else ""
        lines.append(f"{i}. {w['name']} · <b>{w['word']}</b>{det} <i>({w['group']})</i>" if w["group"] else
                     f"{i}. {w['name']} · <b>{w['word']}</b>{det}")
    text = "\n".join(lines)
    for i in range(0, len(text), 3800):
        await c.message.answer(text[i:i + 3800])
