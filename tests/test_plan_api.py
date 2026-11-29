"""Dars bekor qilish, qo'shimcha dars va davomatni tuzatish — Mini App va bot bir xil servis."""
from datetime import date, datetime, time

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import family_api as F
from app import online_api as API
from app.bot import extra as EX, fixes as FX
from app.db.models import Attendance, Base, Enrollment, Group, Lesson, Parent, Staff, Student, StudentParent
from tests.test_goal import _init

TODAY = date(2026, 12, 1)


class Bot:
    def __init__(self): self.sent = []
    async def send_message(self, chat_id, text, **kw): self.sent.append((chat_id, text))


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    for m in (API, EX, FX):
        monkeypatch.setattr(m, "Session", sess)
    monkeypatch.setattr(F, "_today", lambda: TODAY)
    monkeypatch.setattr(EX, "today", lambda: TODAY)
    monkeypatch.setattr(FX, "today", lambda: TODAY)
    async with sess() as s:
        t1 = Staff(full_name="Ustoz Bir", tg_id=11, roles="oqituvchi", current_role="oqituvchi", phone="+998900000011")
        t2 = Staff(full_name="Ustoz Ikki", tg_id=12, roles="oqituvchi", current_role="oqituvchi", phone="+998900000012")
        bo = Staff(full_name="Rahbar", tg_id=14, roles="rahbar", current_role="rahbar", phone="+998900000014")
        s.add_all([t1, t2, bo]); await s.flush()
        g1 = Group(name="Mening", days="har", start_time=time(16, 0), teacher_id=t1.id)
        g2 = Group(name="Boshqaniki", days="har", start_time=time(17, 0), teacher_id=t2.id)
        a = Student(full_name="Ali Valiyev")
        s.add_all([g1, g2, a]); await s.flush()
        e = Enrollment(student_id=a.id, group_id=g1.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1))
        par = Parent(full_name="Ota", phone="+998900000098", tg_id=77)
        s.add_all([e, par]); await s.flush()
        s.add(StudentParent(student_id=a.id, parent_id=par.id))
        today_l = Lesson(group_id=g1.id, date=TODAY, confirmed_at=datetime(2026, 12, 1, 16, 5))
        old_l = Lesson(group_id=g1.id, date=date(2026, 11, 30), confirmed_at=datetime(2026, 11, 30, 16, 5))
        s.add_all([today_l, old_l]); await s.flush()
        s.add_all([Attendance(lesson_id=today_l.id, enrollment_id=e.id, mark="k"),
                   Attendance(lesson_id=old_l.id, enrollment_id=e.id, mark="k")])
        await s.commit()
        ids = {"g1": g1.id, "g2": g2.id, "e": e.id, "today": today_l.id, "old": old_l.id}
    app = web.Application()
    app["bot"] = Bot()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess, c.bot, c.ids = sess, app["bot"], ids
        yield c
    await eng.dispose()


async def _p(cli, path, tg, **kw):
    return await (await cli.post(path, json={"init": _init(tg), **kw})).json()


async def test_cancel_request_and_boss_decision(cli):
    g1, g2 = cli.ids["g1"], cli.ids["g2"]
    assert not (await _p(cli, "/o/api/st/cancel", 11, g=g1, day="2026-12-03", reason=""))["ok"]
    assert not (await _p(cli, "/o/api/st/cancel", 11, g=g2, day="2026-12-03", reason="Kasal"))["ok"]   # boshqa guruh
    assert not (await _p(cli, "/o/api/st/cancel", 11, g=g1, day="2026-12-06", reason="Kasal"))["ok"]   # yakshanba
    r = await _p(cli, "/o/api/st/cancel", 11, g=g1, day="2026-12-03", reason="Kasal")
    assert r["ok"] and not r["boss"]
    assert any(c == 14 for c, _ in cli.bot.sent)                                                    # rahbarga xabar
    assert not (await _p(cli, "/o/api/st/cancel", 11, g=g1, day="2026-12-03", reason="Yana"))["ok"]    # takror
    async with cli.sess() as s:
        les = (await s.execute(select(Lesson).where(Lesson.group_id == g1, Lesson.date == date(2026, 12, 3)))).scalar_one()
        lid = les.id
        assert les.cancel_status == "sorov" and not les.cancelled
    assert not (await _p(cli, "/o/api/st/cancel/decide", 11, l=lid, ok=True))["ok"]                 # ustoz hal qilolmaydi
    r = await _p(cli, "/o/api/st/cancel/decide", 14, l=lid, ok=True)
    assert r["ok"] and r["approved"]
    assert any(c == 77 for c, _ in cli.bot.sent)                                                    # ota-onaga xabar
    assert not (await _p(cli, "/o/api/st/cancel/decide", 14, l=lid, ok=True))["ok"]                 # ikki marta emas
    async with cli.sess() as s:
        assert (await s.get(Lesson, lid)).cancelled


