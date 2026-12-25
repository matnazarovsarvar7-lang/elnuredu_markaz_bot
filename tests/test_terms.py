"""Shartlar va rozilik: ism yoki raqam olinadigan har yo'l oldidan so'raladi, rozilikdan keyin odam to'xtagan joyidan davom etadi."""
from datetime import datetime, timedelta

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, Chat, Message, User
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot import guest, handlers, leads, olymp, online, onboard
from app.bot import terms as BT
from app.db.models import Base, Moc, Setting, Staff, WebSession
from app.logic import moc as M
from app.logic import onboard as OB
from app.logic import terms as T
from tests.test_goal import _cfg, _init
from tests.test_site import ROZI, confirm, env, post                                      # noqa: F401


class TgBot:
    """aiogram metodlarini yozib oladi."""
    id = 1

    def __init__(self):
        self.out = []

    async def __call__(self, method, *a, **k):
        self.out.append(method)
        return True

    async def set_chat_menu_button(self, *a, **k): pass


@pytest.fixture
async def tg(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    for m in (BT, handlers, onboard, online, leads, guest, olymp):
        monkeypatch.setattr(m, "Session", sess)

    async def uname(bot): return "test_bot"
    monkeypatch.setattr(onboard, "_uname", uname)
    bot, u, chat = TgBot(), User(id=7, is_bot=False, first_name="Vali"), Chat(id=7, type="private")
    st = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=7, user_id=7))

    class X:
        db, state = sess, st

        async def say(self, text, fn=handlers.start):
            m = Message(message_id=1, date=datetime.now(), chat=chat, from_user=u, text=text).as_(bot)
            bot.out.clear()
            await (fn(m, st, bot) if fn is handlers.start else fn(m, st))
            return [getattr(x, "text", None) or getattr(x, "caption", None) or "" for x in bot.out]

        async def tap(self, data):
            m = Message(message_id=2, date=datetime.now(), chat=chat, from_user=User(id=1, is_bot=True, first_name="b"), text="x").as_(bot)
            c = CallbackQuery(id="1", from_user=u, chat_instance="1", message=m, data=data).as_(bot)
            bot.out.clear()
            if data.startswith("rzok:"):
                await BT.ok(c, st, bot)
            elif data.startswith("rz:"):
                await BT.pick(c)
            elif data == "rzno":
                await BT.no(c, st)
            elif data == "obw:apply":
                await onboard.apply(c, st)
            else:
                await onboard.go(c, st)
            return [getattr(x, "text", None) or getattr(x, "caption", None) or "" for x in bot.out]

        def buttons(self):
            kb = [x.reply_markup for x in bot.out if getattr(x, "reply_markup", None)][-1]
            return [b.callback_data for r in kb.inline_keyboard for b in r]

        async def rozi(self):
            async with sess() as s:
                return await T.get(s, 7)
    yield X()
    await eng.dispose()


async def _exam(tg):
    st = online.now() + timedelta(days=3)
    async with tg.db() as s:
        m = Moc(kind="moc", title="Ochiq MOC", spec=M.PRESETS["ms"][1], date=st.date(), status="tayyor", meta={**_cfg(st), "public": True}, keys={}, price=0)
        s.add(m)
        await s.commit()
        return m.id


async def test_exam_link_waits_for_consent(tg):
    mid = await _exam(tg)
    assert any("Davom etishdan oldin" in x for x in await tg.say(f"/start o{mid}"))
    assert await tg.state.get_state() is None                                    # ism hali so'ralmadi
    assert any("Avval" in x for x in await tg.tap(f"rzok:0:o{mid}")) and not await tg.rozi()      # katak belgilanmagan
    await tg.tap(f"rz:v:o{mid}")
    assert f"rzok:v:o{mid}" in tg.buttons() and not await tg.rozi()               # katakning o'zi rozilik emas
    out = await tg.tap(f"rzok:v:o{mid}")
    assert any("Ochiq MOC" in x for x in out) and await tg.state.get_state() == online.Reg.name.state
    assert (await tg.rozi())["yosh"] == "vasiy"
    assert any("Ochiq MOC" in x for x in await tg.say(f"/start o{mid}"))          # ikkinchi marta so'ralmaydi


