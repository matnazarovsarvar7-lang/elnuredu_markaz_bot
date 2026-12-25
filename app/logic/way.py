"""Kirish yo'li: fan → nima uchun kerak → daraja → qayerdan boshlash.

Faqat platformada haqiqatan bor narsa taklif qilinadi: fan rahbar «Faol fanlar»da yoqqan va darsi yoki ochiq imtihoni bor bo'lsa chiqadi.
Tanlov Setting `lrn:<tg>` ichida `way` = {f: fan, why, lvl, k: yo'l}. Yo'q fanni kutayotganlar: Setting `wish:<tg>` = {"list": [fan]}.
"""
from __future__ import annotations

from app.logic import goal as G

TRACKS = {"Matematika": ("m2", "gm", "m1"), "Fizika": ("fz",), "Biologiya": ("bi",)}
WHY = ("noldan", "milliy", "attest", "prezident", "sinov")
CHOICES = ("noldan", "milliy", "attest")                          # rahbar fan uchun yoqib-o'chiradiganlari
CHOICE_NAMES = {"noldan": "Noldan o'rganish", "milliy": "Milliy sertifikat", "attest": "Attestatsiya"}
DEFAULT = {"Matematika": ["noldan", "milliy", "attest"]}
OTHER = ["noldan", "milliy"]
LEVELS = ("0", "asos", "yaxshi", "test")
OLD_GOAL = {"Milliy sertifikat": "milliy", "Attestatsiya": "attest"}


def choices(fan: str, over: dict | None) -> list[str]:
    v = (over or {}).get(fan)
    return [x for x in CHOICES if x in v] if isinstance(v, list) else list(DEFAULT.get(fan, OTHER))


def ready(track: dict | None) -> int:
    """Yo'lda darsi yoki testi bor mavzular soni."""
    return sum(1 for x in (track or {}).get("sec", []) for t in x["topics"] if t["lesson"] or t["x"])


def offers(tracks: dict, active: list[str] | None, exams: set[str], attest: set[str], over: dict | None = None) -> list[dict]:
    """[{f, why, k}]. active None — rahbar hali ro'yxat tuzmagan: darsi yoki imtihoni bor hamma fan chiqadi."""
    out = []
    for f in G.ALL_SUBJECTS:
        if active is not None and f not in active:
            continue
        ks = [k for k in TRACKS.get(f, ()) if ready(tracks.get(k))]
        ch = choices(f, over)
        if f in attest and f not in (over or {}) and "attest" not in ch:
            ch.append("attest")                                    # fandan ochiq attestatsiya testi bor
        why = [w for w in ch if ks or w == "attest" and f in attest]
        if "m1" in ks:
            why.append("prezident")
        if f in exams or any(tracks[k].get("exams") for k in ks):
            why.append("sinov")
        if why:
            out.append({"f": f, "why": why, "k": ks})
    return out


def clean(d: dict, offs: list[dict]) -> dict | None:
    """Odam yuborgan tanlov: faqat taklif qilinganlaridan bo'lsa qabul qilinadi."""
    o = next((x for x in offs if x["f"] == d.get("f")), None)
    why, k, lvl = d.get("why"), d.get("k") or "", d.get("lvl") or ""
    if not o or why not in o["why"] or lvl not in ("", *LEVELS):
        return None
    if k == "mix" and len(o["k"]) < 2 or k not in ("", "mix", *o["k"]) or not k and o["k"] and why != "sinov":
        return None
    return {"f": o["f"], "why": why, "lvl": lvl, "k": k}


def derive(track: str | None, goal: str, offs: list[dict]) -> dict | None:
    """Savollar chiqishidan oldin o'qiyotgan odam: oxirgi ishlagan yo'li davom etadi, qayta so'ralmaydi."""
    o = next((x for x in offs if track in x["k"]), None)
    if not o:
        return None
    why = OLD_GOAL.get(goal, "noldan")
    return {"f": o["f"], "why": why if why in o["why"] else o["why"][0], "lvl": "", "k": track}
