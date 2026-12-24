"""Mini App'dan chek/rasm yuklash (to'lov cheki, xarajat cheki).

POST /o/api/up — tanasi fayl baytlari, sarlavhalar: X-Init (Telegram initData), Content-Type (image/jpeg|png|webp, application/pdf),
ixtiyoriy X-Name (encodeURIComponent bilan) — PDF qabul qiluvchiga shu nom bilan boradi, bo'lmasa «chek.pdf».
Javob: {"ok": true, "token": "...", "name": "..."}.

Fayl botga yuboriladi (foydalanuvchining o'z chatiga, ovozsiz), Telegram file_id va file_unique_id olinadi,
xabar darhol o'chiriladi. Token 15 daqiqa amal qiladi, bir marta ishlatiladi va faqat yuklagan odamga tegishli.
Bot chekni botdagidek saqlaydi (file_unique_id — takroriy chekni aniqlash uchun).
"""
from __future__ import annotations

import re
import secrets
import time
from urllib.parse import unquote

from aiohttp import web
from aiogram.types import BufferedInputFile

from app import online_api as OA

MAX_BYTES = 8 * 1024 * 1024          # rasm (Mini App rasmlarni 1600 px ga kichraytirib yuboradi)
MAX_PDF = 20 * 1024 * 1024            # PDF (kitob sahifalari skaneri tez-tez 8 MB dan oshadi; Telegram 50 MB gacha qabul qiladi)
TTL = 900
RATE = (30, 600)                      # 10 daqiqada 30 ta (test so'rovi 6 tagacha fayl; xatodan keyin qayta urinish ham sig'sin)
_tokens: dict[str, dict] = {}
_hits: dict[int, list[float]] = {}


def _kind(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:4] == b"%PDF":
        return "pdf"
    return None


def _name(raw: str, kind: str) -> str:
    """Fayl nomi: yo'l va boshqaruv belgilarisiz, uzunligi cheklangan, kengaytmasi haqiqiy turga mos."""
    s = re.sub(r'[\x00-\x1f\x7f"<>|:*?]', "", unquote(raw or "")).replace("\\", "/").rsplit("/", 1)[-1]
    s = re.sub(r"\.(pdf|jpe?g|png|webp|heic)$", "", s.strip(), flags=re.I).strip(". ")[:80]
    return f"{s or 'chek'}.{kind}"


def _gc() -> None:
    now = time.time()
    for k in [k for k, v in _tokens.items() if v["exp"] < now]:
        _tokens.pop(k, None)


def take(tg: int, token: str) -> tuple[str, str] | None:
    """Tokenni bir marta ishlatadi: (file_id, unique_id) yoki None (yo'q / eskirgan / boshqa odamniki)."""
    _gc()
    v = _tokens.get(str(token))
    if not v or v["tg"] != tg:
        return None
    _tokens.pop(str(token), None)
    return v["fid"], v["uid"]


def give_back(tg: int, token: str, fid: str, uid: str) -> None:
    """Xato bo'lsa (masalan, boshqa o'quvchida ishlatilgan chek) — foydalanuvchi qayta urinishi uchun qaytaradi."""
    _tokens[token] = {"tg": tg, "fid": fid, "uid": uid, "exp": time.time() + TTL}


async def upload(req: web.Request) -> web.Response:
    from app.bot.notify import DOC
    from app.online_api import check_init
    user = check_init(req.headers.get("X-Init", ""), max_age=7 * 24 * 3600)
    tg = int((user or {}).get("id", 0))
    if not tg:
        return OA._err("Telegram orqali oching", 403)
    now = time.time()
    hits = [x for x in _hits.get(tg, []) if now - x < RATE[1]]
    if len(hits) >= RATE[0]:
        return OA._err("Juda ko'p yuklash. Bir necha daqiqadan keyin urinib ko'ring.", 429)
    if (req.content_length or 0) > MAX_PDF:
        return OA._err("Fayl 20 MB dan katta. PDF ni kichikroq qilib (yoki bir necha qismga bo'lib) yuboring.", 413)
    buf = bytearray()
    async for chunk in req.content.iter_chunked(64 * 1024):
        buf += chunk
        if len(buf) > MAX_PDF:
            return OA._err("Fayl 20 MB dan katta. PDF ni kichikroq qilib (yoki bir necha qismga bo'lib) yuboring.", 413)
    data = bytes(buf)
    kind = _kind(data)
    if kind and kind != "pdf" and len(data) > MAX_BYTES:
        return OA._err("Rasm 8 MB dan katta.", 413)
    if not data or not kind:
        return OA._err("Faqat rasm (JPG, PNG) yoki PDF fayl yuboring.", 415)
    hits.append(now)
    _hits[tg] = hits
    bot = req.app["bot"]
    name = _name(req.headers.get("X-Name", ""), kind)
    f = BufferedInputFile(data, filename=name)
    try:
        if kind == "pdf":
            m = await bot.send_document(tg, f, disable_notification=True)
            fid, uid = DOC + m.document.file_id, m.document.file_unique_id
        else:
            m = await bot.send_photo(tg, f, disable_notification=True)
            fid, uid = m.photo[-1].file_id, m.photo[-1].file_unique_id
    except Exception:
        return OA._err("Faylni qabul qilib bo'lmadi. Qayta urinib ko'ring.", 502)
    try:
        await bot.delete_message(tg, m.message_id)
    except Exception:
        pass
    _gc()
    token = secrets.token_urlsafe(18)
    _tokens[token] = {"tg": tg, "fid": fid, "uid": uid, "exp": now + TTL}
    return web.json_response({"ok": True, "token": token, "name": name})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/up", upload)
