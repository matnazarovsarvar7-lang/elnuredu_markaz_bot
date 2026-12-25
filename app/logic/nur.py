"""Nur (7A bosqich): tashqi qatnashchilar uchun do'st taklifi bonusi.

Do'st havola orqali kirib, birinchi online MOC natijasi e'lon qilingach, ikkalasiga bonus yoziladi (bir marta).
Balans har doim `nur_tx` yozuvlari yig'indisi. Sarflash: pullik onlayn imtihonga chegirma (`spend`/`unspend`). `rate` (1 Nur necha so'm) va `max_pct` (narxning ko'pi bilan
necha foizi) ni rahbar kiritadi; biri 0 bo'lsa chegirma o'chiq. Sozlama: Setting `nur_cfg`.
"""
from __future__ import annotations

import copy
from datetime import datetime

from sqlalchemy import delete, func, select

from app.db.models import Moc, MocSeat, NurTx, Setting

DEFAULT = {"invite_bonus": 30, "monthly_cap": 10, "rate": 0, "max_pct": 0}
LIMITS = {"invite_bonus": (0, 1000), "monthly_cap": (0, 100), "rate": (0, 100000), "max_pct": (0, 90)}


def clamp(key: str, v) -> int | None:
    lo, hi = LIMITS[key]
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if lo <= n <= hi else None


async def cfg(s) -> dict:
    row = await s.get(Setting, "nur_cfg")
    out = dict(DEFAULT)
    for k in DEFAULT:
        n = clamp(k, (row.value or {}).get(k)) if row else None
        if n is not None:
            out[k] = n
    return out


async def balance(s, tg: int) -> int:
    return (await s.execute(select(func.coalesce(func.sum(NurTx.amount), 0)).where(NurTx.tg_id == tg))).scalar() or 0


