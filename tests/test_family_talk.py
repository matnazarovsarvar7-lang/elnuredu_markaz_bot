"""Ota-ona/o'quvchi: uy vazifasi ko'rish, murojaat yuborish va baholash (bot bilan bir xil servis)."""
from datetime import date, time

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import family_api as F
from app import online_api as API
from app.bot import murojaat as MJ
from app.db.models import Base, Enrollment, Group, Lesson, Murojaat, Parent, Staff, Student, StudentParent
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
    monkeypatch.setattr(MJ, "Session", sess)
    monkeypatch.setattr(F, "_today", lambda: date(2026, 12, 1))
    async with sess() as s:
        boss = Staff(full_name="Rahbar", tg_id=61, roles="rahbar", current_role="rahbar", phone="+998900000061")
        tea = Staff(full_name="Ustoz Bir", tg_id=62, roles="oqituvchi", current_role="oqituvchi", phone="+998900000062")
        other = Staff(full_name="Ustoz Ikki", tg_id=63, roles="oqituvchi", current_role="oqituvchi", phone="+998900000063")
        s.add_all([boss, tea, other]); await s.flush()
        g1 = Group(name="9-sinf", days="har", start_time=time(16, 0), teacher_id=tea.id)
        g2 = Group(name="Boshqa", days="har", start_time=time(17, 0), teacher_id=other.id)
        a, b, c = Student(full_name="Ali Valiyev"), Student(full_name="Sher Aka"), Student(full_name="Begona")
        p1 = Parent(full_name="Ota", phone="+998900001111", tg_id=71)
        p2 = Parent(full_name="Boshqa Ota", phone="+998900002222", tg_id=72)
        s.add_all([g1, g2, a, b, c, p1, p2]); await s.flush()
        s.add_all([StudentParent(student_id=a.id, parent_id=p1.id), StudentParent(student_id=b.id, parent_id=p1.id),
                   StudentParent(student_id=c.id, parent_id=p2.id)])
        ea = Enrollment(student_id=a.id, group_id=g1.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1))
        eb = Enrollment(student_id=b.id, group_id=g2.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1))
        ec = Enrollment(student_id=c.id, group_id=g2.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1))
        s.add_all([ea, eb, ec])
        s.add(Lesson(group_id=g1.id, date=date(2026, 11, 30), homework_text="45-bet, 3-7", homework_at=date(2026, 11, 30)))
        s.add(Lesson(group_id=g2.id, date=date(2026, 11, 30), no_homework_reason="Takrorlash darsi", homework_at=date(2026, 11, 30)))
        await s.commit()
        ids = (a.id, b.id, c.id)
    app = web.Application()
    app["bot"] = Bot()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess, c.bot, c.ids = sess, app["bot"], ids
        yield c
    await eng.dispose()


async def _p(cli, path, tg, **kw):
    return await (await cli.post(path, json={"init": _init(tg), **kw})).json()


async def test_homework_only_own_family(cli):
    a, b, c = cli.ids
    r = await _p(cli, "/o/api/fam/hw", 71)
    by = {(x["name"], x["group"]): x for x in r["items"]}
    assert by[("Ali Valiyev", "9-sinf")]["text"] == "45-bet, 3-7"
    assert by[("Sher Aka", "Boshqa")]["none"] == "Takrorlash darsi"
    assert "Begona" not in str(r)                                               # boshqa oila ko'rinmaydi
    assert not (await _p(cli, "/o/api/fam/hw", 61))["ok"]                       # xodim bu API'ni ishlatmaydi
    assert (await cli.post("/o/api/fam/hw", json={})).status == 403


async def test_info_teachers_per_kid(cli):
    a, b, c = cli.ids
    r = await _p(cli, "/o/api/fam/mj/info", 71)
    kids = {k["name"]: k for k in r["kids"]}
    assert [t["name"] for t in kids["Ali Valiyev"]["teachers"]] == ["Ustoz Bir"]
    assert [t["name"] for t in kids["Sher Aka"]["teachers"]] == ["Ustoz Ikki"]
    assert "+998" not in str(r) and "Begona" not in str(r)


