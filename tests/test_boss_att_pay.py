"""Rahbar: davomat tarixi/tahriri (to'liq qayta hisob) va «Oylik berish» hisoblari."""
from datetime import date, datetime, time

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import services as S
from app.bot import att_history as AH
from app.bot import boss_pay as BP
from app.bot import fixes as FX
from app.db.models import Attendance, Base, Enrollment, Group, Payroll, Payout, Setting, Staff, Student


class FakeBot:
    pass


@pytest.fixture
async def env(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    for mod in (AH, FX, BP):
        monkeypatch.setattr(mod, "Session", sess)
    sent = []

    async def fake_send(bot, tg, text, **kw):
        sent.append((tg, text))
    monkeypatch.setattr(AH, "send", fake_send)
    monkeypatch.setattr(FX, "send", fake_send)
    monkeypatch.setattr(AH, "today", lambda: date(2026, 12, 1))
    monkeypatch.setattr(FX, "today", lambda: date(2026, 12, 1))
    async with sess() as s:
        boss = Staff(full_name="Rahbar", tg_id=1, roles="rahbar", current_role="rahbar", phone="+998900000001")
        t = Staff(full_name="Ustoz", tg_id=2, roles="oqituvchi", current_role="oqituvchi", phone="+998900000002", oklad=1_000_000)
        g = Group(name="9-sinf", days="har", start_time=time(16, 0), teacher=t)
        stu = Student(full_name="Ali Valiyev", tier=2)
        s.add_all([boss, t, g, stu]); await s.flush()
        enr = Enrollment(student_id=stu.id, group_id=g.id, join_date=date(2026, 11, 16), registered_at=date(2026, 11, 16))
        s.add(enr); await s.flush()
        l1 = await S.get_or_create_lesson(s, g.id, date(2026, 11, 18))
        l2 = await S.get_or_create_lesson(s, g.id, date(2026, 12, 1))
        await S.save_attendance(s, l1, {enr.id: "y"}, t)
        await s.commit()
        ids = dict(eid=enr.id, l1=l1.id, l2=l2.id, sid=stu.id, tid=t.id)
    yield sess, ids, sent
    await eng.dispose()


async def _coins(sess, sid):
    async with sess() as s:
        return (await s.get(Student, sid)).coins


async def test_history_edit_recalculates(env):
    sess, ids, sent = env
    eid, l1 = ids["eid"], ids["l1"]
    c0 = await _coins(sess, ids["sid"])
    r = await AH.apply_change(FakeBot(), 1, eid, l1, mark="k")          # kelmadi -> keldi
    assert r.get("ok") and r["notes"]
    c1 = await _coins(sess, ids["sid"])
    assert c1 > c0
    r = await AH.apply_change(FakeBot(), 1, eid, l1, hw="done")
    assert r.get("ok")
    c2 = await _coins(sess, ids["sid"])
    assert c2 > c1
    r = await AH.apply_change(FakeBot(), 1, eid, l1, mark="y")          # qayta kelmadi: vazifa coini ham qaytadi
    assert r.get("ok")
    assert await _coins(sess, ids["sid"]) == c0
    async with sess() as s:
        a = (await s.execute(select(Attendance).where(Attendance.lesson_id == l1))).scalar_one()
        assert a.mark == "y" and a.homework is None
    r = await AH.apply_change(FakeBot(), 1, eid, l1, hw="done")        # kelmaganga vazifa — rad
    assert r.get("err")


async def test_missing_row_created_and_roles(env):
    sess, ids, _ = env
    r = await AH.apply_change(FakeBot(), 1, ids["eid"], ids["l2"], mark="l")     # 1-dekabr darsi yozuvi yo'q edi
    assert r.get("ok")
    async with sess() as s:
        a = (await s.execute(select(Attendance).where(Attendance.lesson_id == ids["l2"]))).scalar_one()
        assert a.mark == "l"
    assert (await AH.apply_change(FakeBot(), 2, ids["eid"], ids["l2"], mark="k")).get("err")   # o'qituvchi — mumkin emas


async def test_closed_month_editable_and_view(env):
    sess, ids, _ = env
    async with sess() as s:
        s.add(Setting(key="closed_2026-11", value={"at": "x"}))
        await s.commit()
    r = await AH.apply_change(FakeBot(), 1, ids["eid"], ids["l1"], mark="k")      # yopilgan oy ham tuzatiladi
    assert r.get("ok"), r
    text, kb = await AH.view_month(1, ids["eid"], "2026-11")
    assert "oy yopilgan" in text and "Butun tarix" in text
    assert any(b.callback_data.startswith("ahe:") for row in kb.inline_keyboard for b in row)
    assert isinstance(await AH.view_month(2, ids["eid"]), str)


async def test_payroll_screen(env):
    sess, ids, _ = env
    async with sess() as s:
        s.add(Setting(key="closed_2026-11", value={"at": "x"}))
        s.add(Payroll(staff_id=ids["tid"], month="2026-11", lines=[["Oklad", 1_000_000]], gross=1_000_000,
                      avans=200_000, bonus=0, penalty=0, net=800_000))
        s.add(Payout(staff_id=ids["tid"], month="2026-11", kind="oylik", amount=300_000, status="berildi"))
        await s.commit()
        d = await BP.month_rows(s, "2026-11")
    assert d["closed"] and len(d["rows"]) == 1
    r = d["rows"][0]
    assert (r["net"], r["paid"], r["left"]) == (800_000, 300_000, 500_000)
    assert "Oklad" in BP.row_text(r, "2026-11") and "500" in BP.summary_text(d)
    r = await BP.render(1, "2026-11")      # 2026-12 dan oldingi oy ko'rsatilmaydi — joriy oyga qaytadi
    assert r[0].startswith("💸") and "oktyabr" not in r[0] and "noyabr" not in r[0]
    assert not any(b.callback_data.startswith("bpy:m:") for row in r[1].inline_keyboard for b in row)
    assert await BP.render(2, "2026-11") is None


async def test_closed_month_edit_carries_teacher_bonus(env):
    from app.db.models import BonusLedger
    sess, ids, _ = env
    async with sess() as s:
        s.add(Setting(key="closed_2026-11", value={"at": "x"}))
        s.add(BonusLedger(staff_id=ids["tid"], month="2026-11", role="oqituvchi", points=0, value=5_000, amount=0, status="tolandi"))
        await s.commit()
    r = await AH.apply_change(FakeBot(), 1, ids["eid"], ids["l1"], mark="k")
    assert r.get("ok")
    async with sess() as s:
        rows = (await s.execute(select(BonusLedger).where(BonusLedger.role == "qoldiq"))).scalars().all()
    assert len(rows) == 1 and rows[0].staff_id == ids["tid"] and rows[0].amount > 0 and rows[0].month == "2026-12"
    # qayta bir xil belgi — ikkinchi marta qo'shilmaydi
    await AH.apply_change(FakeBot(), 1, ids["eid"], ids["l1"], mark="k")
    async with sess() as s:
        assert len((await s.execute(select(BonusLedger).where(BonusLedger.role == "qoldiq"))).scalars().all()) == 1


async def test_absence_streak_warns_then_freezes(env, monkeypatch):
    from app.bot import streak as ST
    from app.db.models import Freeze
    sess, ids, sent = env
    from app.bot import status as STS
    monkeypatch.setattr(ST, "Session", sess)
    monkeypatch.setattr(STS, "Session", sess)
    monkeypatch.setattr(STS, "send", lambda bot, tg, text, **kw: _rec(sent, tg, text))
    monkeypatch.setattr(STS, "today", lambda: date(2026, 12, 3))
    monkeypatch.setattr(ST, "send", lambda bot, tg, text, **kw: _rec(sent, tg, text))
    monkeypatch.setattr(ST, "today", lambda: date(2026, 12, 3))
    async with sess() as s:
        s.add(Staff(full_name="Moliya", tg_id=3, roles="moliya", current_role="moliya", phone="+998900000003"))
        g = (await s.execute(select(Group))).scalars().first()
        l3 = await S.get_or_create_lesson(s, g.id, date(2026, 12, 2))
        l4 = await S.get_or_create_lesson(s, g.id, date(2026, 12, 3))
        from app.db.models import Lesson
        await S.save_attendance(s, await s.get(Lesson, ids["l2"]), {ids["eid"]: "y"}, await s.get(Staff, 2))
        await s.commit()
        l3id, l4id = l3.id, l4.id
    # 11-18 y, 12-01 y -> 2 ta
    await ST.check(FakeBot(), [ids["eid"]])
    assert {t for t, _ in sent} >= {1, 3} and any("2 dars" in x for _, x in sent)
    n = len(sent)
    await ST.check(FakeBot(), [ids["eid"]])
    assert len(sent) == n                                        # takror yuborilmaydi
    async with sess() as s:
        await S.save_attendance(s, await s.get(Lesson, l3id), {ids["eid"]: "y"}, await s.get(Staff, 2))
        await s.commit()
    await ST.check(FakeBot(), [ids["eid"]])
    async with sess() as s:
        fz = (await s.execute(select(Freeze))).scalars().all()
    assert len(fz) == 1 and fz[0].recalc == "kutilmoqda" and fz[0].start == date(2026, 12, 2)
    assert any("qayta hisob" in x.lower() for _, x in sent)


async def _rec(sent, tg, text):
    sent.append((tg, text))


def test_staff_html_has_boss_views():
    from pathlib import Path
    h = (Path(__file__).resolve().parents[1] / "app" / "web" / "staff.html").read_text(encoding="utf-8")
    for k in ("vBpay", "vAth", "/o/api/boss/pay", "/o/api/boss/ath", "/o/api/boss/ate", "athOpen(SC_SID)"):
        assert k in h
    # JS sintaksisi
    import re, subprocess, tempfile
    js = re.search(r"<script>(.*)</script>", h, re.S).group(1)
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
        f.write(js)
    r = subprocess.run(["node", "--check", f.name], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


async def test_boss_web_api(env, monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from app import boss_api as BA
    from app import online_api as OA
    from tests.test_goal import _init
    sess, ids, sent = env
    monkeypatch.setattr(OA, "Session", sess)
    app = web.Application()
    BA.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        async def post(path, tg, **kw):
            return await (await c.post(path, json={"init": _init(tg), **kw})).json()
        assert not (await post("/o/api/boss/pay", 2))["ok"]                       # o'qituvchi — rad
        r = await post("/o/api/boss/pay", 1)
        assert r["ok"] and r["rows"] and r["rows"][0]["name"] == "Ustoz"
        r = await post("/o/api/boss/ath", 1, sid=ids["sid"])
        assert r["ok"] and r["stats"]["n"] >= 1 and r["lessons"]
        assert not (await post("/o/api/boss/ate", 2, eid=ids["eid"], lid=ids["l1"], mark="k"))["ok"]
        r = await post("/o/api/boss/ate", 1, eid=ids["eid"], lid=ids["l1"], mark="k")
        assert r["ok"] and r["notes"]
