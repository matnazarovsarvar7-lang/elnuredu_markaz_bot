"""Tantanali ishga tushish xabari, banner rasmlari va rahbar menyusidagi «🚀 Ishga tushirish» tugmasi."""
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot import golive as GL
from app.bot import keyboards as K
from app.db.models import Base, Staff
from app.logic import banner as B


def test_banner_png_all_kinds():
    for kind in ("launch", "week", "day"):
        png = B.render(kind, "Sarlavha", "Kichik sarlavha", stats=[("3", "dars"), ("1", "nazorat"), ("2", "vazifa")],
                       steps=["Bir", "Ikki", "Uch"], quote="Iqtibos matni")
        assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 5000


def test_launch_not_in_menus_but_command_works():
    """«🚀 Ishga tushirish» menyudan olib tashlangan (rahbar so'ragan) — /boshlash buyrug'i orqali ochiladi."""
    for role in ("rahbar", "oqituvchi", "moliya", "admin"):
        assert K.B_LAUNCH not in [b.text for row in K.staff_menu(role, False).keyboard for b in row]
    from app.bot import golive as G
    names = [h.callback.__name__ for h in G.router.message.handlers]
    assert "launch_menu" in names


async def test_celebrate_sends_personal_banner_to_each_staff(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(GL, "Session", sess)
    async with sess() as s:
        s.add_all([Staff(full_name="Aliyev Sardor", tg_id=1, roles="oqituvchi", current_role="oqituvchi", phone="+998900000001"),
                   Staff(full_name="Karimova Nodira", tg_id=2, roles="moliya", current_role="moliya", phone="+998900000002"),
                   Staff(full_name="Sarvar M", tg_id=3, roles="rahbar", current_role="rahbar", phone="+998900000003"),
                   Staff(full_name="Ulanmagan", tg_id=None, roles="admin", current_role="admin", phone="+998900000004")])
        await s.commit()
    got = []

    async def fake(bot, tg, png, caption, **kw):
        got.append((tg, len(png), caption))
        return True
    from app.bot import notify
    monkeypatch.setattr(notify, "send_card", fake)
    await GL._celebrate(object(), 3)
    assert sorted(g[0] for g in got) == [1, 2, 3]
    cap = {g[0]: g[2] for g in got}
    assert "Sardor" in cap[1] and "davomat" in cap[1].lower() and "kassa" in cap[2].lower() and all(len(c) <= 1024 for c in cap.values())
    await eng.dispose()


async def test_late_staff_get_banner_once_within_window(monkeypatch):
    from datetime import datetime, timedelta
    from app.db.models import Setting
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(GL, "Session", sess)
    got = []

    async def fake(bot, tg, png, caption, **kw):
        got.append(tg)
        return True
    from app.bot import notify
    monkeypatch.setattr(notify, "send_card", fake)
    async with sess() as s:
        st = Staff(full_name="Yangi Xodim", tg_id=9, roles="oqituvchi", current_role="oqituvchi", phone="+998900000009")
        s.add_all([st, Setting(key="sinov", value={"on": True})])
        await s.commit()
    assert not await GL.welcome_new_staff(object(), st)                 # sinov rejimi — yuborilmaydi
    async with sess() as s:
        (await s.get(Setting, "sinov")).value = {"on": False, "at": (datetime.now() - timedelta(days=2)).isoformat()}
        await s.commit()
    assert await GL.welcome_new_staff(object(), st)                      # 2 kun o'tgan — boradi
    assert not await GL.welcome_new_staff(object(), st)                  # ikkinchi marta — yo'q
    st2 = Staff(full_name="Kech Qolgan", tg_id=10, roles="admin", current_role="admin", phone="+998900000010")
    async with sess() as s:
        s.add(st2)
        (await s.get(Setting, "sinov")).value = {"on": False, "at": (datetime.now() - timedelta(days=5)).isoformat()}
        await s.commit()
    assert not await GL.welcome_new_staff(object(), st2)                 # muddat o'tgan
    assert got == [9]
    await eng.dispose()
