"""Yordamchini biriktirish / almashtirish / boshqa xodimga o'tkazish."""
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot import delegate as D
from app.db.models import Base, Group, Staff


@pytest.fixture
async def env(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    Sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(D, "Session", Sess)
    sent = []

    async def fake_send(bot, tg, text, **k):
        sent.append((tg, text))
    monkeypatch.setattr(D, "send", fake_send)
    async with Sess() as s:
        boss = Staff(full_name="Boss", roles="rahbar", current_role="rahbar", tg_id=1)
        t1 = Staff(full_name="Ustoz1", roles="oqituvchi", current_role="oqituvchi", tg_id=2)
        a1 = Staff(full_name="Yord1", roles="yordamchi", current_role="yordamchi", tg_id=3)
        t2 = Staff(full_name="Ustoz2", roles="oqituvchi", current_role="oqituvchi", tg_id=4)
        s.add_all([boss, t1, a1, t2])
        await s.flush()
        g1 = Group(name="G1", days="toq", teacher_id=t1.id, assistant_id=a1.id, delegated={"attendance": True})
        g2 = Group(name="G2", days="juft", teacher_id=t1.id, assistant_id=a1.id)
        s.add_all([g1, g2])
        await s.commit()
        ids = dict(boss=boss.id, t1=t1.id, a1=a1.id, t2=t2.id, g1=g1.id, g2=g2.id)

    async def who(s, tg):
        return SimpleNamespace(staff=await s.get(Staff, {1: ids["boss"], 2: ids["t1"]}[tg]))
    monkeypatch.setattr(D.S, "who_by_tg", who)
    yield Sess, ids, sent


class Call:
    def __init__(self, data, tg=1):
        self.data, self.from_user = data, SimpleNamespace(id=tg)
        self.message = SimpleNamespace(edit_text=self._e, answer=self._e)
        self.bot = None
        self.out = []

    async def _e(self, text, **k):
        self.out.append(text)

    async def answer(self, *a, **k):
        self.out.append(("ans", a))


async def test_replace_assistant_with_teacher_grants_role(env):
    Sess, ids, sent = env
    c = Call(f"dgs:{ids['g1']}:{ids['t2']}")
    await D.assist_set(c, None)
    async with Sess() as s:
        g = await s.get(Group, ids["g1"])
        t2 = await s.get(Staff, ids["t2"])
        assert g.assistant_id == ids["t2"] and g.delegated == {"attendance": True}
        assert "yordamchi" in t2.role_list()
    assert {x[0] for x in sent} == {4, 3}


async def test_remove_assistant_clears_delegation(env):
    Sess, ids, _ = env
    await D.assist_set(Call(f"dgs:{ids['g1']}:0"), None)
    async with Sess() as s:
        g = await s.get(Group, ids["g1"])
        assert g.assistant_id is None and not g.delegated


async def test_teacher_cannot_assist_own_group(env):
    Sess, ids, _ = env
    c = Call(f"dgs:{ids['g1']}:{ids['t1']}")
    await D.assist_set(c, None)
    async with Sess() as s:
        assert (await s.get(Group, ids["g1"])).assistant_id == ids["a1"]


async def test_move_all_groups_to_other_staff(env):
    Sess, ids, sent = env
    c = Call(f"dgm:{ids['a1']}:{ids['t2']}")
    await D.assist_move_pick(c)
    async with Sess() as s:
        for k in ("g1", "g2"):
            assert (await s.get(Group, ids[k])).assistant_id == ids["t2"]
    assert any("G1" in t for _, t in sent)


async def test_only_boss_or_teacher(env):
    Sess, ids, _ = env
    c = Call(f"dgs:{ids['g1']}:0", tg=2)      # Ustoz1 o'z guruhida — mumkin
    await D.assist_set(c, None)
    async with Sess() as s:
        assert (await s.get(Group, ids["g1"])).assistant_id is None
    c = Call(f"dgm:{ids['a1']}:{ids['t2']}", tg=2)   # o'tkazish faqat rahbar
    await D.assist_move_pick(c)
    async with Sess() as s:
        assert (await s.get(Group, ids["g2"])).assistant_id == ids["a1"]
