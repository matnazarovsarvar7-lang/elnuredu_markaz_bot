"""Imtihon o'rni uchun to'lov: qancha to'lanadi (Nur chegirmasi bilan), to'langanmi va to'lovni bir marta yozish.

Chek va naqd to'lov `record` orqali o'tadi, shuning uchun tushum bir xil yoziladi.
"""
from __future__ import annotations

from app import services as S
from app.db.models import Moc, MocSeat, ServiceSale, Staff


def discount(z: MocSeat) -> dict:
    """Shu o'ringa qo'llangan chegirma: {n: Nur, som: so'm} yoki bo'sh."""
    v = (z.online or {}).get("nur")
    return v if isinstance(v, dict) else {}


def due(moc: Moc, z: MocSeat) -> int:
    return max(0, (moc.price or 0) - int(discount(z).get("som", 0)))


def is_paid(moc: Moc, z: MocSeat) -> bool:
    return z.paid >= due(moc, z)


async def record(s, moc: Moc, z: MocSeat, method: str, by: Staff | None, action: str) -> int | None:
    """To'lovni tushumga yozadi (haqiqatda olingan summa bilan). Allaqachon to'langan bo'lsa None."""
    from app.bot.moc import moc_service
    if is_paid(moc, z):
        return None
    amount, off = due(moc, z), discount(z)
    sv = await moc_service(s)
    s.add(ServiceSale(service_id=sv.id, qty=1, amount=amount, profit=amount, method=method, by_id=by.id if by else None))
    z.paid, z.pay_method = amount, method
    await S.audit(s, by, action, seat=z.id, amount=amount, **({"method": method} if action == "moc_tolov" else {}), **({"nur": off["n"], "chegirma": off["som"]} if off else {}))
    return amount