async def test_start_and_apply(tg):
    assert any("Boshlaymizmi" in x for x in await tg.say("/start"))
    assert any("Davom etishdan oldin" in x for x in await tg.tap("obw:go"))
    out = await tg.tap("rzno")
    assert any("Tushunarli" in x for x in out) and not await tg.rozi()
    assert any("Davom etishdan oldin" in x for x in await tg.tap("obw:apply"))
    assert "rzok:0:apply" in tg.buttons()
    assert any("Davom etishdan oldin" in x for x in await tg.say("ariza", leads.apply_button))
    assert any("Ism va familiyangizni" in x for x in await tg.tap("rzok:k:new")) and await tg.state.get_state() == onboard.Ob.name.state
    async with tg.db() as s:
        await OB.save(s, 7, "Aliyev Vali", "+998900000000")
        await s.commit()
    assert any("Kim o'qiydi" in x for x in await tg.tap("obw:apply")) and "apw:me" in tg.buttons()


async def test_old_profile_asked_once_and_staff_never(tg):
    async with tg.db() as s:
        await OB.save(s, 7, "Aliyev Vali", "+998900000000")
        await s.commit()
    assert any("Davom etishdan oldin" in x for x in await tg.say("/start"))
    assert any("Aliyev Vali" in x for x in await tg.tap("rzok:k:"))               # rozilikdan keyin kabinet
    assert any("Aliyev Vali" in x for x in await tg.say("/start"))
    async with tg.db() as s:
        await OB.erase(s, 7)
        s.add(Staff(full_name="Xodim", tg_id=7, roles="admin", current_role="admin", phone="+998900000001"))
        await s.commit()
    assert await tg.rozi() is None and not await BT.needs(7)


async def test_site_needs_consent(env):                                          # noqa: F811
    async with TestClient(TestServer(env.app)) as c:
        for bad in ({}, {"v": T.VERSION}, {"v": T.VERSION, "rozi": "x"}, {"v": 0, "rozi": "katta"}):
            assert (await post(c, "login/start", **bad))[1].get("terms")
        _, r = await post(c, "terms")
        assert r["v"] == T.VERSION and len(r["data"]) == len(T.DATA)
        _, r = await post(c, "login/init", init=_init(55))
        assert r["status"] == "terms" and (await post(c, "me"))[1]["user"] is None
        async with env.db() as s:                                                # rozilikkacha hech narsa saqlanmaydi
            assert not (await s.execute(select(func.count(WebSession.id)))).scalar()
        _, r = await post(c, "login/start", v=T.VERSION, rozi="vasiy")
        await confirm(env.db, r["link"], 55)
        assert (await post(c, "login/poll"))[1]["status"] == "ok" and (await post(c, "me"))[1]["user"]["terms"]
        async with env.db() as s:
            v = await T.get(s, 55)
            assert v["yosh"] == "vasiy" and v["joy"] == "sayt"
            await s.delete(await s.get(Setting, T.key(55)))                      # yangi shartlardan oldin kirgan odam
            await s.commit()
        assert not (await post(c, "me"))[1]["user"]["terms"]
        for path, d in (("step", dict(code="m2-104", kind="dars")), ("run/start", dict(kind="test", ref="m2-104"))):
            code, r = await post(c, path, **d)
            assert code == 403 and r["terms"]
        await post(c, "terms", **ROZI)
        assert (await post(c, "step", code="m2-104", kind="dars"))[0] == 200
        assert (await post(c, "login/init", init=_init(55)))[1]["status"] == "ok"  # rozilik bor: Telegram ichida darhol kiradi


def test_text_fits_and_names_everything():
    x = T.full_text()
    assert len(x) < 4096 and len(BT.SHORT) < 1500
    for w in ("Telefon", "Telegram ID", "cheki", "Maktab", "Rasmingiz", "kanaliga", "/ochir", "vasiy"):
        assert w in x
