"""Rahbar tasdiqlari Mini App'da: faqat rahbar, imzoli chek, bir marta hal qilinadi."""
import time
from datetime import date, time as dtime

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import approve_api as AP
from app import online_api as API
from app.bot import payments as PM
from app.config import settings
from app.db.models import Base, Enrollment, Group, Parent, Payment, Staff, Student, StudentParent
from tests.test_goal import _init


class FB:
    """Telegram'siz soxta bot: yuborilgan xabarlar yig'iladi."""
    def __init__(self): self.sent = []
    async def send_message(self, chat_id, text, **kw): self.sent.append((chat_id, text))
    async def send_photo(self, chat_id, *a, **kw): self.sent.append((chat_id, "photo"))
    async def download(self, fid, destination): destination.write(b"\xff\xd8\xffJPEGDATA")


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    monkeypatch.setattr(PM, "Session", sess)
    from app.bot import vault as VT
    monkeypatch.setattr(VT, "Session", sess)
    monkeypatch.setattr(settings, "print_host", "x.example", raising=False)
    async with sess() as s:
        boss = Staff(full_name="Rahbar", tg_id=21, roles="rahbar", current_role="rahbar", phone="+998900000021")
        adm = Staff(full_name="Admin", tg_id=22, roles="admin", current_role="admin", phone="+998900000022")
        g = Group(name="9-sinf", days="har", start_time=dtime(16, 0))
        st = Student(full_name="Bola Bir", tg_id=None)
        par = Parent(full_name="Ota", phone="+998900000099", tg_id=77)
        s.add_all([boss, adm, g, st, par]); await s.flush()
        s.add(StudentParent(student_id=st.id, parent_id=par.id))
        e = Enrollment(student_id=st.id, group_id=g.id, join_date=date(2026, 12, 1), registered_at=date(2026, 12, 1))
        s.add(e); await s.flush()
        s.add(Payment(enrollment_id=e.id, month="2026-12", amount=300000, method="karta", status="kutilmoqda",
                      paid_date=date(2026, 12, 1), receipt_file_id="FID", entered_by=adm.id))
        await s.commit()
    app = web.Application()
    app["bot"] = FB()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.bot, c.sess = app["bot"], sess
        yield c
    await eng.dispose()


async def _post(cli, path, tg, **kw):
    return await (await cli.post(path, json={"init": _init(tg), **kw})).json()


async def test_only_boss_lists_and_decides(cli):
    assert not (await _post(cli, "/o/api/boss/pending", 22))["ok"]            # admin ko'ra olmaydi
    assert not (await _post(cli, "/o/api/boss/pending", 999))["ok"]
    r = await _post(cli, "/o/api/boss/pending", 21)
    assert r["ok"] and len(r["items"]) == 1 and r["items"][0]["total"] == 300000 and r["items"][0]["receipt"]
    pid = r["items"][0]["p"]
    assert not (await _post(cli, "/o/api/boss/decide", 22, p=pid, ok=True))["ok"]      # admin tasdiqlay olmaydi
    d = await _post(cli, "/o/api/boss/decide", 21, p=pid, ok=True)
    assert d["ok"] and d["approved"]
    assert any(c == 77 for c, _ in cli.bot.sent) and any(c == 22 for c, _ in cli.bot.sent)  # ota-ona va kiritgan xodimga xabar
    again = await _post(cli, "/o/api/boss/decide", 21, p=pid, ok=False)
    assert not again["ok"] and "allaqachon" in again["error"]                 # ikki marta hal qilib bo'lmaydi
    assert (await _post(cli, "/o/api/boss/pending", 21))["items"] == []


async def test_reject_and_receipt_signature(cli):
    r = await _post(cli, "/o/api/boss/pending", 21)
    pid, url = r["items"][0]["p"], r["items"][0]["receipt"]
    path = url.replace("https://x.example", "")
    ok = await cli.get(path)
    assert ok.status == 200 and (await ok.read()).startswith(b"\xff\xd8")
    assert (await cli.get(path[:-3] + "abc")).status == 403                     # imzo buzilgan
    other = AP.receipt_url(22, pid).replace("https://x.example", "")
    assert (await cli.get(other)).status == 404                                 # admin uchun imzolangan bo'lsa ham rahbar emas
    old = AP.receipt_url(21, pid, now=time.time() - 3600).replace("https://x.example", "")
    assert (await cli.get(old)).status == 403                                   # eskirgan
    d = await _post(cli, "/o/api/boss/decide", 21, p=pid, ok=False)
    assert d["ok"] and not d["approved"]
    assert any("tasdiqlanmadi" in t for c, t in cli.bot.sent if c == 77)


async def test_practice_requires_telegram(cli):
    """Amaliyot API: Telegramsiz so'rov hech qachon o'tmasligi kerak (eski `if err:` xatosi)."""
    for path in ("/o/api/prac/start", "/o/api/prac/save", "/o/api/prac/submit"):
        r = await cli.post(path, json={"m": 1, "mode": "real"})
        assert r.status == 403
