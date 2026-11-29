"""Kabinet 7A: Nur (do'st taklifi)."""
from datetime import datetime, timedelta

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import online_api as API
from app.bot import cabinet as CAB
from app.bot import online as O
from app.config import settings
from app.db.models import Base, Moc, MocSeat, NurTx, Setting
from app.logic import moc as M
from app.logic import nur as N
from tests.test_goal import _cfg, _init
from tests.test_story import FakeBot

SPEC = M.PRESETS["ms"][1]
RES = {"total": 50.0, "total_max": 75, "level": "C", "rank": 1, "sections": []}


def test_clamp_and_mask():
    assert N.clamp("invite_bonus", "30") == 30 and N.clamp("invite_bonus", "1001") is None
    assert N.clamp("invite_bonus", "x") is None and N.clamp("monthly_cap", -1) is None and N.clamp("monthly_cap", 0) == 0
    assert N.mask("Ali Karimov Aliyevich") == "Ali K." and N.mask("Ali") == "Ali" and N.mask(None) == "Do'st"
    assert N.ref_link("bot", 7) == "https://t.me/bot?start=i7" and N.ref_link("", 7) == ""


@pytest.fixture
async def env(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    CAB._UNAME.clear()
    now = O.now()
    async with sess() as s:
        m1 = Moc(kind="moc", title="MOC №1", spec=SPEC, date=(now - timedelta(days=3)).date(), status="yakun",
                 meta=_cfg(now - timedelta(days=3, hours=3)), keys={}, price=0)
        at = Moc(kind="moc", title="Attestatsiya", spec=SPEC, date=(now - timedelta(days=3)).date(), status="yakun",
                 meta={**_cfg(now - timedelta(days=3, hours=3)), "attest": True}, keys={}, price=0)
        s.add_all([m1, at])
        await s.flush()
        # taklif qiluvchi 901 ning o'rni bor
        s.add(MocSeat(moc_id=m1.id, name="Taklif Qiluvchi", tg_id=901, code="a", token="t", result=RES))
        await s.commit()
        ids = {"m": m1.id, "at": at.id}
    yield sess, ids, now
    await eng.dispose()


async def _friend(sess, ids, tg, name="Ali Karimov", moc="m", result=True, absent=False):
    async with sess() as s:
        s.add(MocSeat(moc_id=ids[moc], name=name, tg_id=tg, code=f"f{tg}", token="t", result=RES if result else None, absent=absent))
        await s.commit()


async def test_register_ref_rules(env):
    sess, ids, _ = env
    async with sess() as s:
        assert not await N.register_ref(s, 901, 901)                        # o'zini taklif qilib bo'lmaydi
        assert not await N.register_ref(s, 901, 902)                        # o'rni bor — yangi emas
        assert await N.register_ref(s, 950, 901)
        assert not await N.register_ref(s, 950, 902)                        # faqat birinchi havola
        assert (await s.get(Setting, "nur_ref:950")).value["by"] == 901
        assert (await s.get(Setting, "nur_inv:901")).value["list"] == [950]


async def test_award_once_to_both_after_result(env):
    sess, ids, now = env
    async with sess() as s:
        await N.register_ref(s, 950, 901)
    await _friend(sess, ids, 950, result=False)
    async with sess() as s:
        assert await N.award(s, ids["m"]) == []                              # natija yo'q — bonus yo'q
    async with sess() as s:
        z = (await s.execute(select(MocSeat).where(MocSeat.tg_id == 950))).scalars().one()
        z.result = RES
        await s.commit()
    async with sess() as s:
        ev = await N.award(s, ids["m"])
        assert sorted((e["tg"], e["amount"]) for e in ev) == [(901, 30), (950, 30)]
    async with sess() as s:
        assert await N.award(s, ids["m"]) == []                              # ikkinchi marta yozilmaydi
        assert await N.balance(s, 901) == 30 and await N.balance(s, 950) == 30


async def test_award_skips_absent_attest_and_zero_bonus(env):
    sess, ids, _ = env
    async with sess() as s:
        await N.register_ref(s, 950, 901)
        await N.register_ref(s, 951, 901)
    await _friend(sess, ids, 950, absent=True)
    await _friend(sess, ids, 951, moc="at")
    async with sess() as s:
        assert await N.award(s, ids["m"]) == [] and await N.award(s, ids["at"]) == []
    async with sess() as s:
        s.add(Setting(key="nur_cfg", value={"invite_bonus": 0}))
        await s.commit()
    await _friend(sess, ids, 952)
    async with sess() as s:
        await N.register_ref(s, 953, 901)
    async with sess() as s:
        assert await N.award(s, ids["m"]) == []                              # bonus 0 — o'chirilgan


async def test_monthly_cap_pays_friend_but_not_inviter(env):
    sess, ids, _ = env
    async with sess() as s:
        s.add(Setting(key="nur_cfg", value={"monthly_cap": 1}))
        await s.commit()
        await N.register_ref(s, 950, 901)
        await N.register_ref(s, 951, 901)
    await _friend(sess, ids, 950)
    await _friend(sess, ids, 951)
    async with sess() as s:
        ev = await N.award(s, ids["m"])
    by = [e for e in ev if e["kind"] == "invite_by"]
    to = [e for e in ev if e["kind"] == "invite_to"]
    assert len(by) == 1 and len(to) == 2
    async with sess() as s:
        assert await N.balance(s, 901) == 30
        ov = await N.overview(s, 901, "bot")
    assert sorted(f["state"] for f in ov["friends"]) == ["bonus", "cap"]


async def test_overview_states_and_privacy(env):
    sess, ids, _ = env
    async with sess() as s:
        await N.register_ref(s, 950, 901)
        await N.register_ref(s, 951, 901)
    await _friend(sess, ids, 951, name="Vali Soliyev", result=False)
    async with sess() as s:
        ov = await N.overview(s, 901, "bot")
    assert [(f["name"], f["state"]) for f in ov["friends"]] == [("Do'st", "joined"), ("Vali S.", "reg")]
    assert ov["link"] == "https://t.me/bot?start=i901" and ov["balance"] == 0 and ov["bonus"] == 30


async def test_cfg_clamps_bad_values(env):
    sess, _, _ = env
    async with sess() as s:
        s.add(Setting(key="nur_cfg", value={"invite_bonus": 99999, "monthly_cap": "x"}))
        await s.commit()
        assert await N.cfg(s) == N.DEFAULT


# ---------------- API ----------------
@pytest.fixture
async def cli(env):
    sess, ids, now = env
    app = web.Application()
    app["bot"] = FakeBot()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess, c.ids = sess, ids
        yield c


async def _p(c, path, uid=901, **kw):
    r = await c.post(path, json={"init": _init(uid), **kw})
    return r.status, await r.json()


async def test_api_nur_view_and_home_balance(cli):
    async with cli.sess() as s:
        s.add(NurTx(tg_id=901, amount=30, kind="invite_by", ref="950", reason="Do'stingiz Ali K. imtihonni tugatdi"))
        await s.commit()
    st, d = await _p(cli, "/o/api/nur")
    assert st == 200 and d["balance"] == 30 and d["link"] == "https://t.me/elnur_test_bot?start=i901"
    assert d["history"][0]["amount"] == 30
    st, d = await _p(cli, "/o/api/home")
    assert d["nur"] == 30


async def test_api_nur_closed_to_outsiders(cli):
    st, d = await _p(cli, "/o/api/nur", uid=999)
    assert st == 403 and not d["ok"]
    r = await cli.post("/o/api/nur", json={"init": "hash=0&auth_date=1"})
    assert r.status == 403


async def test_other_users_nur_not_visible(cli):
    await _friend(cli.sess, cli.ids, 777)
    async with cli.sess() as s:
        s.add(NurTx(tg_id=901, amount=30, kind="invite_by", ref="1", reason="x"))
        await s.commit()
    st, d = await _p(cli, "/o/api/nur", uid=777)
    assert d["balance"] == 0 and d["history"] == []


# ---------------- bot tomoni ----------------
async def test_register_invite_skips_staff_and_notify(env, monkeypatch):
    from app.bot import nur as NB
    from app.db.models import Staff
    sess, ids, _ = env
    monkeypatch.setattr(NB, "Session", sess)
    async with sess() as s:
        s.add(Staff(full_name="Xodim", phone="+998900000001", tg_id=960, roles="oqituvchi", current_role="oqituvchi", active=True))
        await s.commit()
    await NB.register_invite(960, 901)                       # xodim — qayd etilmaydi
    await NB.register_invite(950, 901)                       # yangi odam — qayd etiladi
    await NB.register_invite(950, 902)                       # ikkinchi havola e'tiborsiz
    async with sess() as s:
        assert await s.get(Setting, "nur_ref:960") is None
        assert (await s.get(Setting, "nur_ref:950")).value["by"] == 901
    await _friend(sess, ids, 950)
    bot = FakeBot()
    sent = []

    async def send_message(tg, text):
        sent.append((tg, text))
    bot.send_message = send_message
    await NB.award_and_notify(bot, ids["m"])
    assert sorted(t for t, _ in sent) == [901, 950] and all("+30 Nur" in x for _, x in sent)
    sent.clear()
    await NB.award_and_notify(bot, ids["m"])                 # qayta chaqirilsa xabar ham, bonus ham takrorlanmaydi
    assert sent == []


async def test_notify_survives_blocked_user(env):
    from app.bot import nur as NB
    bot = FakeBot()

    async def boom(tg, text):
        raise RuntimeError("blocked")
    bot.send_message = boom
    await NB.notify(bot, [{"tg": 1, "amount": 30, "kind": "invite_by", "friend": 2}])       # xato ko'tarmaydi


async def test_only_boss_is_allowed(env, monkeypatch):
    from app.bot import nur as NB
    from app.db.models import Staff
    sess, _, _ = env
    monkeypatch.setattr(NB, "Session", sess)
    async with sess() as s:
        s.add_all([Staff(full_name="R", phone="+998900000002", tg_id=970, roles="rahbar", current_role="rahbar", active=True),
                   Staff(full_name="M", phone="+998900000003", tg_id=971, roles="moliya", current_role="moliya", active=True)])
        await s.commit()
        assert await NB._boss(s, 970) is not None
        assert await NB._boss(s, 971) is None and await NB._boss(s, 999) is None
