"""O'qituvchi davomati Mini App'da: faqat o'z guruhi, bir marta, adminga xabar, bot bilan bir xil servis."""
from datetime import date, time

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import family_api as F
from app import online_api as API
from app.bot import handlers as H
from app.db.models import Attendance, Base, Enrollment, Group, Lesson, Staff, Student
from tests.test_goal import _init


class Bot:
    def __init__(self): self.sent = []
    async def send_message(self, chat_id, text, **kw): self.sent.append((chat_id, text))


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    monkeypatch.setattr(H, "Session", sess)
    monkeypatch.setattr(F, "_today", lambda: date(2026, 12, 1))
    async with sess() as s:
        t1 = Staff(full_name="Ustoz Bir", tg_id=11, roles="oqituvchi", current_role="oqituvchi", phone="+998900000011")
        t2 = Staff(full_name="Ustoz Ikki", tg_id=12, roles="oqituvchi", current_role="oqituvchi", phone="+998900000012")
        ad = Staff(full_name="Admin Bir", tg_id=13, roles="admin", current_role="admin", phone="+998900000013")
        s.add_all([t1, t2, ad]); await s.flush()
        g1 = Group(name="Mening", days="har", start_time=time(16, 0), teacher_id=t1.id)
        g2 = Group(name="Boshqaniki", days="har", start_time=time(17, 0), teacher_id=t2.id)
        a, b = Student(full_name="Ali Valiyev"), Student(full_name="Bobur Karimov")
        s.add_all([g1, g2, a, b]); await s.flush()
        for st, g in ((a, g1), (b, g1)):
            s.add(Enrollment(student_id=st.id, group_id=g.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1)))
        await s.commit()
        gids = (g1.id, g2.id)
    app = web.Application()
    app["bot"] = Bot()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess, c.bot, c.g = sess, app["bot"], gids
        yield c
    await eng.dispose()


async def _p(cli, path, tg, **kw):
    return await (await cli.post(path, json={"init": _init(tg), **kw})).json()


async def test_only_own_group_and_staff(cli):
    g1, g2 = cli.g
    assert (await _p(cli, "/o/api/st/att/open", 11, g=g1))["ok"]
    assert not (await _p(cli, "/o/api/st/att/open", 11, g=g2))["ok"]      # boshqa ustozning guruhi
    assert not (await _p(cli, "/o/api/st/att/open", 13, g=g1))["ok"]      # admin davomat olmaydi
    assert not (await _p(cli, "/o/api/st/att/open", 999, g=g1))["ok"]
    r = await cli.post("/o/api/st/att/save", json={"g": g1, "marks": {}})
    assert r.status == 403                                                # Telegramsiz


async def test_save_once_and_notify_admin(cli):
    g1, _ = cli.g
    o = await _p(cli, "/o/api/st/att/open", 11, g=g1)
    assert [x["name"] for x in o["rows"]] == ["Ali Valiyev", "Bobur Karimov"] and all(x["m"] == "k" for x in o["rows"])
    assert "phone" not in str(o) and "+998" not in str(o)
    ali, bob = o["rows"][0]["e"], o["rows"][1]["e"]
    assert not (await _p(cli, "/o/api/st/att/save", 11, g=g1, marks={"x": "k"}))["ok"]   # buzuq kalit
    r = await _p(cli, "/o/api/st/att/save", 11, g=g1, marks={ali: "y", bob: "l", 99999: "y"})
    assert r["ok"] and r["counts"] == {"k": 0, "l": 1, "y": 1}
    assert any(c == 13 and "Ali Valiyev" in t for c, t in cli.bot.sent)  # admin kelmaganni biladi
    again = await _p(cli, "/o/api/st/att/save", 11, g=g1, marks={ali: "k", bob: "k"})
    assert not again["ok"] and "allaqachon" in again["error"]             # ikkinchi marta o'tmaydi
    o2 = await _p(cli, "/o/api/st/att/open", 11, g=g1)
    assert o2["done"] and {x["m"] for x in o2["rows"]} == {"y", "l"}
    async with cli.sess() as s:
        assert len((await s.execute(select(Attendance))).scalars().all()) == 2


async def test_missing_marks_default_to_present_and_bad_values(cli):
    g1, _ = cli.g
    o = await _p(cli, "/o/api/st/att/open", 11, g=g1)
    ali = o["rows"][0]["e"]
    r = await _p(cli, "/o/api/st/att/save", 11, g=g1, marks={ali: "zzz"})
    assert r["ok"] and r["counts"] == {"k": 2, "l": 0, "y": 0}            # noto'g'ri qiymat e'tiborsiz, qolgani «keldi»
    assert not any(c == 13 for c, _ in cli.bot.sent)


async def test_cancelled_lesson_blocked(cli):
    g1, _ = cli.g
    async with cli.sess() as s:
        s.add(Lesson(group_id=g1, date=date(2026, 12, 1), cancelled=True)); await s.commit()
    r = await _p(cli, "/o/api/st/att/save", 11, g=g1, marks={})
    assert not r["ok"] and "bekor" in r["error"].lower()
