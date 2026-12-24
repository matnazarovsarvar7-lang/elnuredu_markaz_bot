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
from app.bot import cash as CS, handlers as H, homework as HW
from app.db.models import Attendance, Base, Enrollment, Group, Lesson, Parent, Staff, Student, StudentParent
from tests.test_goal import _init


class Bot:
    def __init__(self): self.sent = []
    async def send_message(self, chat_id, text, **kw): self.sent.append((chat_id, text))
    async def send_photo(self, chat_id, photo, caption=None, **kw): self.sent.append((chat_id, f"[photo {photo}] {caption or ''}"))
    async def send_document(self, chat_id, document, caption=None, **kw): self.sent.append((chat_id, f"[doc {document}] {caption or ''}"))


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    monkeypatch.setattr(H, "Session", sess)
    monkeypatch.setattr(CS, "Session", sess)
    monkeypatch.setattr(HW, "Session", sess)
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
        par = Parent(full_name="Ota", phone="+998900000098", tg_id=77)
        s.add(par); await s.flush()
        s.add(StudentParent(student_id=a.id, parent_id=par.id))
        s.add(Lesson(group_id=g1.id, date=date(2026, 11, 30), confirmed_at=None, homework_text="Oldingi", homework_at=date(2026, 11, 30)))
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


async def _att(cli, g1, ali_mark="k"):
    o = await _p(cli, "/o/api/st/att/open", 11, g=g1)
    ali, bob = o["rows"][0]["e"], o["rows"][1]["e"]
    assert (await _p(cli, "/o/api/st/att/save", 11, g=g1, marks={ali: ali_mark, bob: "k"}))["ok"]
    return ali, bob


async def test_steps_need_attendance_and_own_group(cli):
    g1, g2 = cli.g
    assert not (await _p(cli, "/o/api/st/les/state", 11, g=g1))["ok"]       # davomatsiz o'tmaydi
    await _att(cli, g1)
    assert not (await _p(cli, "/o/api/st/les/state", 12, g=g1))["ok"]       # boshqa ustoz
    assert (await _p(cli, "/o/api/st/les/state", 11, g=g1))["ok"]


async def test_homework_check_send_and_end(cli):
    g1, _ = cli.g
    ali, bob = await _att(cli, g1, "y")
    st = await _p(cli, "/o/api/st/les/state", 11, g=g1)
    assert st["check"]["need"] and [x["name"] for x in st["check"]["rows"]] == ["Bobur Karimov"]   # kelmagan tekshirilmaydi
    r = await _p(cli, "/o/api/st/hw/check", 11, g=g1, marks={bob: "part"})
    assert r["ok"]
    again = await _p(cli, "/o/api/st/hw/check", 11, g=g1, marks={bob: "none"})
    assert not again["ok"] and "allaqachon" in again["error"]
    async with cli.sess() as s:
        a = (await s.execute(select(Attendance).where(Attendance.enrollment_id == bob))).scalar_one()
        assert a.homework == "part"
    assert not (await _p(cli, "/o/api/st/hw/send", 11, g=g1, text="  "))["ok"]
    r = await _p(cli, "/o/api/st/hw/send", 11, g=g1, text="45-bet, 3-7")
    assert r["ok"] and r["sent"] == 1                                        # Aliga (ota-onasi) boradi, kelmagan bo'lsa ham
    assert any(c == 77 and "45-bet" in t for c, t in cli.bot.sent)
    assert not (await _p(cli, "/o/api/st/hw/none", 11, g=g1, code="zzz"))["ok"]
    assert (await _p(cli, "/o/api/st/hw/none", 11, g=g1, code="takror"))["ok"]
    st = await _p(cli, "/o/api/st/les/state", 11, g=g1)
    assert [p["name"] for p in st["people"]] == ["Bobur Karimov"] and not st["ended"]
    assert not (await _p(cli, "/o/api/st/end", 11, g=g1, ids=[999999]))["ok"]   # begona id e'tiborsiz → bo'sh tanlov
    r = await _p(cli, "/o/api/st/end", 11, g=g1)
    assert r["ok"] and r["rest"] == 0
    assert (await _p(cli, "/o/api/st/les/state", 11, g=g1))["ended"]
    async with cli.sess() as s:
        les = (await s.execute(select(Lesson).where(Lesson.group_id == g1, Lesson.date == date(2026, 12, 1)))).scalar_one()
        assert les.ended_at is not None


