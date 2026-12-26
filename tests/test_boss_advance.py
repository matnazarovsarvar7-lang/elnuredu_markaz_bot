"""Rahbar so'rovsiz va chegarasiz avans beradi: hamma xodim ro'yxatda, kassada yetmasa ogohlantirib yozadi."""
from datetime import datetime
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import boss_api as BA
from app.bot import boss_pay as BP
from app.bot import pin as PN
from app.bot import salary as SAL
from app.bot import vault as V
from app.db.models import Base, Payout, Setting, Staff

LATE = datetime(2026, 12, 27, 12, 0)       # 25-sanadan keyin: xodim o'zi so'ray olmaydi


@pytest.fixture
async def env(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    for mod in (SAL, BP, PN):
        monkeypatch.setattr(mod, "Session", sess)
    monkeypatch.setattr(BA.OA, "Session", sess)
    monkeypatch.setattr(SAL, "now", lambda: LATE)
    sent = []

    async def fake_send(bot, tg, text, **kw):
        sent.append((tg, text))
    monkeypatch.setattr(SAL, "send", fake_send)

    async def user(req):
        return req.body, 1
    monkeypatch.setattr(BA.OA, "_cab_user", user)
    async with sess() as s:
        s.add_all([Staff(full_name="Rahbar", tg_id=1, roles="rahbar", current_role="rahbar", phone="+998900000001"),
                   Staff(full_name="Ustoz", tg_id=2, roles="oqituvchi", current_role="oqituvchi", phone="+998900000002")])
        await s.commit()
    return sess, sent


async def _kassa(sess, monkeypatch, amount):
    async def bal(s):
        paid = sum((await s.execute(select(Payout.amount).where(Payout.method == "naqd"))).scalars())
        return amount - paid
    monkeypatch.setattr(V, "boss_balance", bal)
    monkeypatch.setattr(V, "card_balance", bal)


async def test_no_staff_limits_for_boss(env, monkeypatch):
    sess, sent = env
    await _kassa(sess, monkeypatch, 10_000_000)
    assert (await SAL.request_advance(object(), 2, 100_000)).get("err")          # xodimga chegara joyida
    for _ in range(3):                                                         # 2 martadan ko'p, hech narsa topilmagan
        assert (await SAL.give_advance(object(), 1, 2, 900_000, "naqd")).get("ok")
    async with sess() as s:
        ps = list((await s.execute(select(Payout))).scalars())
    assert len(ps) == 3 and all(p.status == "berildi" and p.month == "2026-12" for p in ps)
    assert [t for t, _ in sent] == [2, 2, 2]


async def test_short_cash_warns_then_force(env, monkeypatch):
    sess, _ = env
    await _kassa(sess, monkeypatch, 100_000)

    async def post(**kw):
        import json
        r = await BA.avans(NS(body=kw, app={"bot": object()}))
        return json.loads(r.text)
    r = await post(sid=2, amount=500_000, method="naqd")
    assert not r["ok"] and r["short"] and "yetarli emas" in r["error"]
    async with sess() as s:
        assert not list((await s.execute(select(Payout))).scalars())             # ogohlantirishda hech narsa yozilmaydi
    assert (await post(sid=2, amount=500_000, method="naqd", force=True))["ok"]
    async with sess() as s:
        assert (await s.execute(select(Payout.amount))).scalar_one() == 500_000
        s.add(Setting(key="pin_1", value={"h": PN._h("1234", 1)}))
        await s.commit()
    PN._ok.pop(1, None)
    r = await post(sid=2, amount=2_000_000, method="naqd", force=True)            # force PINni chetlab o'tmaydi
    assert not r["ok"] and r["pin"]
    assert not (await post(sid=2, amount=5_000_000_000, method="naqd", force=True, pin="1234"))["ok"]


async def test_bot_flow(env, monkeypatch):
    sess, _ = env
    await _kassa(sess, monkeypatch, 0)
    out = []

    class C:
        def __init__(self, data):
            self.data, self.from_user, self.message = data, NS(id=1), self
            self.html_text = "savol"

        async def answer(self, text=None, reply_markup=None, **kw):
            out.append((text, reply_markup))

        async def edit_text(self, text, reply_markup=None):
            out.append((text, reply_markup))
    text, kb = await BP.render(1)
    assert any(b.callback_data == "bpy:av" for row in kb.inline_keyboard for b in row)
    await BP.advance_pick(C("bpy:av"))
    assert [b.callback_data for row in out[-1][1].inline_keyboard for b in row] == ["avg:2"]
    await SAL.av_give(C("avgy:2:300000:naqd"), None, object())
    assert "minusga" in out[-1][0]
    force = out[-1][1].inline_keyboard[0][0].callback_data
    await SAL.av_give(C(force), None, object())
    assert "berildi" in out[-1][0]
    async with sess() as s:
        assert (await s.execute(select(Payout.amount))).scalar_one() == 300_000
