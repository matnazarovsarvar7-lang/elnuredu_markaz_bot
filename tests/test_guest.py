"""Tashqi foydalanuvchi: har xabarga javob, markazga savol, bir marta kiritilgan ism va raqam, to'liq o'chirish, sozlamalar, eslatma."""
from datetime import date, datetime, timedelta

import pytest
from aiogram import Dispatcher
from aiogram.types import CallbackQuery, Chat, Contact, Message, Sticker, Update, User
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot import center, guest, handlers, leads, olymp, online, onboard, revise, terms
from app.bot import weblogin
from app.db.models import Base, Lead, LearnProgress, LearnQuestion, LearnRun, LearnTopic, Moc, MocSeat, NurTx, Setting, Staff
from app.logic import moc as M
from app.logic import onboard as OB
from app.logic import terms as T
from tests.test_goal import _cfg

RS = (guest, center, revise, terms, onboard, online, olymp, leads, handlers)


class TgBot:
    id = 1

    def __init__(self):
        self.out = []

    async def __call__(self, method, *a, **k):
        self.out.append(method)
        return True

    async def set_chat_menu_button(self, *a, **k): pass

    async def send_message(self, chat_id, text, **k):
        self.out.append(type("Out", (), {"chat_id": chat_id, "text": text, **k})())


