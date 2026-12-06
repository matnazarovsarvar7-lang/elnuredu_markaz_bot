"""Nazorat qoidalari: yordamchisiz 1 / yordamchi bilan 2 marta haftada, oylik majburiy, kunni o'zgartirish (bugunga yo'q)."""
from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot import exams as EX
from app.db.models import Base, Exam, Group, Staff

TODAY = date(2026, 12, 1)      # seshanba


@pytest.fixture
async def env(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    mk = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(EX, "Session", mk)
    monkeypatch.setattr(EX, "now", lambda: datetime(2026, 12, 1, 12, 0, tzinfo=EX.TZ))
    from app.bot import notify
    async with mk() as s:
        boss = Staff(full_name="Rahbar", tg_id=1, roles="rahbar", current_role="rahbar", phone="+998900000001")
        t1 = Staff(full_name="Ustoz1", tg_id=2, roles="oqituvchi", current_role="oqituvchi", phone="+998900000002")
        t2 = Staff(full_name="Ustoz2", tg_id=3, roles="oqituvchi", current_role="oqituvchi", phone="+998900000003")
        helper = Staff(full_name="Yordamchi", tg_id=4, roles="yordamchi", current_role="yordamchi", phone="+998900000004")
        s.add_all([boss, t1, t2, helper]); await s.flush()
        g1 = Group(name="Yordamchisiz", days="toq", start_time=time(16), teacher_id=t1.id)
        g2 = Group(name="Yordamchili", days="toq", start_time=time(17), teacher_id=t2.id, assistant_id=helper.id)
        s.add_all([g1, g2]); await s.commit()
    yield mk
    await eng.dispose()


async def _exams(mk, name):
    async with mk() as s:
        g = (await s.execute(select(Group).where(Group.name == name))).scalar_one()
        return list((await s.execute(select(Exam).where(Exam.group_id == g.id).order_by(Exam.date))).scalars())


async def test_one_vs_two_per_week(env):
    await EX.plan_week(date(2026, 12, 7))                         # keyingi hafta
    a, b = await _exams(env, "Yordamchisiz"), await _exams(env, "Yordamchili")
    assert len(a) == 1 and len(b) == 2
    assert b[0].date < b[1].date and b[1].conductor_id is not None                # yordamchi o'tkazadi


async def test_monthly_is_mandatory(env):
    await EX.plan_week(date(2026, 12, 28))                        # dek oxiri: 28-dekabr haftasi (31-dek — oy oxiri)
    for name in ("Yordamchisiz", "Yordamchili"):
        ex = await _exams(env, name)
        assert any(e.monthly for e in ex), name


async def test_current_week_never_plans_today(env):
    await EX.ensure_current_week()
    for name in ("Yordamchisiz", "Yordamchili"):
        assert all(e.date > TODAY for e in await _exams(env, name))


async def test_move_rules(env, monkeypatch):
    await EX.plan_week(date(2026, 12, 7))
    ex = (await _exams(env, "Yordamchisiz"))[0]
    monday_ = date(2026, 12, 7)
    assert ex.date == date(2026, 12, 7)
    # boshqa o'qituvchi o'zgartira olmaydi
    assert (await EX.move_exam(None, 3, ex.id, date(2026, 12, 9)))["err"]
    # bugunga / o'tgan kunga yo'q
    async with env() as s:                                         # shu haftani «hozirgi» qilib, bugunni dars kuni qilamiz
        e = await s.get(Exam, ex.id); e.date, e.week = TODAY + timedelta(days=0), date(2026, 11, 30); await s.commit()
    assert "bugun" in (await EX.move_exam(None, 2, ex.id, TODAY))["err"]
    # to'g'ri: shu hafta ichida ertangi dars kuniga (chorshanba 2-dek)
    r = await EX.move_exam(None, 2, ex.id, date(2026, 12, 2))
    assert r.get("ok") and (await _exams(env, "Yordamchisiz"))[0].date == date(2026, 12, 2)
    # hafta dars kuni bo'lmagan kunga yo'q (payshanba — juft kun)
    assert (await EX.move_exam(None, 2, ex.id, date(2026, 12, 3)))["err"]
    # rahbar har qanday guruhniki uchun ruxsat
    assert (await EX.move_exam(None, 1, ex.id, date(2026, 12, 4))).get("ok")


async def test_exams_web_api(env, monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from app import exams_api as EA
    from app import online_api as OA
    from tests.test_goal import _init
    monkeypatch.setattr(OA, "Session", env)
    app = web.Application()
    app["bot"] = None
    EA.add_routes(app)
    await EX.plan_week(date(2026, 12, 7))
    async with TestClient(TestServer(app)) as c:
        async def post(path, tg, **kw):
            return await (await c.post(path, json={"init": _init(tg), **kw})).json()
        r = await post("/o/api/st/exams", 2)
        assert r["ok"] and len(r["plan"]) == 1 and r["plan"][0]["group"] == "Yordamchisiz" and r["plan"][0]["days"]
        eid = r["plan"][0]["id"]
        assert not (await post("/o/api/st/exam/move", 3, id=eid, day="2026-12-09"))["ok"]      # begona o'qituvchi
        assert not (await post("/o/api/st/exam/move", 2, id=eid, day="2026-12-08"))["ok"]      # dars kuni emas
        assert (await post("/o/api/st/exam/move", 2, id=eid, day="2026-12-09"))["ok"]


async def test_old_november_exams_hidden(monkeypatch):
    from datetime import date as D, datetime as DT
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import StaticPool
    from app.bot import exams as EXM
    from app.db.models import Base, Exam, Group, Staff
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(EXM, "now", lambda: DT(2026, 12, 1, 12, 0))
    async with sess() as s:
        boss = Staff(full_name="R", tg_id=1, roles="rahbar", current_role="rahbar", phone="+998900000001")
        g, arch = Group(name="Biologiya toq", days="toq"), Group(name="Sinov guruhi (arxiv)", days="toq", active=False)
        s.add_all([boss, g, arch]); await s.flush()
        s.add_all([Exam(group_id=g.id, date=D(2026, 11, 30), week=D(2026, 11, 30), status="reja"),     # noyabr — yashirin
                   Exam(group_id=arch.id, date=D(2026, 12, 2), week=D(2026, 11, 30), status="reja"),   # arxiv guruh — yashirin
                   Exam(group_id=g.id, date=D(2026, 12, 2), week=D(2026, 11, 30), status="reja")])     # ko'rinadi
        await s.commit()
        rows = await EXM._my_exams(s, boss, "rahbar")
    assert [(e.date, g.name) for e, g in rows] == [(D(2026, 12, 2), "Biologiya toq")]
    await eng.dispose()


def test_eff_week_switches_on_sunday():
    from datetime import date
    from app.bot import exams as EX
    assert EX.eff_week(date(2026, 12, 5)) == date(2026, 11, 30)   # shanba: shu hafta
    assert EX.eff_week(date(2026, 12, 6)) == date(2026, 12, 7)    # yakshanba: yangi hafta
