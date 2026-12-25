"""Kirish eshigi (8-bosqich): umumiy profil, rozilik, voronka, ma'lumotni o'chirish.

Saqlash: Setting `prof:<tg>` = {name, phone, consent_at, created}. Rozilik: app/logic/terms.py (`rozi:<tg>`).
Eng kam ma'lumot: ism-familiya va telefon. Boshqa odamniki hech qachon qaytmaydi.
"""
from __future__ import annotations

import copy
import re
from datetime import datetime

from sqlalchemy import delete, func, select

from app.db.models import Lead, LearnNote, LearnProgress, LearnRun, MocSeat, NurTx, Setting, WebLogin, WebSession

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


RESULTS = {"goal": "Maqsad tanladi", "test": "Test yoki imtihonni tugatdi", "back": "7 kun ichida qaytib ishladi", "apply": "Kursga ariza qoldirdi"}


async def results(s) -> dict:
    """Ro'yxatdan o'tgandan keyingi qadamlar: hisoblagich emas, bazadagi yozuvlardan sanaladi (har odam bir marta)."""
    n = lambda q: s.execute(select(func.count()).select_from(q.subquery()))                          # noqa: E731
    days: dict[int, set] = {}
    for tg, at in (await s.execute(select(LearnRun.tg_id, LearnRun.finished_at).where(LearnRun.tg_id.is_not(None), LearnRun.finished_at.is_not(None)))).all():
        days.setdefault(tg, set()).add(at.date())
    seats = {tg for tg, r, o in (await s.execute(select(MocSeat.tg_id, MocSeat.result, MocSeat.online).where(MocSeat.tg_id.is_not(None)))).all()
             if r or (o or {}).get("submitted")}
    rows = (await s.execute(select(Setting.key, Setting.value).where(Setting.key.like("goal:%") | Setting.key.like("lrn:%")))).all()
    return {"goal": len({k.split(":")[1] for k, v in rows if k.startswith("goal:") or (v or {}).get("way")}),
            "test": len(set(days) | seats),
            "back": sum(1 for d in days.values() if any(0 < (x - min(d)).days <= 7 for x in d)),
            "apply": (await n(select(Lead.phone).where((Lead.tg_id.is_not(None)) | (Lead.note == "Saytdan")).distinct())).scalar() or 0}


async def _forget_nur(s, tg: int) -> int:
    """Nur balansi va do'st taklifi yozuvlari; do'stining tarixida ham ismi qolmaydi."""
    ref = await s.get(Setting, f"nur_ref:{tg}")
    inv = await s.get(Setting, f"nur_inv:{(ref.value or {}).get('by')}") if ref else None
    if inv:
        inv.value = {"list": [x for x in (inv.value or {}).get("list", []) if x != tg]}
    for x in (await s.execute(select(NurTx).where(NurTx.kind == "invite_by", NurTx.ref == str(tg)))).scalars():
        x.ref, x.reason = f"x{x.id}", "Do'stingiz imtihonni tugatdi"
    await s.flush()
    n = (await s.execute(delete(Setting).where(Setting.key.in_([f"nur_ref:{tg}", f"nur_inv:{tg}"])))).rowcount or 0
    return n + ((await s.execute(delete(NurTx).where(NurTx.tg_id == tg))).rowcount or 0)


async def _forget_leads(s, tg: int) -> int:
    """Kurs arizasi: qator hisobot uchun qoladi, ism va raqam o'chadi. O'quvchi bo'lganlarniki markaz ro'yxatida."""
    n = 0
    for x in (await s.execute(select(Lead).where(Lead.tg_id == tg, Lead.status != "oquvchi"))).scalars():
        x.child_name, x.phone, x.note, x.tg_id, x.status, n = "O'chirilgan", None, None, None, "rad", n + 1
    return n


async def erase(s, tg: int) -> int:
    """Odamning o'z so'rovi bilan: profil, maqsad, rasm, mashq, Nur va kurs arizasidagi ism-raqam o'chadi.
    Rasmiy imtihon natijalari markazda qoladi (muddat — rahbar qarori)."""
    keys = [key(tg), f"goal:{tg}", f"cphoto:{tg}", f"lrn:{tg}", f"rozi:{tg}", f"rev:{tg}", f"wish:{tg}"]
    n = (await s.execute(delete(Setting).where(Setting.key.in_(keys)))).rowcount or 0
    n += (await s.execute(delete(Setting).where(Setting.key.like(f"prac:{tg}:%")))).rowcount or 0
    for M in (LearnProgress, LearnNote, LearnRun, WebSession, WebLogin):          # o'quv yo'li natijalari va saytdagi kirishlar
        n += (await s.execute(delete(M).where(M.tg_id == tg))).rowcount or 0
    return n + await _forget_nur(s, tg) + await _forget_leads(s, tg)
