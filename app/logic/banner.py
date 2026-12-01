"""Xodimlarga yuboriladigan brend bannerlari (PNG): ishga tushish, yangi hafta, xayrli tong.
Ranglar: to'q ko'k #0E2A47, oltin #E9A23B, krem #FBF7EF (rating_card bilan bir xil). Rasmda emoji yo'q (shrift qo'llamaydi)."""
from __future__ import annotations

import io
import math
import random

from PIL import Image, ImageDraw

from app.logic.rating_card import CREAM, GOLD, INK, LINE, MUTED, NAVY, NAVY2, WHITE, S, W, _f, _fit, _logo

SOFT = (190, 204, 220)


def _gradient(img: Image.Image, h: int) -> None:
    """Tepa qism: to'q ko'kdan biroz ochiqroq ko'kka (vertikal)."""
    d = ImageDraw.Draw(img)
    for y in range(h):
        k = y / max(1, h - 1)
        d.line([(0, y), (W, y)], fill=tuple(int(NAVY[i] + (NAVY2[i] - NAVY[i]) * k) for i in range(3)))


def _confetti(d: ImageDraw.ImageDraw, h: int, seed: int = 7) -> None:
    rnd = random.Random(seed)
    cols = [GOLD, (255, 214, 120), (120, 170, 230), WHITE, (240, 120, 100)]
    for _ in range(46):
        x, y = rnd.randint(8 * S, W - 8 * S), rnd.randint(6 * S, h - 14 * S)
        if x < W * 0.62 and y > 70 * S:
            continue                                   # matn ustiga tushmasin
        r = rnd.randint(2 * S, 4 * S)
        c = rnd.choice(cols)
        if rnd.random() < 0.5:
            d.ellipse([x, y, x + r, y + r], fill=c)
        else:
            a = rnd.random() * math.pi
            d.line([(x, y), (x + math.cos(a) * r * 2.4, y + math.sin(a) * r * 2.4)], fill=c, width=max(2, S))


def _wrap(d, text: str, font, maxw: int) -> list[str]:
    out, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=font) <= maxw:
            cur = t
        else:
            out.append(cur)
            cur = w
    if cur:
        out.append(cur)
    return out


def render(kind: str, title: str, subtitle: str, stats: list[tuple[str, str]] | None = None,
           steps: list[str] | None = None, quote: str = "", footer: str = "ELNUR EDU · markaz boshqaruvi") -> bytes:
    """kind: launch | week | day. stats: [(katta raqam, izoh)] — 3 tagacha. steps: raqamlangan qisqa ro'yxat."""
    big = kind == "launch"
    head = (250 if big else 190) * S
    body = 0
    if stats:
        body += 92 * S
    if steps:
        body += (30 + 34 * len(steps)) * S
    if quote:
        body += 70 * S
    H = head + body + 70 * S
    img = Image.new("RGB", (W, H), CREAM)
    _gradient(img, head)
    d = ImageDraw.Draw(img)
    if big:
        _confetti(d, head)
    d.rectangle([0, head - 6 * S, W, head], fill=GOLD)
    # brend
    _logo(d, 46 * S, 44 * S, 24 * S)
    d.text((82 * S, 30 * S), "ELNUR EDU", font=_f(17, True), fill=WHITE)
    d.text((82 * S, 52 * S), "O'quv markazi", font=_f(10), fill=SOFT)
    # sarlavha
    f_t = _f(34 if big else 28, True)
    y = (96 if big else 88) * S
    for line in _wrap(d, title.upper(), f_t, W - 56 * S)[:3]:
        d.text((28 * S, y), line, font=f_t, fill=WHITE)
        y += (44 if big else 36) * S
    d.text((28 * S, y + 4 * S), _fit(d, subtitle, _f(14, True), W - 56 * S), font=_f(14, True), fill=GOLD)
    y = head + 22 * S
    # raqamlar
    if stats:
        n = len(stats)
        gap = 12 * S
        w = (W - 2 * 24 * S - gap * (n - 1)) // n
        for i, (num, label) in enumerate(stats):
            x = 24 * S + i * (w + gap)
            d.rounded_rectangle([x, y, x + w, y + 74 * S], radius=14 * S, fill=WHITE, outline=LINE, width=S)
            d.rounded_rectangle([x, y, x + 6 * S, y + 74 * S], radius=3 * S, fill=GOLD)
            d.text((x + 18 * S, y + 10 * S), num, font=_f(26, True), fill=NAVY)
            d.text((x + 18 * S, y + 46 * S), _fit(d, label, _f(11), w - 24 * S), font=_f(11), fill=MUTED)
        y += 92 * S
    # qadamlar
    if steps:
        for i, st in enumerate(steps, 1):
            d.ellipse([28 * S, y + 2 * S, 52 * S, y + 26 * S], fill=GOLD)
            t = str(i)
            d.text((40 * S - d.textlength(t, font=_f(13, True)) / 2, y + 5 * S), t, font=_f(13, True), fill=NAVY)
            d.text((66 * S, y + 5 * S), _fit(d, st, _f(14), W - 90 * S), font=_f(14), fill=INK)
            y += 34 * S
        y += 14 * S
    # iqtibos
    if quote:
        d.rounded_rectangle([24 * S, y, W - 24 * S, y + 56 * S], radius=12 * S, fill=(244, 236, 220))
        for k, line in enumerate(_wrap(d, quote, _f(12), W - 70 * S)[:2]):
            d.text((40 * S, y + (10 + 20 * k) * S), line, font=_f(12), fill=NAVY)
        y += 70 * S
    # pastki chiziq
    d.rectangle([0, H - 40 * S, W, H], fill=NAVY)
    d.text((W / 2 - d.textlength(footer, font=_f(10)) / 2, H - 28 * S), footer, font=_f(10), fill=SOFT)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()
