"""Kirish eshigi (8-bosqich): umumiy profil, rozilik, voronka, ma'lumotni o'chirish.

Saqlash: Setting `prof:<tg>` = {name, phone, consent_at, created}. Rozilik: app/logic/terms.py (`rozi:<tg>`).
Eng kam ma'lumot: ism-familiya va telefon. Boshqa odamniki hech qachon qaytmaydi.
"""
from __future__ import annotations

import copy
import re
from datetime import datetime

from sqlalchemy import delete

from app.db.models import LearnNote, LearnProgress, LearnRun, Setting, WebLogin, WebSession

FUNNEL_KEY = "funnel"
STEPS = ("start", "go", "consent", "name", "phone", "done")
_NAME_RE = re.compile(r"^[\w'‘’ʻʼ`.\- ]+$", re.UNICODE)


def key(tg: int) -> str:
    return f"prof:{tg}"


def clean_name(raw: str | None) -> str | None:
    """Ism va familiya: kamida 2 so'z, harflar bilan, 3–60 belgi."""
    t = " ".join((raw or "").split())
    if not (3 <= len(t) <= 60) or not _NAME_RE.match(t) or any(ch.isdigit() or ch == "_" for ch in t):
        return None
    if len(t.split()) < 2 or any(len(w) < 2 for w in t.split()):
        return None
    return " ".join(w[:1].upper() + w[1:] for w in t.split())


async def get(s, tg: int) -> dict | None:
    row = await s.get(Setting, key(tg))
    v = row.value if row else None
    return v if isinstance(v, dict) and v.get("name") else None


async def has(s, tg: int) -> bool:
    return bool(await get(s, tg))


async def save(s, tg: int, name: str, phone: str) -> dict:
    old = await get(s, tg) or {}
    val = {"name": name, "phone": phone, "created": old.get("created") or datetime.now().isoformat(timespec="seconds"),
           "consent_at": old.get("consent_at") or datetime.now().isoformat(timespec="seconds")}
    row = await s.get(Setting, key(tg))
    if row:
        row.value = val
    else:
        s.add(Setting(key=key(tg), value=val))
    return val


async def bump(s, step: str) -> None:
    """Voronka hisoblagichi (shaxsiy ma'lumotsiz — faqat sonlar)."""
    if step not in STEPS:
        return
    row = await s.get(Setting, FUNNEL_KEY)
    v = copy.deepcopy(row.value) if row and isinstance(row.value, dict) else {}
    v[step] = int(v.get(step, 0)) + 1
    if row:
        row.value = v
    else:
        s.add(Setting(key=FUNNEL_KEY, value=v))


async def funnel(s) -> dict:
    row = await s.get(Setting, FUNNEL_KEY)
    v = row.value if row and isinstance(row.value, dict) else {}
    return {k: int(v.get(k, 0)) for k in STEPS}


async def erase(s, tg: int) -> int:
    """Odamning o'z so'rovi bilan: profil, maqsad, rasm va mashq holati o'chadi.
    Rasmiy imtihon natijalari markazda qoladi (muddat — rahbar qarori)."""
    keys = [key(tg), f"goal:{tg}", f"cphoto:{tg}", f"lrn:{tg}", f"rozi:{tg}"]
    n = (await s.execute(delete(Setting).where(Setting.key.in_(keys)))).rowcount or 0
    n += (await s.execute(delete(Setting).where(Setting.key.like(f"prac:{tg}:%")))).rowcount or 0
    for M in (LearnProgress, LearnNote, LearnRun, WebSession, WebLogin):          # o'quv yo'li natijalari va saytdagi kirishlar
        n += (await s.execute(delete(M).where(M.tg_id == tg))).rowcount or 0
    return n