@pytest.fixture
async def w(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    from app.bot import notify
    for m in (*RS, notify):
        monkeypatch.setattr(m, "Session", sess)

    async def uname(bot): return "test_bot"
    monkeypatch.setattr(onboard, "_uname", uname)
    monkeypatch.setattr("app.bot.cabinet._uname", uname)
    monkeypatch.setattr("app.config.settings.print_host", "x.uz")
    guest._ASKED.clear()
    bot, dp, n = TgBot(), Dispatcher(), iter(range(1, 999))
    for m in RS:                                                  # app/main.py dagi tartib
        m.router._parent_router = None
        dp.include_router(m.router)

    class X:
        db = sess
        b = bot

        async def _feed(self, **k):
            bot.out.clear()
            await dp.feed_update(bot, Update(update_id=next(n), **k))
            return "\n".join((getattr(x, "text", None) or getattr(x, "caption", None) or type(x).__name__) for x in bot.out)

        def _msg(self, tg, **k):
            return Message(message_id=next(n), date=datetime.now(), chat=Chat(id=tg, type="private"), from_user=User(id=tg, is_bot=False, first_name="Vali"), **k)

        async def say(self, tg, text=None, **k):
            return await self._feed(message=self._msg(tg, text=text, **k))

        async def tap(self, tg, data):
            return await self._feed(callback_query=CallbackQuery(id="1", from_user=User(id=tg, is_bot=False, first_name="Vali"), chat_instance="1",
                                                                 message=self._msg(tg, text="x"), data=data))

        def kb(self):
            return [b.callback_data or b.web_app.url for x in bot.out if getattr(getattr(x, "reply_markup", None), "inline_keyboard", None)
                    for r in x.reply_markup.inline_keyboard for b in r]

        async def add(self, *rows):
            async with sess() as s:
                s.add_all(rows)
                await s.commit()

        async def profile(self, tg):
            async with sess() as s:
                await OB.save(s, tg, "Aliyev Vali", "+998901112233")
                await T.agree(s, tg, "katta", "bot")
                await s.commit()
    yield X()
    for m in RS:
        m.router._parent_router = None
    await eng.dispose()


def staff(tg, role):
    return Staff(full_name=f"X {role} {tg}", tg_id=tg, roles=role, current_role=role, phone=f"+99890000{tg:04d}")


async def test_never_silent(w):
    st = Sticker(file_id="a", file_unique_id="b", type="regular", width=1, height=1, is_animated=False, is_video=False)
    for out in (await w.say(7, "salom, narxi qancha?"), await w.say(7, sticker=st)):
        assert "Sizga qaysi biri kerak" in out and "gs:ask" in w.kb()
    assert "Boshlaymizmi" in await w.tap(7, "gs:test")                       # profili yo'q: avval ro'yxatdan o'tish
    await w.profile(7)
    await w.tap(7, "gs:test")
    assert any("/o/c?b=test_bot" in x for x in w.kb())
    await w.say(7, "/imtihonlar")
    assert any(x.endswith("tab=moc") for x in w.kb())
    out = await w.say(8, contact=Contact(phone_number="998901234567", first_name="A", user_id=8))
    assert "topilmadi" not in out and "raqamingizni oldim" in out


async def test_question_reaches_admin_and_back(w):
    await w.add(staff(50, "admin"), staff(51, "admin"))
    assert "Davom etishdan oldin" in await w.say(7, "/savol")                # rozilik, keyin savol davom etadi
    assert "bitta xabarda yozing" in await w.tap(7, "rzok:k:savol")
    out = await w.say(7, "Fizika kursi bormi?")
    assert "yetkazildi" in out and {x.chat_id for x in w.b.out if type(x).__name__ == "CopyMessage"} == {50, 51}
    assert "gsr:7" in w.kb()
    assert "Faqat admin" in await w.tap(8, "gsr:7")
    await w.tap(50, "gsr:7")
    out = await w.say(50, "Ha, bor.")
    assert "Javob yuborildi" in out and [x.chat_id for x in w.b.out if type(x).__name__ == "CopyMessage"] == [7]
    assert "javob berdi" in out                                             # ikkinchi admin ortiqcha javob yozmaydi
    for _ in range(4):
        await w.tap(7, "gs:ask")
        await w.say(7, "yana")
    await w.tap(7, "gs:ask")
    assert "5 tagacha" in await w.say(7, "yana")


async def test_profile_is_not_asked_twice(w):
    st = online.now() + timedelta(days=3)
    a, b = (Moc(kind="moc", title=t, spec=M.PRESETS["ms"][1], date=st.date(), status="tayyor", meta={**_cfg(st), "public": True}, keys={}, price=0) for t in ("A", "B"))
    await w.add(a, b)
    await w.profile(7)
    assert "1112233"[-4:] in await w.say(7, f"/start o{a.id}") and "onrg:1" in w.kb()
    assert "ro'yxatdan o'tdingiz" in await w.tap(7, "onrg:1")
    assert "eskirgan" in await w.tap(7, "onrg:1")
    await w.say(7, f"/start o{b.id}")
    await w.tap(7, "onrg:0")
    assert "<b>Karimov Ali</b>" in await w.say(7, "Karimov Ali")
    async with w.db() as s:
        assert [(z.name, z.phone) for z in (await s.execute(select(MocSeat).order_by(MocSeat.id))).scalars()] == [("Aliyev Vali", "+998901112233"), ("Karimov Ali", "+998901112233")]
    await w.tap(7, "obw:apply")                                              # kurs arizasi
    await w.tap(7, "apw:me")
    assert "qabul qilindi" in await w.tap(7, "aps:-") and "gs:test" in w.kb()
    async with w.db() as s:
        x = (await s.execute(select(Lead))).scalar_one()
        assert (x.child_name, x.phone, x.tg_id) == ("Aliyev Vali", "+998901112233", 7)
        r = await OB.results(s)
        assert r["apply"] == 1 and r["test"] == 0
    assert "Ism-familiyani to'liq" in (await w.tap(7, "obw:apply"), await w.tap(7, "apw:other"), await w.say(7, "/xx"))[2]


async def test_link_registration_creates_profile(w):
    st = online.now() + timedelta(days=3)
    a = Moc(kind="moc", title="A", spec=M.PRESETS["ms"][1], date=st.date(), status="tayyor", meta={**_cfg(st), "public": True}, keys={}, price=0)
    await w.add(a)
    await w.say(9, f"/start o{a.id}")
    await w.tap(9, f"rzok:v:o{a.id}")
    await w.say(9, "Karimov Ali")
    assert "ro'yxatdan o'tdingiz" in await w.say(9, contact=Contact(phone_number="998901234567", first_name="A", user_id=9))
    async with w.db() as s:
        assert (await OB.get(s, 9))["name"] == "Karimov Ali"
    await w.say(9, "/start")
    assert "onmy" in w.kb()
    assert "Mening imtihonlarim" in await w.tap(9, "onmy")


async def test_erase_removes_names(w):
    await w.profile(7)
    await w.add(Lead(tg_id=7, phone="+998901112233", child_name="Aliyev Vali"), Lead(tg_id=7, phone="+998901112233", child_name="O'quvchi", status="oquvchi"),
                Setting(key="nur_ref:7", value={"by": 5}), Setting(key="nur_inv:5", value={"list": [7, 8]}), Setting(key="rev:7", value={"n": 1}),
                NurTx(tg_id=7, amount=30, kind="invite_to", ref="7", reason="a"), NurTx(tg_id=5, amount=30, kind="invite_by", ref="7", reason="Do'stingiz Aliyev V. imtihonni tugatdi"))
    assert "O'chirildi" in await w.tap(7, "obw:del")
    async with w.db() as s:
        a, b = (await s.execute(select(Lead).order_by(Lead.id))).scalars()
        assert (a.child_name, a.phone, a.tg_id, a.status) == ("O'chirilgan", None, None, "rad") and b.child_name == "O'quvchi"
        t = (await s.execute(select(NurTx))).scalars().all()
        assert [(x.tg_id, "Aliyev" in x.reason) for x in t] == [(5, False)]
        assert (await s.get(Setting, "nur_inv:5")).value == {"list": [8]}
        assert not [k for k in (await s.execute(select(Setting.key))).scalars() if k.endswith(":7")]


async def test_boss_fills_center_and_subjects(w):
    await w.add(staff(60, "rahbar"))
    assert "administrator aytadi" in await w.say(7, "/aloqa")                # to'ldirilmagan bo'lim ko'rinmaydi
    assert "Faqat rahbar" in await w.tap(7, "mrk:menu")
    await w.tap(60, "mrk:f:xarita")
    assert "https://" in await w.say(60, "ftp://x")
    await w.say(60, "https://maps.example/x")
    await w.tap(60, "mrk:f:manzil")
    assert "Saqlandi" in await w.say(60, "Sinov <ko'chasi>")
    await w.tap(60, "mrk:add:kurs")
    await w.say(60, "Matematika\n9-sinf\n-\n300 000")
    out = await w.say(7, "/aloqa")
    assert "Sinov &lt;ko" in out and "• Matematika, 9-sinf, 300 000" in out and "Ustozlar" not in out and "Ish vaqti" not in out
    await w.tap(60, "mrk:del:kurs:0")
    assert "Matematika" not in await w.say(7, "/aloqa")
    assert "Kamida bitta" in await w.tap(60, "fnl:0")
    await w.tap(60, "fnl:3")
    async with w.db() as s:
        assert (await s.get(Setting, "subjects_active")).value == {"list": ["Matematika", "Fizika"]}


async def test_revise_reminder(w):
    t = date(2026, 12, 20)
    await w.add(LearnTopic(code="a", track="m2", pos=1, sec_n=1, sec="S", title="Konus"), LearnTopic(code="b", track="m2", pos=2, sec_n=1, sec="S", title="Savolsiz"),
                LearnQuestion(topic="a", text="?", options=["1", "2"], answer=0),
                *[LearnProgress(tg_id=x, topic=c, rev_stage=0, rev_due=t) for x, c in ((7, "a"), (7, "b"), (8, "b"))])
    w.b.out.clear()
    assert await revise.revise_job(w.b, t) == 1
    assert w.b.out[0].chat_id == 7 and "Konus" in w.b.out[0].text and "Savolsiz" not in w.b.out[0].text
    assert await revise.revise_job(w.b, t + timedelta(days=2)) == 0          # 3 kunda bir marta
    assert [await revise.revise_job(w.b, t + timedelta(days=d)) for d in (3, 6, 9, 12)] == [1, 1, 0, 0]      # javobsiz qolsa to'xtaydi
    await w.add(LearnRun(token="t", tg_id=7, kind="takror", qids=[], perms=[], ans=[], created_at=datetime(2026, 12, 27), finished_at=datetime(2026, 12, 27)))
    assert await revise.revise_job(w.b, t + timedelta(days=15)) == 1
    await w.tap(7, "rvoff")
    assert await revise.revise_job(w.b, t + timedelta(days=30)) == 0
    assert "yoqildi" in await w.say(7, "/eslatma")
    assert await revise.revise_job(w.b, t + timedelta(days=30)) == 1


async def test_profile_texts_fit_and_keep_handmade():
    assert len(guest.SHORT) <= 120 and len(guest.ABOUT) <= 512
    calls = []

    class B:
        async def set_my_commands(self, c, scope): calls.append(("cmd", scope.type))
        async def get_my_short_description(self): return type("D", (), {"short_description": ""})
        async def get_my_description(self): return type("D", (), {"description": "Qo'lda yozilgan"})
        async def set_my_short_description(self, x): calls.append("short")
        async def set_my_description(self, x): calls.append("about")
    await guest.setup_profile(B())
    assert calls == [("cmd", "all_private_chats"), "short"]
