"""Kassani topshirish Mini App'da: faqat moliya, bankka kvitansiya shart, bekor qilish, rahbarga xabar."""
import time

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import online_api as API
from app import upload_api as UP
from app.bot import cash as CS, vault as VT
from app.db.models import Base, CashHandover, Staff
from tests.test_goal import _init


class Bot:
    def __init__(self): self.sent = []
    async def send_message(self, chat_id, text, **kw): self.sent.append((chat_id, text))
    async def send_photo(self, chat_id, photo, caption=None, **kw): self.sent.append((chat_id, caption))


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    monkeypatch.setattr(CS, "Session", sess)
    monkeypatch.setattr(VT, "Session", sess)
    UP._tokens.clear()

    async def _exp(s): return 5_000_000
    monkeypatch.setattr(CS, "expected_cash", _exp)
    async with sess() as s:
        s.add_all([Staff(full_name="Moliya", tg_id=51, roles="moliya", current_role="moliya", phone="+998900000051"),
                   Staff(full_name="Moliya Ikki", tg_id=54, roles="moliya", current_role="moliya", phone="+998900000054"),
                   Staff(full_name="Rahbar", tg_id=52, roles="rahbar", current_role="rahbar", phone="+998900000052"),
                   Staff(full_name="Admin", tg_id=53, roles="admin", current_role="admin", phone="+998900000053")])
        await s.commit()
    app = web.Application()
    app["bot"] = Bot()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess, c.bot = sess, app["bot"]
        yield c
    await eng.dispose()


async def _p(cli, path, tg, **kw):
    return await (await cli.post(path, json={"init": _init(tg), **kw})).json()


async def test_only_finance(cli):
    for tg in (52, 53, 999):
        assert not (await _p(cli, "/o/api/fin/ho/info", tg))["ok"]
        assert not (await _p(cli, "/o/api/fin/ho/send", tg, amount=1000, to="rahbar"))["ok"]
    assert (await _p(cli, "/o/api/fin/ho/info", 51))["ok"]


async def test_send_to_boss_and_cancel(cli):
    assert not (await _p(cli, "/o/api/fin/ho/send", 51, amount=0, to="rahbar"))["ok"]
    assert not (await _p(cli, "/o/api/fin/ho/send", 51, amount=5000, to="boshqa"))["ok"]
    r = await _p(cli, "/o/api/fin/ho/send", 51, amount=2_000_000, to="rahbar")
    assert r["ok"]
    assert any(c == 52 for c, _ in cli.bot.sent)                      # rahbarga tasdiq so'rovi
    info = await _p(cli, "/o/api/fin/ho/info", 51)
    assert [h["amount"] for h in info["pending"]] == [2_000_000]
    assert (await _p(cli, "/o/api/fin/ho/info", 54))["pending"] == []  # boshqa moliyachi ko'rmaydi
    hid = info["pending"][0]["id"]
    assert not (await _p(cli, "/o/api/fin/ho/cancel", 54, id=hid))["ok"]   # boshqaning topshirishi
    assert (await _p(cli, "/o/api/fin/ho/cancel", 51, id=hid))["ok"]
    assert not (await _p(cli, "/o/api/fin/ho/cancel", 51, id=hid))["ok"]   # ikki marta emas
    async with cli.sess() as s:
        assert (await s.execute(select(CashHandover))).scalar_one().status == "rad"


async def test_bank_needs_receipt(cli):
    assert not (await _p(cli, "/o/api/fin/ho/send", 51, amount=1_000_000, to="bank"))["ok"]
    UP._tokens["T1"] = {"tg": 51, "fid": "F1", "uid": "u1", "exp": time.time() + 600}
    assert not (await _p(cli, "/o/api/fin/ho/send", 54, amount=1_000_000, to="bank", token="T1"))["ok"]  # boshqa odam tokeni
    UP._tokens["T1"] = {"tg": 51, "fid": "F1", "uid": "u1", "exp": time.time() + 600}
    assert (await _p(cli, "/o/api/fin/ho/send", 51, amount=1_000_000, to="bank", token="T1"))["ok"]
    async with cli.sess() as s:
        h = (await s.execute(select(CashHandover))).scalar_one()
        assert h.to_kind == "bank" and h.receipt_file_id == "F1"


async def test_cannot_send_more_than_cash(cli):
    r = await _p(cli, "/o/api/fin/ho/send", 51, amount=6_000_000, to="rahbar")
    assert not r["ok"] and "ko'p" in r["error"]
