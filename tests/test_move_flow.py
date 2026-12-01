"""Guruhga ko'chirish: tanlangan guruhdan keyin sana o'zi qo'yiladi va darrov tasdiq ekrani chiqadi."""
from datetime import date, time

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot import status as ST
from app.db.models import Base, Enrollment, Group, Staff, Student


class Msg:
    def __init__(self):
        self.text, self.kb = None, None

    async def edit_text(self, text, reply_markup=None, **kw):
        self.text, self.kb = text, reply_markup


class CB:
    def __init__(self, data):
        self.data, self.message, self.from_user = data, Msg(), type("U", (), {"id": 1})()
        self.alert = None

    async def answer(self, text=None, show_alert=False):
        if show_alert:
            self.alert = text


async def test_pick_group_shows_confirm_with_default_date(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(ST, "Session", sess)
    monkeypatch.setattr(ST, "today", lambda: date(2026, 12, 1))          # seshanba
    async with sess() as s:
        g1 = Group(name="Matematika toq", days="toq", start_time=time(15, 0))
        g2 = Group(name="Matematika juft", days="juft", start_time=time(16, 0))
        st = Student(full_name="Ali Valiyev"); s.add_all([g1, g2, st]); await s.flush()
        e = Enrollment(student_id=st.id, group_id=g1.id, join_date=date(2026, 11, 3), registered_at=date(2026, 11, 3))
        s.add(e); await s.commit()
        eid, gid2 = e.id, g2.id
    c = CB(f"mv:{eid}")
    await ST.mv_groups(c)
    labels = [b.text for row in c.message.kb.inline_keyboard for b in row]
    assert any("Matematika juft · juft · 16:00" in x for x in labels)
    c = CB(f"mvg:{eid}:{gid2}")
    await ST.mv_pick_group(c)                                             # sana so'ralmaydi
    assert c.message.text and "Matematika juft" in c.message.text and "dan" in c.message.text
    datas = [b.callback_data for row in c.message.kb.inline_keyboard for b in row]
    assert any(d.startswith(f"mvy:{eid}:{gid2}:") for d in datas)          # «✅ Ko'chirish» bitta bosishda
    assert f"mvk:{eid}:{gid2}" in datas                                   # «Boshqa kun» ixtiyoriy
    await eng.dispose()
