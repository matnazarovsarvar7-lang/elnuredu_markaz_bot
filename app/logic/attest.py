"""Pedagog kadrlar attestatsiyasi — tayyorlov testi natijasini rasmiy chegaralar bilan izohlash.

Manba: Vazirlar Mahkamasining 17.09.2021 yildagi 572-son qarori bilan tasdiqlangan nizom (amaldagi tartib).
Ikki bosqich jami 100 ball: 1-bosqich — test (80 ball), 2-bosqich — pedagogik mahorat (20 ball).
Toifa bir attestatsiyada ko'pi bilan bir pog'ona oshadi. Chegaralar joriy toifaga bog'liq.
"""
from __future__ import annotations

STAGE1, STAGE2 = 80.0, 20.0

CATS = {
    "oliy": "Oliy toifa (bosh o'qituvchi)",
    "birinchi": "Birinchi toifa (yetakchi o'qituvchi)",
    "ikkinchi": "Ikkinchi toifa (katta o'qituvchi)",
    "mutaxassis": "Mutaxassis (oliy ma'lumotli o'qituvchi)",
}

# joriy toifa → [(kerakli jami ball, natija)] — yuqoridan pastga
RULES = {
    "oliy": [(80, "Oliy toifa saqlanadi")],
    "birinchi": [(80, "Oliy toifa beriladi"), (70, "Birinchi toifa saqlanadi")],
    "ikkinchi": [(70, "Birinchi toifa beriladi"), (60, "Ikkinchi toifa saqlanadi")],
    "mutaxassis": [(60, "Ikkinchi toifa beriladi"), (55, "Lavozim saqlanadi")],
}
FALL = {"oliy": "Birinchi toifaga tushiriladi", "birinchi": "Ikkinchi toifaga tushiriladi",
        "ikkinchi": "Mutaxassis lavozimiga tushiriladi", "mutaxassis": "Lavozimiga muvofiq emas deb topiladi"}

SPEC = ("nom: {title}\n1-35: Mutaxassislik fani | test 4 | 2\n36-40: Kasb standarti | test 4 | 2\nnatija: ball")


def to_stage1(total: float, total_max: float) -> float:
    """Testimiz bali → rasmiy 1-bosqich shkalasi (80 ball)."""
    return round(total / total_max * STAGE1, 1) if total_max else 0.0


def outlook(t80: float, cat: str) -> list[tuple[str, str]]:
    """[(natija, 2-bosqichda kerakli ball izohi)] — joriy toifa uchun."""
    out = []
    for need, label in RULES.get(cat, []):
        k = need - t80
        if k <= 0:
            out.append((label, "test bali yetarli ✅"))
        elif k <= STAGE2:
            out.append((label, f"2-bosqichda kamida {k:g} ball"))
        else:
            out.append((label, f"erishib bo'lmaydi (2-bosqich ko'pi bilan {STAGE2:g})"))
    return out


def text(total: float, total_max: float, cat: str | None, kind: str | None = "majburiy") -> str:
    kind = "tashqari" if kind == "tashqari" else "majburiy"
    t80 = to_stage1(total, total_max)
    lines = [f"📋 <b>Attestatsiya bo'yicha</b>", f"1-bosqich (test) hisobida: <b>{t80:g} / {STAGE1:g}</b>"]
    if cat in RULES:
        lines.append(f"Joriy toifangiz: {CATS[cat]}")
        for label, need in outlook(t80, cat):
            lines.append(f"• {label} — {need}")
        lowest = RULES[cat][-1][0]
        if kind == "tashqari":
            lines.append("ℹ️ Navbatdan tashqari attestatsiyada o'ta olmasangiz ham toifangiz tushirilmaydi.")
        elif t80 + STAGE2 < lowest:
            lines.append(f"⚠️ 2-bosqichda maksimal ball bilan ham {lowest} ga yetmaydi: {FALL[cat].lower()}. "
                         "Tayyorgarlikni kuchaytirish tavsiya etiladi.")
    lines.append("<i>2-bosqich (pedagogik mahorat) — 20 ball. Chegaralar: VM 572-son qarori.</i>")
    return "\n".join(lines)


KINDS = {"majburiy": "Navbatdagi (majburiy)", "tashqari": "Navbatdan tashqari"}
KEEP_OUT = "Toifangiz tushirilmaydi (navbatdan tashqari attestatsiya)"


def clean_kind(k) -> str:
    return k if k in KINDS else "majburiy"


def verdict(total: float, cat: str, kind: str = "majburiy") -> str:
    """Jami ball (1+2-bosqich) bo'yicha natija. Navbatdan tashqarida o'ta olmasa toifa tushirilmaydi (VM 572, 44-band)."""
    for need, label in RULES.get(cat, []):
        if total >= need:
            return label
    return KEEP_OUT if clean_kind(kind) == "tashqari" else FALL.get(cat, "")


def plan(t80: float | None, cat: str, kind: str = "majburiy") -> dict:
    """Kabinet uchun: har imkoniyat (kerakli jami ball, 2-bosqichda kerakli ball, holat) va yiqilish natijasi.
    t80 None bo'lsa (test hali yo'q) — faqat chegaralar."""
    opts = []
    for need, label in RULES.get(cat, []):
        o = {"label": label, "need": need, "ask": None, "state": "plan"}
        if t80 is not None:
            k = round(need - t80, 1)
            o["ask"] = max(k, 0)
            o["state"] = "ok" if k <= 0 else "ask" if k <= STAGE2 else "no"
        opts.append(o)
    fall = KEEP_OUT if clean_kind(kind) == "tashqari" else FALL.get(cat, "")
    lowest = RULES[cat][-1][0] if cat in RULES else 0
    return {"opts": opts, "fall": fall, "warn": bool(t80 is not None and t80 + STAGE2 < lowest and clean_kind(kind) == "majburiy"),
            "rules": [[n, l] for n, l in RULES.get(cat, [])]}


# 1-bosqich (test) tuzilishi: (bo'lim, savol soni, har biri necha ball) — SPEC bilan bir xil
STRUCT = [("Mutaxassislik fani", 35, 2), ("Kasb standarti", 5, 2)]


def guide() -> dict:
    """Yo'riqnoma kartasi uchun: tuzilish va barcha toifalar bo'yicha chegaralar (faqat shu moduldagi 572-son ma'lumotlari)."""
    return {"s1": STAGE1, "s2": STAGE2,
            "struct": [{"name": n, "n": q, "each": e} for n, q, e in STRUCT],
            "cats": [{"key": k, "name": CATS[k], "rules": [[n, l] for n, l in RULES[k]], "fall": FALL[k]} for k in RULES]}
