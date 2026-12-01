"""Xodim → rahbarga murojaat: yuborish, rahbar ko'rishi/javobi, ota-ona turlariga aralashmasligi."""
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot import keyboards as K
from app.bot import murojaat as M
from app.db.models import Base, Murojaat, Staff


class Bot:
    pass


@pytest.fixture
async def env(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    mk = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(M, "Session", mk)
    sent = []

    async def fake_send(bot, tg, text, **kw):
        sent.append((tg, text))
    monkeypatch.setattr(M, "send", fake_send)
    async with mk() as s:
        s.add_all([Staff(full_name="Rahbar", tg_id=1, roles="rahbar", current_role="rahbar", phone="+998900000001"),
                   Staff(full_name="Ustoz", tg_id=2, roles="oqituvchi", current_role="oqituvchi", phone="+998900000002")])
        await s.commit()
    yield mk, sent
    await eng.dispose()


async def test_staff_writes_boss_answers(env):
    mk, sent = env
    r = await M.submit_staff_murojaat(Bot(), 2, "Proyektor ishlamayapti")
    assert r["ok"] and r["sent"] == 1
    assert sent and sent[0][0] == 1 and "Ustoz" in sent[0][1] and "Proyektor" in sent[0][1]
    async with mk() as s:
        boss = await s.get(Staff, 1)
        mine = (await s.execute(select(Murojaat).where(M._mine(boss)))).scalars().all()
        assert len(mine) == 1 and mine[0].category == "xodim"
        teacher = await s.get(Staff, 2)
        assert not (await s.execute(select(Murojaat).where(M._mine(teacher)))).first()      # boshqa xodim ko'rmaydi
    assert (await M.answer_murojaat(Bot(), 2, r["id"], "Tuzatamiz"))["err"]               # o'qituvchi javob bera olmaydi
    assert (await M.answer_murojaat(Bot(), 1, r["id"], "Tuzatamiz"))["ok"]
    assert any(tg == 2 and "Tuzatamiz" in t for tg, t in sent)                            # javob xodimga boradi


async def test_boss_cannot_write_and_empty_rejected(env):
    assert (await M.submit_staff_murojaat(Bot(), 1, "x"))["err"]
    assert (await M.submit_staff_murojaat(Bot(), 2, "  "))["err"]
    assert (await M.submit_staff_murojaat(Bot(), 99, "x"))["err"]


def test_not_offered_to_parents():
    assert "xodim" not in M.PARENT_CATS and "xodim" in M.CATS
    assert K.B_TOBOSS in K.staff_menu("oqituvchi", False).keyboard[-1][0].text or any(
        b.text == K.B_TOBOSS for r in K.staff_menu("oqituvchi", False).keyboard for b in r)
    assert not any(b.text == K.B_TOBOSS for r in K.staff_menu("rahbar", False).keyboard for b in r)
