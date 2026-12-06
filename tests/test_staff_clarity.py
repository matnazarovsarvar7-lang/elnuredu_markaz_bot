"""Xodim kun yakunida aynan nima bajarilmaganini ko'radi; muddati o'tgan vazifalar arxivga o'tadi."""
from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot import coach as CO
from app.bot import manage as MG
from app.db.models import Base, Group, Staff, Task


class Bot:
    def __init__(self): self.sent = []
    async def send_message(self, chat_id, text, **kw): self.sent.append((chat_id, text))


async def test_missed_lists_concrete_items():
    st = Staff(id=1, full_name="Ustoz", roles="oqituvchi", current_role="oqituvchi")
    g = Group(id=5, name="9-sinf", teacher_id=1, start_time=time(16), end_time=time(17))
    c = CO.Ctx(date(2026, 12, 7), gall={5: g})
    c.teach = [(g, None)]
    m = CO.missed_for(st, c)
    assert any("9-sinf" in x and "davomat" in x for x in m) and any("uy vazifasi" in x for x in m)
    assert "bajarilmadi" in CO.report_block(([], [], m)).lower() and "9-sinf" in CO.report_block(([], [], m))
    assert "barcha ishlar bajarildi" in CO.missed_block([])


async def test_old_overdue_tasks_are_archived_and_reopenable(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(MG, "Session", sess)
    monkeypatch.setattr(MG, "today", lambda: date(2026, 12, 7))
    import app.bot.coach as COm
    monkeypatch.setattr(COm, "Session", sess)
    async with sess() as s:
        boss = Staff(full_name="Rahbar", tg_id=1, roles="rahbar", current_role="rahbar")
        x = Staff(full_name="Admin", tg_id=2, roles="admin", current_role="admin")
        s.add_all([boss, x]); await s.flush()
        s.add_all([Task(staff_id=x.id, created_by=boss.id, text="eski", due=date(2026, 11, 10)),
                   Task(staff_id=x.id, created_by=boss.id, text="yaqin", due=date(2026, 12, 4))])
        await s.commit()
    sent = []

    async def fake_send(bot, tg, text, **kw): sent.append((tg, text))
    monkeypatch.setattr(MG, "send", fake_send)
    await MG.tasks_job(Bot())
    async with sess() as s:
        st = {t.text: t.status for t in (await s.execute(select(Task))).scalars()}
    assert st == {"eski": "otgan", "yaqin": "ochiq"}
    assert any(tg == 1 and "arxivga" in txt for tg, txt in sent)
    await eng.dispose()


async def test_report_has_done_partial_missed():
    st = Staff(id=1, full_name="Ustoz", roles="oqituvchi", current_role="oqituvchi")
    g1 = Group(id=5, name="A", teacher_id=1, start_time=time(16), end_time=time(17))
    g2 = Group(id=6, name="B", teacher_id=1, start_time=time(18), end_time=time(19))

    class L: confirmed_at = datetime(2026, 12, 7, 17, 5); homework_at = datetime(2026, 12, 7, 17, 6); id = 1
    c = CO.Ctx(date(2026, 12, 7), gall={5: g1, 6: g2})
    c.teach = [(g1, L()), (g2, None)]
    ok, part, bad = CO.report_for(st, c)
    assert any("A — davomat" in x for x in ok) and any("B — davomat belgilanmagan" in x for x in bad)
    txt = CO.report_block((ok, part, bad))
    assert "Bajarildi" in txt and "Bajarilmadi" in txt
