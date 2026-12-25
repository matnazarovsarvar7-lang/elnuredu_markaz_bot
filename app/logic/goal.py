"""Qatnashchi kabineti: maqsad, Maqsad yo'li va bosh sahifa hisob-kitoblari (sof funksiyalar, bazasiz).

Daraja chegaralari — app/logic/moc.py dagi MS_LEVELS (o'sha manba, boshqa raqam o'ylab topilmaydi).
Maqsad Setting (kalit goal:<tg_id>) da saqlanadi; faol fanlar Setting (subjects_active) da.
"""
from __future__ import annotations

from datetime import date, datetime

from app.logic import attest as AT
from app.logic import moc as M

ALL_SUBJECTS = ["Matematika", "Ona tili", "Ingliz tili", "Fizika", "Kimyo", "Tarix", "Biologiya"]
DEFAULT_ACTIVE = ["Matematika"]
EXAMS = ("milliy", "attest")

_KEYS = {
    "Matematika": ("matem", "algebra", "geometr"),
    "Ona tili": ("ona tili", "ona-tili", "onatili"),
    "Ingliz tili": ("ingliz", "english", "ielts", "cefr"),
    "Fizika": ("fizika",),
    "Kimyo": ("kimyo",),
    "Tarix": ("tarix",),
    "Biologiya": ("biolog",),
}


def levels() -> list[tuple[float, str]]:
    """[(kerakli ball, daraja)] o'sish tartibida: C … A+."""
    out = []
    for part in M.MS_LEVELS.split(";"):
        a, b = part.split()
        out.append((float(a), b))
    return sorted(out)


def level_names() -> list[str]:
    return [n for _, n in levels()]


def need_for(level: str) -> float | None:
    return next((a for a, n in levels() if n == level), None)


def active_subjects(raw) -> list[str]:
    """Setting qiymatidan faol fanlar; noma'lum nomlar tashlanadi, bo'sh bo'lsa — faqat Matematika."""
    lst = raw.get("list") if isinstance(raw, dict) else None
    if not isinstance(lst, list):
        return list(DEFAULT_ACTIVE)
    return [s for s in ALL_SUBJECTS if s in lst]


def with_way(active: list[str], row) -> list[str]:
    """Kirish yo'lida tanlangan fan birinchi turadi: kabinetda ham shu fanning darajasi so'raladi (row — Setting `lrn:<tg>`)."""
    f = (((row.value if row else None) or {}).get("way") or {}).get("f")
    return [f, *(x for x in active if x != f)] if f in ALL_SUBJECTS else active


def subject_of(title: str, meta: dict | None) -> str | None:
    """Imtihon fani: meta['fan'] bo'lsa shu, bo'lmasa nomdan taxmin; aniqlanmasa None."""
    fan = (meta or {}).get("fan")
    if fan in ALL_SUBJECTS:
        return fan
    t = (title or "").lower()
    for name, keys in _KEYS.items():
        if any(k in t for k in keys):
            return name
    return None


def clean_goal(d: dict, active: list[str], can_attest: bool) -> dict | None:
    """Foydalanuvchi yuborgan maqsadni tekshiradi; yaroqsiz bo'lsa None."""
    if not isinstance(d, dict):
        return None
    exam = d.get("exam")
    if exam == "milliy":
        fan, lv = d.get("fan"), d.get("level")
        if fan not in active or lv not in level_names():
            return None
        return {"exam": "milliy", "fan": fan, "level": lv,
                "margin_declined": bool(d.get("margin_declined"))}
    if exam == "attest" and can_attest:
        cat = d.get("level")
        if cat not in AT.CATS:
            return None
        return {"exam": "attest", "fan": "", "level": cat, "margin_declined": True, "kind": AT.clean_kind(d.get("kind"))}
    return None


def margin_tip(level: str) -> str | None:
    """Bir pog'ona yuqori daraja tavsiyasi — faqat C va C+ maqsadlar uchun (xavfsizlik marjasi); boshqasida None."""
    names = level_names()
    return names[names.index(level) + 1] if level in names and names.index(level) <= 1 else None


def path(total: float | None, goal_level: str) -> dict:
    """Maqsad yo'li: 6 bo'lakning to'lish ulushi (0..1), joriy daraja, maqsadgacha qolgan ball."""
    lv = levels()
    t = float(total) if total is not None else 0.0
    fill, prev = [], 0.0
    for need, _ in lv:
        span = need - prev
        fill.append(round(max(0.0, min(1.0, (t - prev) / span)), 2) if span > 0 else 1.0)
        prev = need
    cur = next((n for a, n in reversed(lv) if t >= a), None) if total is not None else None
    goal = need_for(goal_level) or 0.0
    left = round(max(0.0, goal - t), 1)
    return {"fill": fill, "names": [n for _, n in lv], "current": cur, "goal": goal_level,
            "goal_at": goal, "left": left, "reached": total is not None and t >= goal,
            "total": round(t, 1) if total is not None else None}


def month_delta(rows: list[tuple[date, float]]) -> float | None:
    """Oxirgi natija va undan oldingi 30 kundagi eng birinchi natija farqi; solishtiradigani yo'q bo'lsa None."""
    if len(rows) < 2:
        return None
    rows = sorted(rows)
    last_d, last_t = rows[-1]
    base = [(d, t) for d, t in rows[:-1] if 0 <= (last_d - d).days <= 30]
    if not base:
        return None
    return round(last_t - base[0][1], 1)


def countdown(start: datetime, now: datetime) -> dict:
    sec = int((start - now).total_seconds())
    if sec <= 0:
        return {"started": True, "days": 0, "hours": 0, "minutes": 0}
    return {"started": False, "days": sec // 86400, "hours": sec % 86400 // 3600, "minutes": sec % 3600 // 60}


def initials(full: str | None) -> str:
    """Ism-familiyadan bosh harflar (avatar uchun)."""
    words = (full or "").split()
    return "".join(w[0].upper() for w in words[:2]) if words else "•"