async def test_send_routes_and_guards(cli):
    a, b, c = cli.ids
    tea = (await _p(cli, "/o/api/fam/mj/info", 71))["kids"][0]["teachers"][0]["id"]
    r = await _p(cli, "/o/api/fam/mj/new", 71, cat="savol", kid=a, text="Dars vaqti qachon?")
    assert r["ok"] and any(ch == 61 and "Dars vaqti" in t for ch, t in cli.bot.sent)        # rahbarga boradi
    cli.bot.sent.clear()
    r = await _p(cli, "/o/api/fam/mj/new", 71, cat="ustoz", kid=a, to=tea, text="Vazifa qiyin bo'ldi")
    assert r["ok"] and [ch for ch, _ in cli.bot.sent] == [62]                               # faqat o'sha ustozga
    # farzandining ustozi emas
    other = (await _p(cli, "/o/api/fam/mj/info", 71))["kids"][1]["teachers"][0]["id"]
    assert not (await _p(cli, "/o/api/fam/mj/new", 71, cat="ustoz", kid=a, to=other, text="Salom"))["ok"]
    # begona bola
    assert not (await _p(cli, "/o/api/fam/mj/new", 71, cat="savol", kid=c, text="Salom"))["ok"]
    for bad in ({"cat": "yo'q", "text": "x"}, {"cat": "savol", "text": "   "}):
        assert not (await _p(cli, "/o/api/fam/mj/new", 71, kid=a, **bad))["ok"]
    assert not (await _p(cli, "/o/api/fam/mj/new", 61, cat="savol", text="Xodim"))["ok"]


async def test_rate_flow(cli):
    a, b, c = cli.ids
    r = await _p(cli, "/o/api/fam/mj/new", 71, cat="savol", kid=a, text="Savolim bor")
    mid = r["id"]
    assert not (await _p(cli, "/o/api/fam/mj/rate", 71, id=mid, ok=True))["ok"]            # hali javob yo'q
    async with cli.sess() as s:
        m = await s.get(Murojaat, mid); m.answer = "Soat 16:00"; m.status = "javob"; await s.commit()
    info = await _p(cli, "/o/api/fam/mj/info", 71)
    assert info["mine"][0]["answer"] == "Soat 16:00" and info["mine"][0]["can_rate"]
    assert not (await _p(cli, "/o/api/fam/mj/rate", 72, id=mid, ok=True))["ok"]            # boshqa ota-ona baholay olmaydi
    cli.bot.sent.clear()
    assert (await _p(cli, "/o/api/fam/mj/rate", 71, id=mid, ok=False))["ok"]
    assert any(ch == 61 and "qoniqmadi" in t for ch, t in cli.bot.sent)                    # rahbarga qayta ochildi
    async with cli.sess() as s:
        assert (await s.get(Murojaat, mid)).status == "yangi"
    assert (await _p(cli, "/o/api/fam/mj/rate", 71, id=mid, ok=True))["ok"]
    async with cli.sess() as s:
        assert (await s.get(Murojaat, mid)).status == "yopildi"


async def test_staff_list_and_answer(cli):
    a, b, c = cli.ids
    tea = (await _p(cli, "/o/api/fam/mj/info", 71))["kids"][0]["teachers"][0]["id"]
    m1 = (await _p(cli, "/o/api/fam/mj/new", 71, cat="savol", kid=a, text="Umumiy savol"))["id"]
    m2 = (await _p(cli, "/o/api/fam/mj/new", 71, cat="ustoz", kid=a, to=tea, text="Ustozga savol"))["id"]
    assert (await cli.post("/o/api/off/mj", json={})).status == 403
    # rahbar: «savol» ni ko'radi (ustozning shaxsiy savollari 24 soat o'tmaguncha ham ro'yxatda), telefon yo'q
    r = await _p(cli, "/o/api/off/mj", 61)
    assert r["ok"] and {x["id"] for x in r["items"]} >= {m1} and "+998" not in str(r)
    # o'qituvchi faqat o'ziga yozilganini ko'radi
    r = await _p(cli, "/o/api/off/mj", 62)
    assert [x["id"] for x in r["items"]] == [m2]
    r = await _p(cli, "/o/api/off/mj", 63)                                      # boshqa ustoz — hech narsa
    assert r["items"] == []
    # ruxsatsiz javob
    assert not (await _p(cli, "/o/api/off/mj/answer", 63, id=m2, text="Men javob beraman"))["ok"]
    assert not (await _p(cli, "/o/api/off/mj/answer", 71, id=m1, text="Ota-ona javob bera olmaydi"))["ok"]
    assert not (await _p(cli, "/o/api/off/mj/answer", 62, id=m2, text=" "))["ok"]
    cli.bot.sent.clear()
    assert (await _p(cli, "/o/api/off/mj/answer", 62, id=m2, text="Ertaga tushuntiraman"))["ok"]
    assert any(ch == 71 and "Ertaga tushuntiraman" in t for ch, t in cli.bot.sent)         # ota-onaga boradi
    info = await _p(cli, "/o/api/fam/mj/info", 71)
    assert next(x for x in info["mine"] if x["id"] == m2)["can_rate"]
    # rahbar «savol»ga javob beradi, boshqa rahbarlarga ogohlantirish
    assert (await _p(cli, "/o/api/off/mj/answer", 61, id=m1, text="Soat 16:00"))["ok"]
    async with cli.sess() as s:
        assert (await s.get(Murojaat, m1)).status == "javob"
    again = await _p(cli, "/o/api/off/mj/answer", 61, id=m1, text="Yana bir javob")         # javob qayta yozilishi mumkin (bot ham shunday)
    assert again["ok"]
