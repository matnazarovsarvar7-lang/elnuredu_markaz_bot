"""Qatnashchi «Ma'lumotlarim»: ko'rish, ism to'g'rilash, o'chirish; faqat o'zining ma'lumoti."""
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import online_api as API
from app.db.models import Base, Setting
from tests.test_goal import _init


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    async with sess() as s:
        s.add_all([Setting(key="prof:5", value={"name": "Ali Valiyev", "phone": "+998901234567", "consent_at": "2026-11-20T10:00:00"}),
                   Setting(key="goal:5", value={"exam": "moc"}), Setting(key="prac:5:1", value={}), Setting(key="prac:5:2", value={}),
                   Setting(key="prof:6", value={"name": "Boshqa Kishi", "phone": "+998907654321"}),
                   Setting(key="goal:6", value={"exam": "moc"})])
        await s.commit()
    app = web.Application()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess = sess
        yield c
    await eng.dispose()


async def _p(cli, path, tg, **kw):
    return await (await cli.post(path, json={"init": _init(tg), **kw})).json()


async def test_data_masks_phone(cli):
    r = await _p(cli, "/o/api/me/data", 5)
    assert r["ok"] and r["name"] == "Ali Valiyev" and r["phone_tail"] == "4567" and r["practice"] == 2
    assert "+998901234567" not in str(r) and r["consent"] == "2026-11-20"
    assert (await cli.post("/o/api/me/data", json={})).status == 403


async def test_rename_and_erase_only_own(cli):
    assert not (await _p(cli, "/o/api/me/name", 5, name="X"))["ok"]
    assert (await _p(cli, "/o/api/me/name", 5, name="Ali Karimov"))["name"] == "Ali Karimov"
    assert not (await _p(cli, "/o/api/me/erase", 5))["ok"]                 # tasdiqsiz o'chmaydi
    r = await _p(cli, "/o/api/me/erase", 5, confirm=True)
    assert r["ok"] and r["deleted"] >= 4
    async with cli.sess() as s:
        keys = {x.key for x in (await s.execute(select(Setting))).scalars()}
    assert keys == {"prof:6", "goal:6"}                                    # boshqaning ma'lumoti joyida
    assert (await _p(cli, "/o/api/me/data", 5))["has_profile"] is False
