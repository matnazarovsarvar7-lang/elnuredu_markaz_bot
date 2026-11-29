"""Admin/rahbar arizalari Mini App'da: faqat admin va rahbar, bot bilan bir xil servis."""
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import online_api as API
from app.bot import leads as LB
from app.db.models import Base, Lead, Staff
from tests.test_goal import _init


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    monkeypatch.setattr(LB, "Session", sess)
    async with sess() as s:
        s.add_all([Staff(full_name="Admin", tg_id=41, roles="admin", current_role="admin", phone="+998900000041"),
                   Staff(full_name="Rahbar", tg_id=42, roles="rahbar", current_role="rahbar", phone="+998900000042"),
                   Staff(full_name="Moliya", tg_id=43, roles="moliya", current_role="moliya", phone="+998900000043"),
                   Lead(child_name="Yangi Bola", phone="+998901112233", subject="Matematika", status="yangi"),
                   Lead(child_name="Yopilgan", phone="+998901112244", status="rad")])
        await s.commit()
    app = web.Application()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess = sess
        yield c
    await eng.dispose()


async def _p(cli, path, tg, **kw):
    return await (await cli.post(path, json={"init": _init(tg), **kw})).json()


async def test_only_admin_and_boss(cli):
    for tg in (43, 999):
        assert not (await _p(cli, "/o/api/off/leads", tg))["ok"]
        assert not (await _p(cli, "/o/api/off/lead", tg, id=1, st="rad"))["ok"]
    assert (await cli.post("/o/api/off/leads", json={})).status == 403
    for tg in (41, 42):
        r = await _p(cli, "/o/api/off/leads", tg)
        assert r["ok"] and [x["name"] for x in r["items"]] == ["Yangi Bola"]      # yopilgani ro'yxatda yo'q


async def test_status_flow_and_validation(cli):
    r = await _p(cli, "/o/api/off/leads", 41)
    lid = r["items"][0]["id"]
    assert not (await _p(cli, "/o/api/off/lead", 41, id=lid, st="yangi"))["ok"]
    assert not (await _p(cli, "/o/api/off/lead", 41, id=lid, st="zzz"))["ok"]
    assert not (await _p(cli, "/o/api/off/lead", 41, id=99999, st="rad"))["ok"]
    assert (await _p(cli, "/o/api/off/lead", 41, id=lid, st="boglanildi"))["ok"]
    r = await _p(cli, "/o/api/off/leads", 42)
    assert r["items"][0]["st"] == "boglanildi"                                  # hali ochiq
    assert (await _p(cli, "/o/api/off/lead", 42, id=lid, st="oquvchi"))["ok"]
    r = await _p(cli, "/o/api/off/leads", 41)
    assert r["items"] == [] and r["month_conv"] == 1


async def test_add_lead(cli):
    p = "/o/api/off/lead/new"
    assert not (await _p(cli, p, 43, name="Yangi Bola Ikki", phone="+998901112299"))["ok"]      # moliya qo'sha olmaydi
    assert not (await _p(cli, p, 41, name="X", phone="+998901112299"))["ok"]                     # qisqa ism
    assert not (await _p(cli, p, 41, name="Yangi Bola Ikki", phone="123"))["ok"]                 # noto'g'ri raqam
    assert not (await _p(cli, p, 41, name="Takror Bola", phone="+998901112233"))["ok"]           # ochiq ariza bor
    r = await _p(cli, p, 41, name="Yangi Bola Ikki", phone="+998 90 111 22 99", subject="Fizika")
    assert r["ok"]
    items = (await _p(cli, "/o/api/off/leads", 42))["items"]
    assert "Yangi Bola Ikki" in [x["name"] for x in items]
    assert not (await _p(cli, p, 42, name="Yana Bola", phone="+998901112299"))["ok"]            # endi bu raqam ham ochiq
    assert (await _p(cli, "/o/api/off/lead/subjects", 41))["ok"]