async def test_homework_with_files(cli):
    import time
    from app import upload_api as UP
    g1, _ = cli.g
    await _att(cli, g1, "k")
    UP._tokens.clear()
    for k, fid in (("T1", "PHOTO1"), ("T2", "doc:DOC1")):
        UP._tokens[k] = {"tg": 11, "fid": fid, "uid": "u" + k, "exp": time.time() + 600}
    assert not (await _p(cli, "/o/api/st/hw/send", 11, g=g1, text=""))["ok"]                       # na matn, na fayl
    assert not (await _p(cli, "/o/api/st/hw/send", 11, g=g1, tokens=["x"] * 6))["ok"]
    bad = await _p(cli, "/o/api/st/hw/send", 11, g=g1, tokens=["T1", "NOPE"])
    assert not bad["ok"] and "T1" in UP._tokens                                                   # T1 qaytarildi
    r = await _p(cli, "/o/api/st/hw/send", 11, g=g1, text="Rasmga qarang", tokens=["T1", "T2"])
    assert r["ok"] and r["sent"] == 1
    async with cli.sess() as s:
        les = (await s.execute(select(Lesson).where(Lesson.group_id == g1, Lesson.date == date(2026, 12, 1)))).scalar_one()
        assert les.homework_files == [["photo", "PHOTO1"], ["doc", "DOC1"]]
    assert any(c == 77 for c, _ in cli.bot.sent)


async def test_homework_html_chars_and_retry_after(cli, monkeypatch):
    """«x < 5» HTML xabarni buzmaydi; Telegram «kuting» desa — qayta yuboriladi, hech kim tushib qolmaydi."""
    from aiogram.exceptions import TelegramRetryAfter
    g1, _ = cli.g
    await _att(cli, g1, "k")
    monkeypatch.setattr(HW.asyncio, "sleep", _nosleep)
    orig, hits = cli.bot.send_message, []

    async def flaky(chat_id, text, **kw):
        hits.append(chat_id)
        if len(hits) == 1:
            raise TelegramRetryAfter(method=None, message="Too Many Requests", retry_after=1)
        await orig(chat_id, text, **kw)
    monkeypatch.setattr(cli.bot, "send_message", flaky)
    r = await _p(cli, "/o/api/st/hw/send", 11, g=g1, text="x < 5 & y > 2")
    assert r["ok"] and r["sent"] == 1 and not r["pending"] and len(hits) == 2
    assert any("x &lt; 5 &amp; y &gt; 2" in t for _, t in cli.bot.sent)


async def _nosleep(*_):
    return None


async def test_part_homework_slow_goes_background(cli, monkeypatch):
    """Yuborish cho'zilsa Mini App kutib qolmaydi: javob darhol, natija o'qituvchiga botda keladi."""
    import asyncio
    g1, _ = cli.g
    await _att(cli, g1, "k")
    gate = asyncio.Event()

    async def slow(bot, lid, corrected=False, part=None):
        await gate.wait()
        return 26, 1
    monkeypatch.setattr(HW, "deliver", slow)
    monkeypatch.setattr(HW, "API_WAIT", 0.05)
    st = await _p(cli, "/o/api/st/les/state", 11, g=g1)
    r = await _p(cli, "/o/api/st/hw/part", 11, g=g1, students=[st["roster"][0]["e"]], text="Alohida")
    assert r["ok"] and r["pending"] and r["n"] == 1
    gate.set()
    await asyncio.gather(*HW._BG)
    assert any(c == 11 and "26 ta qabul qiluvchi" in t for c, t in cli.bot.sent)


def test_upload_name():
    from app.upload_api import _name
    assert _name("Ifodaning_qiymatini%20topish.pdf", "pdf") == "Ifodaning_qiymatini topish.pdf"
    assert _name("", "pdf") == "chek.pdf"
    assert _name("..%2F..%2Fa%0D%0Ab.exe", "pdf") == "ab.exe.pdf"
    assert _name("%D0%9C%D0%B0%D0%B2%D0%B7%D1%83.PDF", "pdf") == "Мавзу.pdf"