async def test_reject_and_boss_direct(cli):
    g1 = cli.ids["g1"]
    await _p(cli, "/o/api/st/cancel", 11, g=g1, day="2026-12-02", reason="Oilaviy holat")
    async with cli.sess() as s:
        lid = (await s.execute(select(Lesson).where(Lesson.date == date(2026, 12, 2)))).scalar_one().id
    r = await _p(cli, "/o/api/st/cancel/decide", 14, l=lid, ok=False)
    assert r["ok"] and not r["approved"]
    async with cli.sess() as s:
        les = await s.get(Lesson, lid)
        assert les.cancel_status == "rad" and not les.cancelled
    r = await _p(cli, "/o/api/st/cancel", 14, g=g1, day="2026-12-04", reason="Bayram")
    assert r["ok"] and r["boss"]
    async with cli.sess() as s:
        les = (await s.execute(select(Lesson).where(Lesson.date == date(2026, 12, 4)))).scalar_one()
        assert les.cancelled and les.cancel_status == "tasdiq"


async def test_makeup(cli):
    g1 = cli.ids["g1"]
    await _p(cli, "/o/api/st/cancel", 14, g=g1, day="2026-12-03", reason="Bayram")
    p = await _p(cli, "/o/api/st/plan", 11)
    assert p["ok"] and len(p["need"]) == 1
    lid = p["need"][0]["l"]
    assert not (await _p(cli, "/o/api/st/makeup", 12, l=lid, day="2026-12-05"))["ok"]            # boshqa ustoz
    assert not (await _p(cli, "/o/api/st/makeup", 11, l=lid, day="2026-12-30"))["ok"]            # 14 kundan keyin
    assert not (await _p(cli, "/o/api/st/makeup", 11, l=lid, day="2026-11-20"))["ok"]            # o'tgan kun
    assert not (await _p(cli, "/o/api/st/makeup", 11, l=lid, day="2026-12-05", time="25x"))["ok"]
    r = await _p(cli, "/o/api/st/makeup", 11, l=lid, day="2026-12-05", time="15:00")
    assert r["ok"]
    assert any(c == 77 and "15:00" in t for c, t in cli.bot.sent)
    async with cli.sess() as s:
        assert (await s.get(Lesson, lid)).makeup_date == date(2026, 12, 5)
    assert (await _p(cli, "/o/api/st/plan", 11))["need"] == []


async def test_attendance_fix_rules(cli):
    i = cli.ids
    p = await _p(cli, "/o/api/st/plan", 11)
    assert [x["l"] for x in p["fix"]] == [i["today"]]                    # ustoz faqat bugungisini
    pb = await _p(cli, "/o/api/st/plan", 14)
    assert {x["l"] for x in pb["fix"]} == {i["today"], i["old"]}          # rahbar — 7 kun
    assert not (await _p(cli, "/o/api/st/fix/open", 11, l=i["old"]))["ok"]
    assert not (await _p(cli, "/o/api/st/fix/open", 12, l=i["today"]))["ok"]
    o = await _p(cli, "/o/api/st/fix/open", 11, l=i["today"])
    assert o["ok"] and o["rows"][0]["m"] == "k"
    r = await _p(cli, "/o/api/st/fix/save", 11, l=i["today"], marks={str(i["e"]): "k"})
    assert r["ok"] and r["changed"] == 0
    r = await _p(cli, "/o/api/st/fix/save", 11, l=i["today"], marks={str(i["e"]): "y"})
    assert r["ok"] and r["changed"] == 1
    assert any(c == 77 and "tuzatildi" in t for c, t in cli.bot.sent)
    async with cli.sess() as s:
        a = (await s.execute(select(Attendance).where(Attendance.lesson_id == i["today"]))).scalar_one()
        assert a.mark == "y"
    assert not (await _p(cli, "/o/api/st/fix/save", 11, l=i["today"], marks={"x": "y"}))["ok"]
