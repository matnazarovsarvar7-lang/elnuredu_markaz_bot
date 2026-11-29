"""Mashq arxivi: yakunlangan imtihonni qayta ishlash (haqiqiy sharoit / o'rganish rejimi).

Mashq natijasi rasmiy natijaga, reytingga va sertifikatga aralashmaydi. Faqat yopiq (test) savollar tekshiriladi:
yozma qismni ustoz baholaydi, shuning uchun mashqda u yo'q. Virtual o'rin — boshqa qatnashchilarning shu (test)
qismi bilan solishtirish, Rasch ball emas.
"""
from __future__ import annotations

import hashlib
import hmac

from app.config import settings
from app.logic import moc as M

MODES = ("real", "learn")
MIN_PLACE = 3          # virtual o'rin uchun kamida shuncha boshqa qatnashchi


def clean(sp: M.Spec, a: str) -> str:
    """Javoblar qatori: test savollarida A..F (variantlar soniga qarab), qolgan hamma joyda '-'."""
    a = (a or "")[:sp.n_questions].ljust(sp.n_questions, "-")
    out = []
    for i, (kind, k) in enumerate(sp.bubbles()):
        ch = a[i].upper()
        out.append(ch if kind == "t" and ch in "ABCDEF"[:k] else "-")
    return "".join(out)


def test_numbers(sp: M.Spec) -> list[int]:
    """Test savollarining raqamlari (1 dan)."""
    return [i + 1 for i, (kind, _) in enumerate(sp.bubbles()) if kind == "t"]


def score(sp: M.Spec, key: str, answers: str) -> dict:
    """Faqat test savollari: to'g'ri soni, foiz, har savol holati va mavzular bo'yicha."""
    items, topics = [], {}
    for i, (kind, _) in enumerate(sp.bubbles()):
        if kind != "t":
            continue
        a = (answers or "")[i:i + 1] or "-"
        right = key[i:i + 1]
        st = "blank" if a in ("-", "?", "*") else "ok" if a == right else "bad"
        topic = sp.topics.get(i + 1, "")
        items.append({"n": i + 1, "a": "" if st == "blank" else a, "k": right, "st": st, "topic": topic})
        if topic:
            t = topics.setdefault(topic, [0, 0])
            t[0] += st == "ok"
            t[1] += 1
    ok = sum(1 for x in items if x["st"] == "ok")
    n = len(items)
    tp = [{"name": k, "ok": v[0], "n": v[1], "pct": round(100 * v[0] / v[1])} for k, v in topics.items()]
    tp.sort(key=lambda x: (x["pct"], -x["n"]))
    return {"ok": ok, "n": n, "pct": round(100 * ok / n) if n else 0, "items": items, "topics": tp}


def virtual_place(mine_ok: int, others_ok: list[int]) -> dict | None:
    """Boshqa qatnashchilar orasida taxminiy o'rin; juda kam bo'lsa — ko'rsatilmaydi."""
    if len(others_ok) < MIN_PLACE:
        return None
    return {"place": 1 + sum(1 for x in others_ok if x > mine_ok), "of": len(others_ok) + 1}


def difficulty(avg_pct: float | None) -> int:
    """1 oson, 2 o'rta, 3 qiyin — qatnashchilarning o'rtacha to'g'ri javob foiziga qarab."""
    if avg_pct is None:
        return 2
    return 1 if avg_pct >= 60 else 2 if avg_pct >= 40 else 3


def token(tg: int, mid: int) -> str:
    """Mashq sahifalari uchun imzoli token (faqat shu odam va shu imtihon)."""
    key = (settings.bot_token or "x").encode()
    return hmac.new(key, f"practice:{tg}:{mid}".encode(), hashlib.sha256).hexdigest()[:20]


def token_ok(tg: int, mid: int, t: str) -> bool:
    return hmac.compare_digest(token(tg, mid), str(t or ""))


def state_key(tg: int, mid: int) -> str:
    return f"prac:{tg}:{mid}"
