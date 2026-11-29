"""Story rasmi (1080x1920): «Natija» va «O'sish yo'li». O'rin va qatnashchilar soni rasmda yo'q.

Havola imzoli va qisqa muddatli: token = HMAC(tg, natija, variant, yashirish, muddat).
"""
from __future__ import annotations

import hashlib
import hmac
import io
import time

from PIL import Image, ImageDraw

from app.config import settings
from app.logic import certificate as C

W, H = 1080, 1920
GOLD = (233, 162, 59)
CREAM = (246, 241, 231)
MIST = (169, 184, 204)
NAVY = (14, 42, 71)
NAVY2 = (24, 58, 94)
VARIANTS = ("result", "growth")
TTL = 600


def _sig(tg: int, z: int, v: str, hs: int, hn: int, exp: int) -> str:
    key = (settings.bot_token or "x").encode()
    return hmac.new(key, f"story:{tg}:{z}:{v}:{hs}:{hn}:{exp}".encode(), hashlib.sha256).hexdigest()[:24]


def sign(tg: int, z: int, v: str, hs: int, hn: int, now: float | None = None) -> dict:
    exp = int((now or time.time()) + TTL)
    return {"e": exp, "t": _sig(tg, z, v, hs, hn, exp)}


def verify(tg: int, z: int, v: str, hs: int, hn: int, e, t, now: float | None = None) -> bool:
    try:
        exp = int(e)
    except (TypeError, ValueError):
        return False
    if exp < (now or time.time()) or v not in VARIANTS:
        return False
    return hmac.compare_digest(_sig(tg, z, v, hs, hn, exp), str(t or ""))


def growth(totals: list[float]) -> dict | None:
    """Oxirgi natijalar (eski → yangi). Kamida ikkita bo'lishi kerak."""
    if len(totals) < 2:
        return None
    s = [round(float(x), 1) for x in totals[-6:]]
    return {"series": s, "delta": round(s[-1] - s[0], 1)}


def _num(x: float) -> str:
    return f"{x:.1f}".rstrip("0").rstrip(".")


def _center(d, cx, y, text, font, fill):
    bb = d.textbbox((0, 0), text, font=font)
    d.text((cx - (bb[2] - bb[0]) / 2 - bb[0], y), text, font=font, fill=fill)


def _fit(d, text, name, size, maxw, weight=None):
    while size > 28:
        f = C._font(name, size, weight)
        if d.textlength(text, font=f) <= maxw:
            return f
        size -= 4
    return C._font(name, 28, weight)


