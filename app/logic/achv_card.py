"""«Yutuqlar devori» kartasi — tasdiqlangan yutuqlar (sertifikat, OTM, maktab, litsey, olimpiada) bitta chiroyli rasmda.

Brend ranglari rating_card bilan bir xil. Har yutuq «bir so'z» bilan: A+, Grant, Prezident, Litsey, Respublika.
"""
from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image, ImageDraw

from app.logic.rating_card import (BRONZE, CREAM, GOLD, GREEN, INK, LINE, MUTED, NAVY, NAVY2, S, SILVER, W, WHITE,
                                   _f, _fit, _logo)

KIND_NAME = {"sertifikat": "Sertifikat", "otm": "OTM", "maktab": "Maktab", "litsey": "Litsey", "olimpiada": "Olimpiada"}
KIND_COLOR = {"sertifikat": GOLD, "otm": GREEN, "maktab": NAVY2, "litsey": (120, 90, 170), "olimpiada": (200, 80, 80)}
LEVEL_ORDER = ["A+", "A", "B+", "B", "C+", "C"]
MAX_ROWS = 16


@dataclass
class Win:
    name: str
    group: str
    kind: str
    word: str            # bir so'zli natija
    detail: str = ""


def word_of(kind: str, level: str | None, detail: str | None) -> str:
    """Natija — bir so'z: sertifikat darajasi, Grant/Kontrakt, Prezident/Ixtisos, Litsey, Viloyat/Respublika."""
    if kind == "sertifikat":
        return level or "Sertifikat"
    if kind == "otm":
        return {"grant": "Grant", "kontrakt": "Kontrakt"}.get(level or "", "OTM")
    if kind == "maktab":
        d = (detail or "").lower()
        return "Prezident" if "prezident" in d else "Al-Xorazmiy" if "xorazm" in d else "Ixtisos"
    if kind == "litsey":
        return "Litsey"
    return {"viloyat": "Viloyat", "respublika": "Respublika"}.get(level or "", "Olimpiada")


def _rank(w: Win) -> tuple:
    order = list(KIND_NAME)
    lv = LEVEL_ORDER.index(w.word) if w.kind == "sertifikat" and w.word in LEVEL_ORDER else 9
    return (order.index(w.kind), lv, w.name)


def render(year_txt: str, date_txt: str, wins: list[Win]) -> bytes:
    wins = sorted(wins, key=_rank)
    counts = {k: sum(1 for w in wins if w.kind == k) for k in KIND_NAME}
    shown = wins[:MAX_ROWS]
    n_lv = sum(1 for lv in LEVEL_ORDER if any(w.kind == "sertifikat" and w.word == lv for w in wins))
    H = (118 + 22 + 2 * 78 + 30 + (30 + n_lv * 26 + 12 if n_lv else 0) + 34 + len(shown) * 34 + 20
         + (24 if len(wins) > MAX_ROWS else 0) + 16) * S
    im = Image.new("RGB", (W, H), CREAM)
    d = ImageDraw.Draw(im)
    h = 118 * S
    d.rectangle([0, 0, W, h], fill=NAVY)
    d.rectangle([0, h - 5 * S, W, h], fill=GOLD)
    _logo(d, 52 * S, 58 * S, 30 * S)
    d.text((100 * S, 26 * S), "YUTUQLAR DEVORI", font=_f(24, True), fill=WHITE)
    d.text((100 * S, 66 * S), year_txt, font=_f(15, True), fill=GOLD)
    d.text((100 * S, 88 * S), "Tasdiqlangan natijalar", font=_f(11), fill=(190, 204, 220))
    d.text((W - 24 * S - d.textlength(date_txt, font=_f(11)), 30 * S), date_txt, font=_f(11), fill=(190, 204, 220))
    d.text((W - 24 * S - d.textlength("ELNUR EDU", font=_f(12, True)), 48 * S), "ELNUR EDU", font=_f(12, True), fill=WHITE)
    y = h + 22 * S
    # jami + turlar: 2 qator × 3 plitka
    tiles = [("JAMI", len(wins), NAVY)] + [(KIND_NAME[k].upper(), counts[k], KIND_COLOR[k]) for k in KIND_NAME]
    tw, gap = (W - 48 * S - 2 * 12 * S) // 3, 12 * S
    for i, (lab, n, col) in enumerate(tiles):
        x = 24 * S + (i % 3) * (tw + gap)
        yy = y + (i // 3) * 78 * S
        d.rounded_rectangle([x, yy, x + tw, yy + 66 * S], radius=14 * S, fill=WHITE, outline=LINE, width=S)
        d.rectangle([x + 14 * S, yy + 12 * S, x + 20 * S, yy + 54 * S], fill=col)
        d.text((x + 32 * S, yy + 6 * S), str(n), font=_f(34, True), fill=INK)
        d.text((x + 32 * S, yy + 46 * S), lab, font=_f(10, True), fill=MUTED)
    y += 2 * 78 * S + 8 * S
    if n_lv:                                                                    # sertifikat darajalari
        d.text((24 * S, y), "SERTIFIKAT DARAJALARI", font=_f(11, True), fill=MUTED)
        y += 24 * S
        mx = max(sum(1 for w in wins if w.kind == "sertifikat" and w.word == lv) for lv in LEVEL_ORDER) or 1
        for lv in LEVEL_ORDER:
            n = sum(1 for w in wins if w.kind == "sertifikat" and w.word == lv)
            if not n:
                continue
            d.text((24 * S, y + 2 * S), lv, font=_f(14, True), fill=INK)
            bw = int((W - 140 * S) * n / mx)
            d.rounded_rectangle([70 * S, y + 3 * S, 70 * S + max(bw, 14 * S), y + 19 * S], radius=8 * S, fill=GOLD)
            d.text((70 * S + max(bw, 14 * S) + 8 * S, y + 2 * S), str(n), font=_f(14, True), fill=INK)
            y += 26 * S
        y += 12 * S
    d.text((24 * S, y), "O'QUVCHILAR", font=_f(11, True), fill=MUTED)
    y += 22 * S
    for w in shown:
        d.rounded_rectangle([24 * S, y, W - 24 * S, y + 30 * S], radius=10 * S, fill=WHITE, outline=LINE, width=S)
        d.ellipse([34 * S, y + 11 * S, 42 * S, y + 19 * S], fill=KIND_COLOR[w.kind])
        d.text((52 * S, y + 7 * S), _fit(d, w.name, _f(13, True), 250 * S), font=_f(13, True), fill=INK)
        wf = _f(12, True)
        tw_ = d.textlength(w.word, font=wf)
        d.rounded_rectangle([W - 34 * S - tw_ - 16 * S, y + 4 * S, W - 34 * S, y + 26 * S], radius=11 * S, fill=KIND_COLOR[w.kind])
        d.text((W - 34 * S - tw_ - 8 * S, y + 8 * S), w.word, font=wf, fill=WHITE)
        y += 34 * S
    if len(wins) > MAX_ROWS:
        d.text((24 * S, y), f"… va yana {len(wins) - MAX_ROWS} ta yutuq (to'liq ro'yxat — pastdagi tugmalarda)", font=_f(10), fill=MUTED)
        y += 24 * S
    d.rectangle([0, H - 30 * S, W, H], fill=NAVY)
    t = "ELNUR EDU · Biz bilan o'qigan — yutuqqa erishadi"
    d.text(((W - d.textlength(t, font=_f(10, True))) / 2, H - 21 * S), t, font=_f(10, True), fill=GOLD)
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()
