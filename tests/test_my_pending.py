from datetime import date

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot import keyboards as K
from app.bot.my_pending import build
from app.db.models import Base, Exam, Expense, Group, Murojaat, Payout, Staff, Test


@pytest.fixture
async def sess():
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(eng, expire_on_commit=False)
    await eng.dispose()


def test_menu_has_pending():
    for r in ("oqituvchi", "yordamchi"):
        assert K.B_PENDING in {b.text for row in K.staff_menu(r, False).keyboard for b in row}


async def test_empty_and_filled(sess):
    today = date(2026, 12, 8)
    async with sess() as s:
        t = Staff(full_name="U1", roles="oqituvchi", current_role="oqituvchi")
        o = Staff(full_name="U2", roles="oqituvchi", current_role="oqituvchi")
        s.add_all([t, o])
        await s.flush()
        g = Group(name="G1", days="toq", teacher_id=t.id)
        g2 = Group(name="G2", days="toq", teacher_id=o.id)
        s.add_all([g, g2])
        await s.flush()
        text, kb = await build(s, t, today)
        assert "joyida" in text and not kb
        ex = Exam(group_id=g.id, date=date(2026, 12, 10), week=date(2026, 12, 7), kind="test")
        ex2 = Exam(group_id=g.id, date=date(2026, 12, 11), week=date(2026, 12, 7), kind="test")
        s.add_all([ex, ex2])
        await s.flush()
        s.add_all([Test(group_id=g.id, exam_id=ex.id, topic="Kasr", status="korib", requested_by=t.id),
                   Test(group_id=g.id, topic="Ildiz", status="sorov", requested_by=t.id),
                   Test(group_id=g2.id, topic="Boshqa", status="korib", requested_by=o.id),
                   Murojaat(category="ustoz", to_staff_id=t.id, status="yangi", text="?"),
                   Payout(staff_id=t.id, kind="avans", amount=100000, month="2026-12", status="kutilmoqda"),
                   Expense(by_id=t.id, date=today, category="Qalam", amount=5000, status="kutilmoqda", source="kichik")])
        ex.test_id = None
        await s.commit()
        text, kb = await build(s, t, today)
    assert "ko'rib chiqishingiz kutilmoqda" in text and "rahbar hali yuklamagan" in text
    assert "test materiali so'ralmagan" in text and "1 ta ota-ona murojaati" in text
    assert "Avans" in text and "Xarajat" in text and "Boshqa" not in text
    assert len(kb) == 1 and kb[0][0].callback_data.startswith("trv:")