def _bg() -> Image.Image:
    im = Image.new("RGB", (W, H), NAVY)
    top = Image.new("RGB", (W, H), NAVY2)
    mask = Image.linear_gradient("L").resize((W, H)).point(lambda p: 255 - p)
    im.paste(top, (0, 0), mask.point(lambda p: int(p * 0.7)))
    d = ImageDraw.Draw(im)
    for r, a in ((520, 60), (400, 45), (280, 30)):
        d.ellipse([W - 120 - r, -160 - r // 3, W - 120 + r, -160 + r + r // 3], outline=(GOLD[0], GOLD[1], GOLD[2]), width=2)
    return im


def _bars(d, d_path: dict, y: int) -> None:
    names, fill, goal = d_path["names"], d_path["fill"], d_path["goal"]
    n = len(names)
    gap, x0 = 14, 90
    w = (W - 2 * x0 - gap * (n - 1)) / n
    for i, nm in enumerate(names):
        x = x0 + i * (w + gap)
        d.rounded_rectangle([x, y, x + w, y + 26], 13, fill=(255, 255, 255, 40) if False else (45, 78, 116))
        if fill[i] > 0:
            d.rounded_rectangle([x, y, x + max(26, w * fill[i]), y + 26], 13, fill=GOLD)
        col = GOLD if nm == goal else MIST
        _center(d, x + w / 2, y + 48, nm, C._font("Cinzel.ttf", 30, 700), col)


def render(kind: str, d: dict) -> bytes:
    """d: name, title, date, level, total|None (yashirin), path, growth, bot, url, tip."""
    im = _bg()
    dr = ImageDraw.Draw(im)
    cx = W // 2
    C._spaced(dr, cx, 120, "ELNUR EDU", C._font("Cinzel.ttf", 44, 700), GOLD, 10)
    name = C.uz(d["name"])
    _center(dr, cx, 230, name, _fit(dr, name, "Cormorant.ttf", 88, W - 160, 600), CREAM)
    sub = C.uz(f"{d['title']} · {d['date']}")
    _center(dr, cx, 345, sub, _fit(dr, sub, "Cormorant-Italic.ttf", 44, W - 160, 500), MIST)

    if kind == "result":
        cy, R = 760, 250
        for r, w_ in ((R + 36, 3), (R + 70, 2)):
            dr.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(*GOLD,), width=w_)
        dr.ellipse([cx - R, cy - R, cx + R, cy + R], fill=NAVY2, outline=GOLD, width=8)
        lv = d["level"] or "—"
        _center(dr, cx, cy - 150, lv, C._font("Cinzel.ttf", 230 if len(lv) < 3 else 170, 800), GOLD)
        _center(dr, cx, cy + 130, "DARAJA", C._font("Cinzel.ttf", 36, 700), MIST)
        if d["total"] is not None:
            _center(dr, cx, 1090, _num(d["total"]), C._font("Cinzel.ttf", 150, 700), CREAM)
            _center(dr, cx, 1270, "BALL", C._font("Cinzel.ttf", 40, 700), MIST)
        else:
            _center(dr, cx, 1110, C.uz("Natijam bor!"), C._font("Cormorant.ttf", 110, 600), CREAM)
        if d.get("path"):
            _center(dr, cx, 1360, "MAQSAD YO‘LI".replace("‘", "’") if False else "MAQSAD YO‘LI", C._font("Cinzel.ttf", 34, 700), GOLD)
            _bars(dr, d["path"], 1430)
    else:
        g = d["growth"]
        _center(dr, cx, 470, "O‘SISH YO‘LIM".replace("‘", "‘"), C._font("Cinzel.ttf", 46, 700), GOLD)
        s = g["series"]
        top, base, ch = 640, 1180, 540
        mx = max(max(s), 1.0)
        mn = 0.0
        n = len(s)
        gap, x0 = 26, 90
        bw = (W - 2 * x0 - gap * (n - 1)) / n
        for i, v in enumerate(s):
            h = max(24, ch * (v - mn) / (mx - mn))
            x = x0 + i * (bw + gap)
            last = i == n - 1
            dr.rounded_rectangle([x, base - h, x + bw, base], 18, fill=GOLD if last else (70, 104, 142))
            if d["total"] is not None:
                _center(dr, x + bw / 2, base - h - 62, _num(v), C._font("Cinzel.ttf", 38, 700), CREAM if last else MIST)
        dr.line([x0 - 10, base + 6, W - x0 + 10, base + 6], fill=(70, 104, 142), width=3)
        if d["total"] is not None:
            sign_ = "+" if g["delta"] >= 0 else "−"
            _center(dr, cx, 1250, f"{sign_}{_num(abs(g['delta']))}", C._font("Cinzel.ttf", 170, 800), GOLD if g["delta"] >= 0 else CREAM)
            _center(dr, cx, 1450, C.uz(f"ball · {n} ta imtihonda"), C._font("Cormorant.ttf", 52, 600), MIST)
        else:
            _center(dr, cx, 1270, C.uz("Natijalarim o‘smoqda"), C._font("Cormorant.ttf", 90, 600), CREAM)

    dr.line([90, 1590, W - 90, 1590], fill=(55, 90, 130), width=2)
    qs = 230
    C._qr(dr, 90, 1640, qs, d["url"])
    dr.text((90 + qs + 50, 1670), C.uz("Maqsadingni belgila,"), font=C._font("Cormorant.ttf", 62, 600), fill=CREAM)
    dr.text((90 + qs + 50, 1745), C.uz("yo‘lingni ko‘r."), font=C._font("Cormorant.ttf", 62, 600), fill=CREAM)
    dr.text((90 + qs + 50, 1830), f"@{d['bot']}" if d.get("bot") else "", font=C._font("Cinzel.ttf", 40, 700), fill=GOLD)
    out = io.BytesIO()
    im.save(out, "PNG", optimize=True)
    return out.getvalue()
