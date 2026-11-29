"""Xarajat kiritish Mini App'da: chek yoki «chek yo'q», kichik kassa yetmasa rahbarga so'rov, ruxsatlar."""
import hashlib
from types import SimpleNamespace as NS

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import online_api as API
from app import upload_api as UP
from app.bot import finance as FN
from app.bot import vault as VT
from app.db.models import Base, Expense, KassaMove, Staff
from tests.test_goal import _init

JPG = b"\xff\xd8\xff\xe0" + b"E" * 200


class Bot:
    def __init__(self): self.sent = []
    async def send_photo(self, chat_id, photo, caption=None, **kw):
        if isinstance(photo, str):
            self.sent.append((chat_id, caption)); return
        uid = hashlib.md5(photo.data).hexdigest()[:10]
        return NS(message_id=5, photo=[NS(file_id="F" + uid, file_unique_id=uid)])
    async def send_message(self, chat_id, text, **kw): self.sent.append((chat_id, text))
    async def delete_message(self, chat_id, mid): pass


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    monkeypatch.setattr(FN, "Session", sess)
    monkeypatch.setattr(VT, "Session", sess)
    UP._tokens.clear(); UP._hits.clear()
    async with sess() as s:
        fin = Staff(full_name="Moliya", tg_id=51, roles="moliya", current_role="moliya", phone="+998900000051")
        boss = Staff(full_name="Rahbar", tg_id=52, roles="rahbar", current_role="rahbar", phone="+998900000052")
        adm = Staff(full_name="Admin", tg_id=53, roles="admin", current_role="admin", phone="+998900000053")
        s.add_all([fin, boss, adm]); await s.flush()
        await VT.ensure_started()
        s.add_all([KassaMove(kassa="rahbar", amount=1_000_000, kind="boshlang", by_id=boss.id),
                   KassaMove(kassa="kichik", amount=100_000, kind="boshlang", by_id=boss.id)])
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


async def _cat(cli):
    return (await _p(cli, "/o/api/fin/exp/info", 51))["cats"][0]


async def test_roles_and_info(cli):
    for tg in (53, 999):
        assert not (await _p(cli, "/o/api/fin/exp/info", tg))["ok"]
        assert not (await _p(cli, "/o/api/fin/exp", tg, cat="x", amount=1000, note="abc", nochek=True))["ok"]
    r = await _p(cli, "/o/api/fin/exp/info", 51)
    assert r["petty"] == 100_000 and r["cats"] and r["boss"] is None            # moliya rahbar kassasini ko'rmaydi
    r = await _p(cli, "/o/api/fin/exp/info", 52)
    assert r["boss"] == 1_000_000


async def test_within_petty_with_receipt(cli):
    cat = await _cat(cli)
    up = await (await cli.post("/o/api/up", data=JPG, headers={"X-Init": _init(51), "Content-Type": "image/jpeg"})).json()
    r = await _p(cli, "/o/api/fin/exp", 51, cat=cat, amount=40_000, note="Qog'oz oldik", token=up["token"])
    assert r["ok"] and r["status"] == "tasdiq" and r["left"] == 100_000
    async with cli.sess() as s:
        e = (await s.execute(select(Expense))).scalar_one()
        assert e.receipt_file_id and e.source == "kichik" and e.status == "tasdiq"


async def test_over_petty_asks_boss(cli):
    cat = await _cat(cli)
    r = await _p(cli, "/o/api/fin/exp", 51, cat=cat, amount=150_000, note="Printer ta'miri", nochek=True)
    assert r["ok"] and r["status"] == "kutilmoqda" and r["need"] == 50_000
    assert any(c == 52 and "yetmayapti" in t for c, t in cli.bot.sent)          # rahbarga so'rov
    async with cli.sess() as s:
        assert (await s.execute(select(Expense))).scalar_one().status == "kutilmoqda"


async def test_validation(cli):
    cat = await _cat(cli)
    base = {"cat": cat, "amount": 1000, "note": "yaxshi izoh"}
    assert not (await _p(cli, "/o/api/fin/exp", 51, **base))["ok"]                       # chek ham, «chek yo'q» ham yo'q
    assert not (await _p(cli, "/o/api/fin/exp", 51, **{**base, "note": "a"}, nochek=True))["ok"]
    assert not (await _p(cli, "/o/api/fin/exp", 51, **{**base, "cat": "Yo'q turi"}, nochek=True))["ok"]
    assert not (await _p(cli, "/o/api/fin/exp", 51, **{**base, "amount": 0}, nochek=True))["ok"]
    assert not (await _p(cli, "/o/api/fin/exp", 51, **{**base, "amount": 300_000_000}, nochek=True))["ok"]
    assert not (await _p(cli, "/o/api/fin/exp", 51, **base, token="yolg'on"))["ok"]       # begona token
    up = await (await cli.post("/o/api/up", data=JPG, headers={"X-Init": _init(52), "Content-Type": "image/jpeg"})).json()
    assert not (await _p(cli, "/o/api/fin/exp", 51, **base, token=up["token"]))["ok"]    # boshqa odamning tokeni
    async with cli.sess() as s:
        assert (await s.execute(select(Expense))).first() is None


async def test_boss_direct_from_own_cash(cli):
    cat = await _cat(cli)
    r = await _p(cli, "/o/api/fin/exp", 52, cat=cat, amount=200_000, note="Ijara qismi", nochek=True)
    assert r["ok"] and r["status"] == "tasdiq"
    async with cli.sess() as s:
        e = (await s.execute(select(Expense))).scalar_one()
        assert e.source == "asosiy" and e.approved_by is not None
    too = await _p(cli, "/o/api/fin/exp", 52, cat=cat, amount=5_000_000, note="Katta xarajat", nochek=True)
    assert not too["ok"] and "yetarli emas" in too["error"].lower()                      # kassadan ortiq chiqmaydi
