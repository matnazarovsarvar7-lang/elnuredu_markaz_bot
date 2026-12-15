"""Guruh narx qoidasi (prezident guruhi: 5–6-sinf → 200 000) va har o'quvchi uchun alohida PDF."""
from datetime import date, time

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import services as S
from app.db.models import Base, Enrollment, Group, Staff, Student


@pytest.fixture
async def sess(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    ss = async_sessionmaker(eng, expire_on_commit=False)
    import sys
    for n, m in list(sys.modules.items()):
        if n.startswith("app.") and hasattr(m, "Session"):
            monkeypatch.setattr(m, "Session", ss)
    return ss


def test_tier_for_pure():
    rule = {"grades": [5, 6], "tier": 1}
    assert S.tier_for(2, 5, rule) == 1 and S.tier_for(2, 6, rule) == 1
    assert S.tier_for(2, 7, rule) == 2 and S.tier_for(3, 10, rule) == 3
    assert S.tier_for(2, None, rule) == 2 and S.tier_for(2, 5, None) == 2


async def test_rule_applies_on_join_and_to_existing(sess):
    async with sess() as s:
        boss = Staff(full_name="R", tg_id=1, roles="rahbar", current_role="rahbar", phone="+998900000001")
        g, other = Group(name="Prezident", days="har", start_time=time(16, 0)), Group(name="Oddiy", days="har", start_time=time(16, 0))
        a, b, c = Student(full_name="A5", grade=5, tier=2), Student(full_name="B6", grade=6, tier=2), Student(full_name="C9", grade=9, tier=3)
        s.add_all([boss, g, other, a, b, c]); await s.flush()
        gid, oid = g.id, other.id
        # qoida yo'q — odatdagi narx
        assert await S.enrollment_tier(s, a, gid) == 2
        old = Enrollment(student=a, group=g, join_date=date(2026, 12, 1), registered_at=date(2026, 12, 1), tier=2)
        spec = Enrollment(student=b, group=g, join_date=date(2026, 12, 1), registered_at=date(2026, 12, 1), tier=2, price_override=250_000)
        s.add_all([old, spec]); await s.flush()
        await S.set_group_tier_rule(s, gid, {"grades": [5, 6], "tier": 1}, boss); await s.commit()
    async with sess() as s:
        a, b, c = [await s.get(Student, i) for i in (1, 2, 3)]
        assert await S.enrollment_tier(s, a, gid) == 1 and await S.enrollment_tier(s, b, gid) == 1
        assert await S.enrollment_tier(s, c, gid) == 3                       # 9-sinf — o'zgarmaydi
        assert await S.enrollment_tier(s, a, oid) == 2                       # boshqa guruhga ta'sir yo'q
        names = await S.apply_group_tier_rule(s, gid)
        assert names == ["A5"]                                                # istisno narxli B6 ga tegilmaydi
        e = await s.get(Enrollment, 1)
        e.group = await s.get(Group, gid); e.student = a
        assert await S.enrollment_fee(s, e, 2026, 12) == 200_000
        # boshqa guruhga ko'chganda toifa o'quvchining o'ziga qaytadi
        assert await S.transfer_tier(s, e, oid) == 2


async def test_print_pack_sends_one_pdf_per_student(monkeypatch):
    from app.bot import tests_flow as TFL

    class Bot:
        def __init__(self): self.docs, self.groups = [], []
        async def send_document(self, chat, doc, **kw): self.docs.append((chat, getattr(doc, "filename", None), kw.get("caption")))
        async def send_media_group(self, chat, media): self.groups.append([m.media.filename for m in media])

    bot = Bot()
    packs = [(f"Ali Vali {i}", b"%PDF") for i in range(1, 14)]            # 13 o'quvchi → albom 10 + 3
    await TFL.send_print_pack(bot, 7, packs, "9-guruh (A)", date(2026, 12, 15), 5, b"%PDF", "cap")
    assert [len(g) for g in bot.groups] == [10, 3]
    assert bot.groups[0][0] == "01_Ali_Vali_1_9-guruh_A_15.12_T5.pdf"
    assert len(bot.docs) == 1 and bot.docs[0][1].endswith("javob_varaqlari.pdf") and bot.docs[0][2] == "cap"