def quote(c: dict, bal: int, price: int) -> dict | None:
    """Shu narxga qancha Nur ishlatsa bo'ladi: {n, som}; chegirma o'chiq yoki Nur yetmasa None."""
    if c["rate"] <= 0 or c["max_pct"] <= 0 or price <= 0:
        return None
    n = min(bal, price * c["max_pct"] // 100 // c["rate"])
    return {"n": n, "som": n * c["rate"]} if n > 0 else None


async def offer(s, tg: int, moc: Moc, z: MocSeat) -> dict | None:
    o = z.online or {}
    if o.get("nur") or o.get("receipt") or z.paid or moc.status != "tayyor":
        return None
    return quote(await cfg(s), await balance(s, tg), moc.price or 0)


async def spend(s, tg: int, moc: Moc, z: MocSeat) -> dict | None:
    """Chegirmani qo'llaydi. Ikki marta bosilsa, ikkinchisini uq_nur_once to'xtatadi."""
    q = await offer(s, tg, moc, z)
    if not q:
        return None
    s.add(NurTx(tg_id=tg, amount=-q["n"], kind="spend", ref=str(z.id), reason=f"Chegirma: {moc.title}"[:200]))
    z.online = {**(z.online or {}), "nur": q}
    await s.flush()
    return q


async def unspend(s, z: MocSeat) -> bool:
    """Chegirma bekor: Nur egasiga qaytadi."""
    o = dict(z.online or {})
    if not o.pop("nur", None):
        return False
    z.online = o
    await s.execute(delete(NurTx).where(NurTx.kind == "spend", NurTx.ref == str(z.id)))
    return True


async def refund_unused(s, moc: Moc) -> int:
    """Imtihon bekor bo'lsa hammaga, yakunlansa faqat to'lamaganlarga Nur qaytadi."""
    if moc.status not in ("bekor", "yakun"):
        return 0
    n = 0
    for z in (await s.execute(select(MocSeat).where(MocSeat.moc_id == moc.id))).scalars():
        if (z.online or {}).get("nur") and (moc.status == "bekor" or not z.paid):
            n += await unspend(s, z)
    return n


def mask(name: str | None) -> str:
    """«Ali Karimov» → «Ali K.»"""
    parts = (name or "").split()
    if not parts:
        return "Do'st"
    return parts[0] if len(parts) == 1 else f"{parts[0]} {parts[1][0].upper()}."


def ref_link(uname: str, tg: int) -> str:
    return f"https://t.me/{uname}?start=i{tg}" if uname else ""


async def register_ref(s, friend: int, inviter: int) -> bool:
    """Do'st havola orqali kirdi. Faqat yangi odam (o'rni va oldingi havolasi yo'q), o'zini taklif qilib bo'lmaydi."""
    if friend == inviter or inviter <= 0:
        return False
    if await s.get(Setting, f"nur_ref:{friend}"):
        return False
    has_seat = (await s.execute(select(MocSeat.id).where(MocSeat.tg_id == friend).limit(1))).first()
    if has_seat:
        return False
    s.add(Setting(key=f"nur_ref:{friend}", value={"by": inviter, "at": datetime.now().isoformat(timespec="seconds")}))
    inv = await s.get(Setting, f"nur_inv:{inviter}")
    lst = list(copy.deepcopy(inv.value).get("list", [])) if inv else []
    if friend not in lst:
        lst.append(friend)
    if inv:
        inv.value = {"list": lst}
    else:
        s.add(Setting(key=f"nur_inv:{inviter}", value={"list": lst}))
    await s.commit()
    return True


async def _month_count(s, inviter: int, now: datetime) -> int:
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return (await s.execute(select(func.count()).select_from(NurTx).where(
        NurTx.tg_id == inviter, NurTx.kind == "invite_by", NurTx.created_at >= start))).scalar() or 0


async def award(s, moc_id: int, now: datetime | None = None) -> list[dict]:
    """Imtihon natijalari e'lon qilingach: havola orqali kelgan qatnashchilarga bonus. [{tg, amount, kind, friend}]"""
    now = now or datetime.now()
    moc = await s.get(Moc, moc_id)
    if not moc or moc.kind != "moc" or (moc.meta or {}).get("attest"):
        return []
    c = await cfg(s)
    if c["invite_bonus"] <= 0:
        return []
    seats = (await s.execute(select(MocSeat).where(MocSeat.moc_id == moc_id, MocSeat.tg_id.is_not(None),
                                                   MocSeat.result.is_not(None), MocSeat.absent.is_(False)))).scalars().all()
    events = []
    for z in seats:
        if not z.result:                                 # JSON null ham natija emas
            continue
        ref = await s.get(Setting, f"nur_ref:{z.tg_id}")
        if not ref:
            continue
        done = (await s.execute(select(NurTx.id).where(NurTx.tg_id == z.tg_id, NurTx.kind == "invite_to",
                                                       NurTx.ref == str(z.tg_id)))).first()
        if done:
            continue
        inviter = int(ref.value["by"])
        amt = c["invite_bonus"]
        s.add(NurTx(tg_id=z.tg_id, amount=amt, kind="invite_to", ref=str(z.tg_id), reason="Do'st taklifi bilan keldingiz"))
        events.append({"tg": z.tg_id, "amount": amt, "kind": "invite_to", "friend": z.tg_id})
        if await _month_count(s, inviter, now) < c["monthly_cap"]:
            s.add(NurTx(tg_id=inviter, amount=amt, kind="invite_by", ref=str(z.tg_id),
                        reason=f"Do'stingiz {mask(z.name)} imtihonni tugatdi"))
            events.append({"tg": inviter, "amount": amt, "kind": "invite_by", "friend": z.tg_id})
        await s.flush()
    await s.commit()
    return events


async def overview(s, tg: int, uname: str) -> dict:
    """Kabinet Nur ekrani: balans, tarix, do'stlar holati."""
    c = await cfg(s)
    hist = (await s.execute(select(NurTx).where(NurTx.tg_id == tg).order_by(NurTx.id.desc()).limit(30))).scalars().all()
    inv = await s.get(Setting, f"nur_inv:{tg}")
    friends = []
    for f in (inv.value or {}).get("list", []) if inv else []:
        seat = (await s.execute(select(MocSeat).where(MocSeat.tg_id == f).order_by(MocSeat.id.desc()).limit(1))).scalars().first()
        paid = (await s.execute(select(NurTx.id).where(NurTx.tg_id == tg, NurTx.kind == "invite_by", NurTx.ref == str(f)))).first()
        done = (await s.execute(select(NurTx.id).where(NurTx.tg_id == f, NurTx.kind == "invite_to"))).first()
        st = "bonus" if paid else "cap" if done else "reg" if seat else "joined"
        friends.append({"name": mask(seat.name) if seat else "Do'st", "state": st})
    return {"balance": await balance(s, tg), "bonus": c["invite_bonus"], "cap": c["monthly_cap"],
            "rate": c["rate"] if c["max_pct"] else 0, "pct": c["max_pct"] if c["rate"] else 0, "link": ref_link(uname, tg),
            "history": [{"amount": h.amount, "reason": h.reason, "date": f"{h.created_at:%d.%m.%Y}"} for h in hist],
            "friends": friends}


async def totals(s) -> dict:
    issued = (await s.execute(select(func.coalesce(func.sum(NurTx.amount), 0)).where(NurTx.amount > 0))).scalar() or 0
    spent = (await s.execute(select(func.coalesce(func.sum(NurTx.amount), 0)).where(NurTx.kind == "spend"))).scalar() or 0
    return {"issued": issued, "spent": -spent, "balance": (await s.execute(select(func.coalesce(func.sum(NurTx.amount), 0)))).scalar() or 0,
            "n": (await s.execute(select(func.count(func.distinct(NurTx.tg_id))))).scalar() or 0}
