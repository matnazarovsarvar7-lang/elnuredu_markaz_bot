"""Dars eslatmalari: 10 daqiqa oldin va «Dars tugadi» bosilmagan; bir marta; web havola."""
from datetime import date, datetime, time

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import services as S
from app.bot import lesson_nudge as LN
from app.config import settings
from app.db.models import Base, Group, Setting, Staff

D = date(2026, 12, 1)


@pytest.fixture
async def sess(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    mk = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(LN, "Session", mk)
    async with mk() as s:
        t = Staff(full_name="Ustoz", tg_id=2, roles="oqituvchi", current_role="oqituvchi", phone="+998900000002")
        g = Group(name="9-sinf", days="har", start_time=time(16, 0), end_time=time(17, 30), teacher=t)
        s.add_all([t, g]); await s.commit()
    yield mk
    await eng.dispose()


def at(h, m):
    return datetime(2026, 12, 1, h, m, tzinfo=LN.TZ)


async def test_soon_once(sess):
    assert await LN.due(at(15, 30)) == []
    got = await LN.due(at(15, 52))
    assert [(k, tg, n) for k, tg, n, _ in got] == [("soon", 2, "9-sinf")]
    assert await LN.due(at(15, 53)) == []            # bir marta


async def test_end_nudge_only_if_confirmed_and_not_ended(sess):
    assert await LN.due(at(17, 52)) == []            # davomat olinmagan — bu eslatma emas
    async with sess() as s:
        g = (await s.get(Group, 1))
        les = await S.get_or_create_lesson(s, g.id, D)
        les.confirmed_at = datetime(2026, 12, 1, 16, 5)
        await s.commit()
    got = await LN.due(at(17, 52))
    assert [k for k, *_ in got] == ["end"]
    assert await LN.due(at(17, 55)) == []


async def test_not_sent_in_test_mode(sess):
    async with sess() as s:
        s.add(Setting(key="sinov", value={"on": True})); await s.commit()
    assert await LN.due(at(15, 52)) == []


def test_att_url(monkeypatch):
    monkeypatch.setattr(settings, "print_host", "x.example")
    assert LN.att_url("bot", 7) == "https://x.example/o/s?b=bot&att=7"
    assert LN.att_url("", 7) == "https://x.example/o/s?att=7"
