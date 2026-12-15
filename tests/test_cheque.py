"""Chek yuklash va ota-ona chek yuborishi Mini App'da."""
import hashlib
from datetime import date, time
from types import SimpleNamespace as NS

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import family_api as F
from app import online_api as API
from app import upload_api as UP
from app.bot import payments as PM
from app.db.models import Base, Enrollment, Group, Parent, Payment, Staff, Student, StudentParent
from tests.test_goal import _init

JPG = b"\xff\xd8\xff\xe0" + b"A" * 200
JPG2 = b"\xff\xd8\xff\xe0" + b"B" * 200


class Bot:
    def __init__(self): self.sent, self.deleted = [], []
    async def send_photo(self, chat_id, photo, caption=None, **kw):
        if isinstance(photo, str):
            self.sent.append((chat_id, caption)); return
        data = photo.data
        uid = hashlib.md5(data).hexdigest()[:10]
        return NS(message_id=5, photo=[NS(file_id="F" + uid, file_unique_id=uid)])
    async def send_document(self, chat_id, doc, caption=None, **kw):
        if isinstance(doc, str):
            self.sent.append((chat_id, caption)); return
        uid = hashlib.md5(doc.data).hexdigest()[:10]
        return NS(message_id=6, document=NS(file_id="D" + uid, file_unique_id=uid))
    async def send_message(self, chat_id, text, **kw): self.sent.append((chat_id, text))
    async def delete_message(self, chat_id, mid): self.deleted.append((chat_id, mid))


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    monkeypatch.setattr(PM, "Session", sess)
    monkeypatch.setattr(F, "_today", lambda: date(2026, 12, 1))
    monkeypatch.setattr(PM, "today", lambda: date(2026, 12, 1))
    UP._tokens.clear(); UP._hits.clear()
    async with sess() as s:
        boss = Staff(full_name="Rahbar", tg_id=32, roles="rahbar", current_role="rahbar", phone="+998900000032")
        g = Group(name="9-sinf", days="har", start_time=time(16, 0))
        a, b, c = Student(full_name="Ali Valiyev"), Student(full_name="Sher Aka"), Student(full_name="Begona Bola")
        p1 = Parent(full_name="Ota", phone="+998900001111", tg_id=71)
        p2 = Parent(full_name="Boshqa Ota", phone="+998900002222", tg_id=72)
        s.add_all([boss, g, a, b, c, p1, p2]); await s.flush()
        s.add_all([StudentParent(student_id=a.id, parent_id=p1.id), StudentParent(student_id=b.id, parent_id=p1.id),
                   StudentParent(student_id=c.id, parent_id=p2.id)])
        for st in (a, b, c):
            s.add(Enrollment(student_id=st.id, group_id=g.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1)))
        await s.commit()
        ids = (a.id, b.id, c.id)
    app = web.Application()
    app["bot"] = Bot()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess, c.bot, c.ids = sess, app["bot"], ids
        yield c
    await eng.dispose()


async def _up(cli, tg, data=JPG, ctype="image/jpeg"):
    r = await cli.post("/o/api/up", data=data, headers={"X-Init": _init(tg), "Content-Type": ctype})
    return r.status, await r.json()


async def _ch(cli, tg, **kw):
    return await (await cli.post("/o/api/fam/cheque", json={"init": _init(tg), **kw})).json()


async def test_upload_validation(cli):
    assert (await cli.post("/o/api/up", data=JPG)).status == 403                  # initsiz
    assert (await _up(cli, 71, b"not an image"))[0] == 415
    assert (await _up(cli, 71, b"MZ\x90\x00" + b"x" * 50))[0] == 415              # exe
    st, r = await _up(cli, 71)
    assert st == 200 and r["ok"] and cli.bot.deleted == [(71, 5)]                 # xabar o'chiriladi
    st, r = await _up(cli, 71, b"%PDF-1.4 " + b"x" * 50, "application/pdf")
    assert st == 200 and r["ok"]


async def test_upload_size_and_rate(cli, monkeypatch):
    monkeypatch.setattr(UP, "MAX_BYTES", 100)
    assert (await _up(cli, 71, JPG))[0] == 413
    monkeypatch.setattr(UP, "MAX_BYTES", 8 * 1024 * 1024)
    for _ in range(UP.RATE[0]):
        assert (await _up(cli, 71))[0] == 200
    assert (await _up(cli, 71))[0] == 429                                         # chegaradan keyin to'xtaydi


async def test_upload_pdf_limit_bigger_than_image(cli, monkeypatch):
    monkeypatch.setattr(UP, "MAX_BYTES", 100)
    monkeypatch.setattr(UP, "MAX_PDF", 1000)
    assert (await _up(cli, 71, b"%PDF-1.4" + b"x" * 500))[0] == 200              # PDF rasm chegarasidan katta — o'tadi
    assert (await _up(cli, 71, b"%PDF-1.4" + b"x" * 2000))[0] == 413             # PDF chegarasidan katta — yo'q
    assert (await _up(cli, 71, JPG + b"x" * 500))[0] == 413


async def test_cheque_flow_and_guards(cli):
    a, b, c = cli.ids
    _, up = await _up(cli, 71)
    r = await _ch(cli, 71, sid=a, amount=300000, token=up["token"])
    assert r["ok"]
    assert any(ch == 32 and "tasdiq kutilmoqda" in (t or "") for ch, t in cli.bot.sent)   # rahbarga rasm bilan
    async with cli.sess() as s:
        p = (await s.execute(select(Payment))).scalar_one()
        assert p.status == "kutilmoqda" and p.method == "karta" and p.receipt_hash
    again = await _ch(cli, 71, sid=a, amount=300000, token=up["token"])
    assert not again["ok"]                                                        # token bir martalik
    # boshqa ota-onaning farzandiga — taqiqlangan
    _, up2 = await _up(cli, 71, JPG2)
    bad = await _ch(cli, 71, sid=c, amount=1000, token=up2["token"])
    assert not bad["ok"] and "farzandingiz emas" in bad["error"]
    # boshqa odamning tokenini ishlata olmaydi
    _, up3 = await _up(cli, 72, b"\xff\xd8\xff\xe0" + b"C" * 100)
    assert not (await _ch(cli, 71, sid=a, amount=1000, token=up3["token"]))["ok"]
    # begona (ota-ona emas) umuman yubora olmaydi
    _, up4 = await _up(cli, 999, b"\xff\xd8\xff\xe0" + b"D" * 100)
    assert not (await _ch(cli, 999, sid=a, amount=1000, token=up4["token"]))["ok"]


async def test_same_receipt_rules(cli):
    a, b, c = cli.ids
    _, up = await _up(cli, 71)
    assert (await _ch(cli, 71, sid=a, amount=100000, token=up["token"]))["ok"]
    _, up = await _up(cli, 71)                                                    # xuddi shu rasm, shu o'quvchi
    r = await _ch(cli, 71, sid=a, amount=100000, token=up["token"])
    assert not r["ok"] and "avval kiritilgan" in r["error"]
    _, up = await _up(cli, 71)                                                    # shu rasm, aka-ukasi — ruxsat
    assert (await _ch(cli, 71, sid=b, amount=100000, token=up["token"]))["ok"]
    _, up = await _up(cli, 72, JPG)                                               # shu rasm, begona oila
    r = await _ch(cli, 72, sid=c, amount=100000, token=up["token"])
    assert not r["ok"] and r.get("ask")                                           # ogohlantirish
    _, up = await _up(cli, 72, JPG)
    assert (await _ch(cli, 72, sid=c, amount=100000, token=up["token"], shared=True))["ok"]
