"""Nur chegirmasi, tugma ranglari va xabar qolipi."""
from datetime import timedelta

import pytest
from aiogram.types import InlineKeyboardButton as IB, InlineKeyboardMarkup as IM
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import seat_pay as SP
from app.bot import online as O
from app.bot import style
from app.db.models import Base, Moc, MocSeat, NurTx, ServiceSale, Setting
from app.logic import moc as M
from app.logic import nur as N
from app.logic import onboard as OB
from tests.test_goal import _cfg


@pytest.fixture
async def sess():
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(eng, expire_on_commit=False)
    await eng.dispose()


async def _seat(s, bal=100, price=50000, on=True):
    now = O.now()
    m = Moc(kind="moc", title="MOC", spec=M.PRESETS["ms"][1], date=now.date(), status="tayyor", meta=_cfg(now + timedelta(days=1)), keys={}, price=price)
    s.add(m)
    await s.flush()
    z = MocSeat(moc_id=m.id, name="Vali", tg_id=901, code="a", token="t")
    s.add_all([z, NurTx(tg_id=901, amount=bal, kind="invite_by", ref="1", reason="x")])
    if on:
        s.add(Setting(key="nur_cfg", value={"rate": 100, "max_pct": 10}))
    await s.flush()
    return m, z


def test_quote_limits():
    on = {"rate": 100, "max_pct": 10}
    assert N.quote({**on, "rate": 0}, 100, 50000) is None and N.quote({**on, "max_pct": 0}, 100, 50000) is None
    assert N.quote(on, 100, 50000) == {"n": 50, "som": 5000} and N.quote(on, 7, 50000) == {"n": 7, "som": 700}
    assert N.quote(on, 100, 0) is None and N.quote(on, 0, 50000) is None and N.quote(on, 100, 500) is None
    assert N.clamp("max_pct", 100) is None                                    # tekin qilib bo'lmaydi


async def test_discount_off_until_boss_sets_values(sess):
    async with sess() as s:
        m, z = await _seat(s, on=False)
        assert await N.spend(s, 901, m, z) is None and SP.due(m, z) == 50000 and await N.balance(s, 901) == 100


async def test_spend_once_and_return(sess):
    async with sess() as s:
        m, z = await _seat(s)
        assert await N.spend(s, 901, m, z) == {"n": 50, "som": 5000}
        assert await N.spend(s, 901, m, z) is None and await N.balance(s, 901) == 50
        assert SP.due(m, z) == 45000 and not SP.is_paid(m, z)
        assert await N.unspend(s, z) and not await N.unspend(s, z)
        assert await N.balance(s, 901) == 100 and SP.due(m, z) == 50000
        assert await N.spend(s, 901, m, z)                                    # qaytarib olgach yana ishlatsa bo'ladi
        z.online = {**N.copy.deepcopy(z.online), "receipt": "f"}
        assert await N.offer(s, 901, m, z) is None


async def test_real_amount_recorded_once(sess):
    async with sess() as s:
        m, z = await _seat(s)
        await N.spend(s, 901, m, z)
        assert await SP.record(s, m, z, "karta", None, "onlayn_chek") == 45000
        assert await SP.record(s, m, z, "karta", None, "onlayn_chek") is None
        assert [x.amount for x in (await s.execute(select(ServiceSale))).scalars()] == [45000] and SP.is_paid(m, z)


@pytest.mark.parametrize("status,paid,left", [("bekor", 45000, 100), ("bekor", 0, 100), ("yakun", 0, 100), ("yakun", 45000, 50), ("tayyor", 0, 50)])
async def test_refund_unused(sess, status, paid, left):
    async with sess() as s:
        m, z = await _seat(s)
        await N.spend(s, 901, m, z)
        m.status, z.paid = status, paid
        await N.refund_unused(s, m)
        await N.refund_unused(s, m)
        assert await N.balance(s, 901) == left


async def test_two_friends_of_one_inviter_can_erase(sess):
    async with sess() as s:
        s.add(Setting(key="nur_inv:901", value={"list": [950, 951]}))
        for f in (950, 951):
            s.add_all([Setting(key=f"nur_ref:{f}", value={"by": 901}), NurTx(tg_id=901, amount=30, kind="invite_by", ref=str(f), reason=f"Do'st {f}")])
        await s.commit()
        for f in (950, 951):
            await OB.erase(s, f)
            await s.commit()
        assert await N.balance(s, 901) == 60 and not any("95" in x.reason for x in (await s.execute(select(NurTx))).scalars())


@pytest.mark.parametrize("text,want", [
    ("✅ Tasdiqlash", "success"), ("✅ Ha", "success"), ("✅ Ha, o'chirish", "danger"), ("❌ Rad etish", "danger"), ("🗑 O'chirish", "danger"),
    ("❌ Bekor qilish", "danger"), ("✅ Fizika", None), ("❌ Aliyev Vali", None), ("✅ Hasanov Ali", None), ("✅ Halimova", None),
    ("❌ Radjabov Ali", None), ("✅ Tasdiqov Ali", None), ("📚 O'quv yo'li", None), ("", None)])
def test_button_colour(text, want):
    assert style.style_of(text) == want


async def test_colour_reaches_telegram_and_source_kept():
    from aiogram.methods import SendMessage
    kb, got = IM(inline_keyboard=[[IB(text="✅ Tasdiqlash", callback_data="a"), IB(text="Boshqa", callback_data="b")]]), []

    async def send(bot, m): got.append(m)
    await style.Colors()(send, None, SendMessage(chat_id=1, text="x", reply_markup=kb))
    r = got[0].model_dump(exclude_none=True)["reply_markup"]["inline_keyboard"][0]
    assert r[0]["style"] == "success" and "style" not in r[1] and getattr(kb.inline_keyboard[0][0], "style", None) is None


def test_message_layout():
    assert style.xabar("✅", "To'lov", "Ali <b> · 9-A", "100 000 so'm", ["Oy: dekabr", ""], "Rahmat") == \
        "✅ <b>To'lov</b>\nAli &lt;b&gt; · 9-A\n\n<b>100 000 so'm</b>\nOy: dekabr\n\nRahmat"
    assert style.xabar("✅", "Tayyor") == "✅ <b>Tayyor</b>"
