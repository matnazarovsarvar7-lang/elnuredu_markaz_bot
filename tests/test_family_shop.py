"""Ota-ona/o'quvchi: reyting (boshqa o'quvchi ismisiz) va market buyurtmasi (faqat o'z farzandi uchun)."""
from datetime import date, time

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import family_api as F
from app import online_api as API
from app.bot import market as MK
from app.db.models import Base, Enrollment, Group, Order, Parent, Product, Staff, Student, StudentParent
from tests.test_goal import _init


class Bot:
    def __init__(self): self.sent = []
    async def send_message(self, chat_id, text, **kw): self.sent.append((chat_id, text))


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    monkeypatch.setattr(MK, "Session", sess)
    monkeypatch.setattr(F, "_today", lambda: date(2026, 12, 1))
    async with sess() as s:
        s.add(Staff(full_name="Moliya", tg_id=81, roles="moliya", current_role="moliya", phone="+998900000081"))
        g = Group(name="9-sinf", days="har", start_time=time(16, 0))
        a, c = Student(full_name="Ali Valiyev", coins=100), Student(full_name="Begona Bola", coins=500)
        p1, p2 = Parent(full_name="Ota", phone="+998900001111", tg_id=71), Parent(full_name="Boshqa", phone="+998900002222", tg_id=72)
        s.add_all([g, a, c, p1, p2, Product(name="Daftar", coins=50, stock=2), Product(name="Soat", coins=300, stock=1)])
        await s.flush()
        s.add_all([StudentParent(student_id=a.id, parent_id=p1.id), StudentParent(student_id=c.id, parent_id=p2.id)])
        for st in (a, c):
            s.add(Enrollment(student_id=st.id, group_id=g.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1)))
        await s.commit()
        ids = (a.id, c.id)
    app = web.Application()
    app["bot"] = Bot()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as cl:
        cl.sess, cl.bot, cl.ids = sess, app["bot"], ids
        yield cl
    await eng.dispose()


async def _p(cli, path, tg, **kw):
    return await (await cli.post(path, json={"init": _init(tg), **kw})).json()


async def test_rating_hides_others(cli):
    r = await _p(cli, "/o/api/fam/rate", 71)
    assert r["ok"] and len(r["items"]) == 1
    assert "Begona" not in str(r) and r["items"][0]["group"] == "9-sinf"
    assert not (await _p(cli, "/o/api/fam/rate", 999))["ok"]


async def test_unpaid_blocks_shop(cli, monkeypatch):
    monkeypatch.setattr(MK, "today", lambda: date(2026, 12, 10))         # 5-dekabrdan keyin to'lanmagan — xarid yopiq
    it = (await _p(cli, "/o/api/fam/shop", 71))["items"][0]
    assert ("to'lov" in it["block"] or "qarz" in it["block"]) and not any(p["ok"] for p in it["products"])
    assert not (await _p(cli, "/o/api/fam/order", 71, k=cli.ids[0], p=it["products"][0]["id"]))["ok"]


async def test_shop_and_order(cli, monkeypatch):
    async def free(s, stu): return None                # to'lov qilingan deb olamiz
    monkeypatch.setattr(MK, "market_block", free)
    a, c = cli.ids
    sh = await _p(cli, "/o/api/fam/shop", 71)
    it = sh["items"][0]
    assert it["kid"] == a and it["free"] == 100
    prods = {p["name"]: p for p in it["products"]}
    assert prods["Daftar"]["ok"] and not prods["Soat"]["ok"]
    assert "Begona" not in str(sh)
    assert not (await _p(cli, "/o/api/fam/order", 71, k=a, p=prods["Soat"]["id"]))["ok"]          # coin yetmaydi
    assert not (await _p(cli, "/o/api/fam/order", 71, k=c, p=prods["Daftar"]["id"]))["ok"]        # boshqa bola
    assert not (await _p(cli, "/o/api/fam/order", 999, k=a, p=prods["Daftar"]["id"]))["ok"]
    r = await _p(cli, "/o/api/fam/order", 71, k=a, p=prods["Daftar"]["id"])
    assert r["ok"] and r["coins"] == 50
    assert any(t == 81 for t, _ in cli.bot.sent)                                                  # moliyaga xabar
    after = (await _p(cli, "/o/api/fam/shop", 71))["items"][0]
    assert after["free"] == 50 and after["orders"][0]["name"] == "Daftar"
    async with cli.sess() as s:
        assert len((await s.execute(select(Order))).scalars().all()) == 1
