"""O'tgan kun davomati: o'qituvchi ruxsat so'raydi, rahbar ruxsat beradi, davomat kiritiladi; rahbar to'g'ridan-to'g'ri kiritadi."""
from datetime import date, datetime, time

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import late_api
from app import online_api as API
from app.bot import attwatch as AW
from app.bot import late_att as L
from app.db.models import Attendance, Base, Enrollment, Group, Lesson, Setting, Staff, Student
from tests.test_goal import _init


class Bot:
    def __init__(self): self.sent = []
    async def send_message(self, chat_id, text, **kw): self.sent.append((chat_id, text, kw.get("reply_markup")))


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    import sys
    for _n, _m in list(sys.modules.items()):
        if _n.startswith("app.") and hasattr(_m, "Session"):
            monkeypatch.setattr(_m, "Session", sess)
    from app.db import session as DS
    monkeypatch.setattr(DS, "Session", sess)
    monkeypatch.setattr(AW, "now", lambda: datetime(2026, 12, 4, 10, 0, tzinfo=AW.TZ))
    monkeypatch.setattr(L, "now", AW.now)
    async with sess() as s:
        boss = Staff(full_name="Rahbar", tg_id=1, roles="rahbar", current_role="rahbar", phone="+998900000001")
        tea = Staff(full_name="Ustoz", tg_id=3, roles="oqituvchi", current_role="oqituvchi", phone="+998900000003")
        oth = Staff(full_name="Boshqa", tg_id=4, roles="oqituvchi", current_role="oqituvchi", phone="+998900000004")
        s.add_all([boss, tea, oth]); await s.flush()
        g = Group(name="9-sinf", days="har", start_time=time(16, 0), teacher=tea)
        s.add(g); await s.flush()
        for n in ("Ali", "Bobur"):
            st = Student(full_name=n); s.add(st); await s.flush()
            s.add(Enrollment(student=st, group=g, join_date=date(2026, 12, 1), registered_at=date(2026, 12, 1)))
        await s.commit()
        gid = g.id
    app = web.Application()
    app["bot"] = Bot()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess, c.bot, c.gid = sess, app["bot"], gid
        yield c
    await eng.dispose()


async def _p(cli, path, tg, **kw):
    return await (await cli.post("/o/api/st/late/" + path, json={"init": _init(tg), **kw})).json()


async def test_teacher_needs_permission_then_enters(cli):
    day = "2026-12-02"
    lst = await _p(cli, "list", 3)
    assert lst["ok"] and any(x["day"] == day and x["can_ask"] and not x["can_enter"] for x in lst["items"])
    assert not (await _p(cli, "list", 4))["items"]                                   # boshqa o'qituvchi ko'rmaydi
    assert not (await _p(cli, "open", 3, g=cli.gid, day=day))["ok"]                  # ruxsatsiz ochib bo'lmaydi
    assert not (await _p(cli, "request", 3, g=cli.gid, day=day, reason="x"))["ok"]   # sabab yo'q
    assert not (await _p(cli, "request", 4, g=cli.gid, day=day, reason="telefon o'chdi"))["ok"]
    assert (await _p(cli, "request", 3, g=cli.gid, day=day, reason="telefon o'chdi"))["ok"]
    assert any(c == 1 and "so'rovi" in t for c, t, _ in cli.bot.sent)                # rahbarga ✅/❌ bilan bordi
    assert not (await _p(cli, "request", 3, g=cli.gid, day=day, reason="yana"))["ok"]  # takror
    assert not (await _p(cli, "decide", 3, g=cli.gid, day=day, ok=True))["ok"]       # o'qituvchi o'ziga ruxsat berolmaydi
    assert (await _p(cli, "decide", 1, g=cli.gid, day=day, ok=True))["ok"]
    assert any(c == 3 and "ruxsat berildi" in t for c, t, _ in cli.bot.sent)
    r = await _p(cli, "open", 3, g=cli.gid, day=day)
    assert r["ok"] and len(r["rows"]) == 2
    marks = {str(r["rows"][0]["e"]): "y", str(r["rows"][1]["e"]): "k"}
    s = await _p(cli, "save", 3, g=cli.gid, day=day, marks=marks)
    assert s["ok"] and s["counts"]["y"] == 1
    async with cli.sess() as db:
        les = (await db.execute(select(Lesson).where(Lesson.date == date(2026, 12, 2)))).scalar_one()
        assert les.confirmed_at and len((await db.execute(select(Attendance))).scalars().all()) == 2
        assert (await db.get(Setting, f"attreq:{cli.gid}:{day}")).value["st"] == "kiritildi"
    assert not (await _p(cli, "save", 3, g=cli.gid, day=day, marks=marks))["ok"]    # ikkinchi marta mumkin emas
    assert all(x["day"] != day for x in (await _p(cli, "list", 3))["items"])


async def test_boss_enters_directly_and_rejected_stays_closed(cli):
    day = "2026-12-03"
    lst = await _p(cli, "list", 1)
    assert lst["boss"] and any(x["day"] == day and x["can_enter"] for x in lst["items"])
    assert (await _p(cli, "request", 3, g=cli.gid, day="2026-12-01", reason="unutibman"))["ok"]
    assert (await _p(cli, "decide", 1, g=cli.gid, day="2026-12-01", ok=False))["ok"]
    assert not (await _p(cli, "open", 3, g=cli.gid, day="2026-12-01"))["ok"]        # rad — yopiq
    assert any(x["state"] == "rad" and x["can_ask"] for x in (await _p(cli, "list", 3))["items"])   # qayta so'rash mumkin
    r = await _p(cli, "save", 1, g=cli.gid, day=day, marks={})
    assert r["ok"] and r["counts"]["k"] == 2                                          # belgilanmagan — «keldi»
    assert not (await _p(cli, "open", 1, g=cli.gid, day="2026-12-04"))["ok"]        # bugun — odatdagi yo'l bilan
    assert not (await _p(cli, "open", 1, g=cli.gid, day="2026-11-30"))["ok"]        # 1-dekabrdan oldin
    async with cli.sess() as db:
        db.add(Setting(key="closed_2026-12", value={"x": 1})); await db.commit()
    assert not (await _p(cli, "open", 1, g=cli.gid, day="2026-12-02"))["ok"]        # oy yopilgan
