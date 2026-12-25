"""Butun platforma boshidan oxirigacha: haqiqiy app.main (hamma routerlar, middleware, veb-server), faqat Telegram o'rnida soxta sessiya.

Alohida jarayonda ishlaydi (tests/test_e2e.py): DATABASE_URL, PRINT_HOST, PRINT_API_PORT, BOT_TOKEN muhitdan olinadi.
Yo'l: rahbar sozlaydi → yangi odam ro'yxatdan o'tadi → savol, ariza → saytga kirish → Konus testi va vazifasi → takrorlash →
pullik imtihon: Nur chegirmasi, chek, moliya tasdig'i, test, natija → ma'lumotni o'chirish. KEEP=1 — server ochiq qoladi.
"""
import asyncio
import hashlib
import hmac
import json
import os
import time
from datetime import datetime, timedelta
from urllib.parse import urlencode

import aiohttp
from aiogram.client.session.base import BaseSession
from aiogram.methods import CopyMessage, EditMessageText, GetMe, GetMyDescription, GetMyShortDescription, SendMessage, SendPhoto
from aiogram.types import (BotDescription, BotShortDescription, CallbackQuery, Chat, Contact, Message, MessageId, PhotoSize, Update, User)
from sqlalchemy import select

import app.main as main
from app.config import settings

BOSS, ADMIN, FIN, A, B = 100, 101, 102, 200, 201
OUT, ids = [], iter(range(10, 10 ** 6))


class Tg(BaseSession):
    async def close(self): pass

    async def stream_content(self, *a, **k):
        yield b""

    async def make_request(self, bot, method, timeout=None):
        OUT.append(method)
        if isinstance(method, GetMe):
            return User(id=1, is_bot=True, first_name="b", username="test_bot")
        if isinstance(method, GetMyDescription):
            return BotDescription(description="")
        if isinstance(method, GetMyShortDescription):
            return BotShortDescription(short_description="")
        if isinstance(method, CopyMessage):
            return MessageId(message_id=next(ids))
        if type(method).__returning__ is Message or isinstance(method, (EditMessageText, SendMessage)):
            return Message(message_id=next(ids), date=datetime.now(), chat=Chat(id=int(method.chat_id or 0), type="private"),
                           photo=[PhotoSize(file_id="p", file_unique_id="p", width=1, height=1)] if isinstance(method, SendPhoto) else None).as_(bot)
        return True


def init(uid):
    d = {"auth_date": str(int(time.time())), "user": json.dumps({"id": uid, "first_name": "Vali"})}
    sec = hmac.new(b"WebAppData", settings.bot_token.encode(), hashlib.sha256).digest()
    d["hash"] = hmac.new(sec, "\n".join(f"{k}={v}" for k, v in sorted(d.items())).encode(), hashlib.sha256).hexdigest()
    return urlencode(d)


def text(to=None):
    return "\n".join((getattr(x, "text", None) or getattr(x, "caption", None) or "") for x in OUT if to is None or getattr(x, "chat_id", None) == to)


def buttons():
    return {b.text: b for x in OUT if getattr(getattr(x, "reply_markup", None), "inline_keyboard", None) for r in x.reply_markup.inline_keyboard for b in r}


def need(cond, what):
    if not cond:
        raise SystemExit(f"XATO: {what}\n--- oxirgi xabarlar:\n{text()[-1500:]}\n--- tugmalar: {list(buttons())[-20:]}")
    print("✓", what, flush=True)


async def journey(dp, bot):
    from app.bot import online, revise
    from app.db.models import LearnProgress, LearnQuestion, LearnRun, LearnTopic, Moc, MocSeat, NurTx, ServiceSale, Setting, Staff
    from app.db.session import Session
    from app.logic import moc as M

    def msg(uid, **k):
        return Message(message_id=next(ids), date=datetime.now(), chat=Chat(id=uid, type="private"), from_user=User(id=uid, is_bot=False, first_name="Vali"), **k)

    async def feed(**k):
        OUT.clear()
        await dp.feed_update(bot, Update(update_id=next(ids), **k))
        await asyncio.sleep(0)
    say = lambda uid, t=None, **k: feed(message=msg(uid, text=t, **k))                                             # noqa: E731
    tap = lambda uid, data: feed(callback_query=CallbackQuery(id="1", from_user=User(id=uid, is_bot=False, first_name="Vali"),        # noqa: E731
                                                              chat_instance="1", message=msg(uid, text="x"), data=data))
    phone = lambda uid, n: say(uid, contact=Contact(phone_number=n, first_name="V", user_id=uid))                   # noqa: E731
    photo = lambda uid: say(uid, photo=[PhotoSize(file_id="chek", file_unique_id="u", width=9, height=9)])          # noqa: E731

    async with Session() as s:
        for tg, role in ((BOSS, "rahbar"), (ADMIN, "admin"), (FIN, "moliya")):
            s.add(Staff(full_name=f"Xodim {role}", tg_id=tg, roles=role, current_role=role, phone=f"+99890000{tg:04d}"))
        await s.commit()
    # ---------- rahbar ----------
    await say(BOSS, "/start")
    need("Rahbar" in text(), "rahbar menyusi ochiladi")
    await say(BOSS, "🛠 Sozlamalar")
    need({"mrk:menu", "fnl:menu", "nurc:menu"} <= {b.callback_data for b in buttons().values()}, "sozlamalarda yangi bo'limlar")
    await tap(BOSS, "mrk:f:manzil")
    await say(BOSS, "Sinov ko'chasi, 1-uy")
    await tap(BOSS, "nurc:rate")
    await say(BOSS, "100")
    await tap(BOSS, "nurc:pct")
    await say(BOSS, "20")
    need("Chegirma yoqilgan" in text(), "Nur chegirmasi rahbar qiymat kiritgach yoqiladi")
    # ---------- yangi odam ----------
    await say(A, "salom")
    need("Sizga qaysi biri kerak" in text(), "notanish odam yozsa, bot javob beradi")
    await say(A, "/start")
    need(any(isinstance(x, SendPhoto) for x in OUT) and "🚀 Boshlash" in buttons(), "rasmli salomlashuv")
    await tap(A, "obw:go")
    need("Davom etishdan oldin" in text(), "ismdan oldin rozilik so'raladi")
    await tap(A, "rzok:k:new")
    await say(A, "Aliyev Vali")
    await phone(A, "998901112233")
    need("Tanishdik" in text() and list(buttons()) == ["🚀 Boshlash"], "ro'yxatdan o'tgach bitta «Boshlash» tugmasi chiqadi")
    await say(A, "/aloqa")
    need("chasi, 1-uy" in text(), "rahbar yozgan manzil /aloqa da chiqadi")
    await tap(A, "gs:ask")
    await say(A, "Fizika bormi?")
    need(any(isinstance(x, CopyMessage) and x.chat_id == ADMIN for x in OUT), "savol adminga boradi")
    await tap(ADMIN, f"gsr:{A}")
    await say(ADMIN, "Ha, bor")
    need(any(isinstance(x, CopyMessage) and x.chat_id == A for x in OUT), "admin javobi odamga qaytadi")
    await tap(A, "obw:apply")
    await tap(A, "apw:me")
    await tap(A, "aps:-")
    need("Yangi ariza" in text(ADMIN) and "qabul qilindi" in text(A), "kurs arizasi adminga boradi")
    # ---------- sayt ----------
    U = f"http://127.0.0.1:{settings.print_api_port}"
    async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True), headers={"X-Elnur": "1", "X-Forwarded-Proto": "http"}) as web:
        async def api(path, **d):
            async with web.post(U + path, json=d) as r:
                return r.status, await r.json()

        async with web.get(U + "/") as r:
            need(r.status == 200 and "<html" in await r.text(), "sayt ochiladi")
        c, r = await api("/s/api/login/start")
        need(c == 400 and r.get("terms"), "saytda roziliksiz kirib bo'lmaydi")
        c, r = await api("/s/api/login/start", v=1, rozi="katta")
        await say(A, "/start " + r["link"].split("start=")[1])
        need(str(r["num"]) in buttons() and getattr(buttons()["❌ Bu men emasman"], "style", None) is None, "saytga kirish raqami botga keladi")
        await tap(A, buttons()[str(r["num"])].callback_data)
        c, r = await api("/s/api/login/poll")
        need(r.get("status") == "ok", "saytga kirildi")
        _, r = await api("/s/api/login/init", init=init(A))
        need(r.get("status") == "ok", "bot ichidan saytga parolsiz kirish")

        _, r = await api("/s/api/me")
        need([x["f"] for x in r["ways"]] == ["Matematika", "Fizika", "Biologiya"] and r["ways"][0]["why"] == ["noldan", "milliy", "attest"]
             and "Tarix" in r["nofan"] and r["user"]["way"] is None, "kirishda faqat bor fanlar va maqsadlar taklif qilinadi")
        need((await api("/s/api/way", f="Tarix", why="milliy", lvl="0", k="m2"))[0] == 400, "yo'q fan tanlanmaydi")
        await api("/s/api/way", f="Matematika", why="milliy", lvl="0", k="gm")
        await api("/s/api/wish", list=["Tarix"])
        u = (await api("/s/api/me"))[1]["user"]
        need(u["way"] == {"f": "Matematika", "why": "milliy", "lvl": "0", "k": "gm"} and u["wish"] == ["Tarix"], "tanlov saqlanadi, qayta so'ralmaydi")
        await tap(BOSS, "fnl:menu")
        need("Tarix (1 kishi)" in text(), "rahbar kutilayotgan fanni ko'radi")

        async def solve(kind, ref, wrong=0):
            _, q = await api("/s/api/run/start", kind=kind, ref=ref)
            assert q.get("run"), (kind, ref, q)
            need(not any("a" in x for x in q["qs"]), f"{kind}: javob kaliti oldindan berilmaydi ({len(q['qs'])} savol)")
            async with Session() as s:
                run = (await s.execute(select(LearnRun).where(LearnRun.token == q["run"]))).scalar_one()
                key = [p.index((await s.get(LearnQuestion, i)).answer) for i, p in zip(run.qids, run.perms)]
            for i, a in enumerate(key):
                await api("/s/api/run/answer", run=q["run"], i=i, a=a if i >= wrong else (a + 1) % len(q["qs"][i]["o"]))
            _, x = await api("/s/api/run/finish", run=q["run"])
            assert x.get("ok"), x
            return (await api("/s/api/run/result", run=q["run"]))[1]
        _, r = await api("/s/api/topic", code="gm-73")
        need(r.get("ok") and "Konus" in json.dumps(r), "Konus mavzusi ochiladi")
        r = await solve("test", "gm-73", wrong=3)
        need(r.get("ok") and r["g"] == 12 and r["p"] == 80 and r["items"][0]["s"], "Konus testi natijasi va yechimlar")
        await solve("mashq", "gm-73")
        async with Session() as s:
            p = (await s.execute(select(LearnProgress).where(LearnProgress.tg_id == A, LearnProgress.topic == "gm-73"))).scalar_one()
            need(p.best == 80 and p.rev_due, "o'zlashtirish foizi yozildi, takrorlash kuni belgilandi")
            day = p.rev_due
            p.rev_due = datetime.now().date()
            await s.commit()
        OUT.clear()
        need(await revise.revise_job(bot, max(day, datetime.now().date())) == 1 and "Konus" in text(A), "takrorlash eslatmasi keladi")
        await solve("takror", "")
        # ---------- pullik imtihon ----------
        st = online.now() - timedelta(minutes=5)
        async with Session() as s:
            boss = (await s.execute(select(Staff).where(Staff.tg_id == BOSS))).scalar_one()
            m = Moc(kind="moc", title="Sinov MOC", spec=M.PRESETS["ms"][1], date=st.date(), status="tayyor", keys={}, price=30000, created_by=boss.id,
                    meta={"online": {"start": st.isoformat(), "end": (st + timedelta(hours=3)).isoformat(), "minutes": 150, "mode": "fix"}, "public": True})
            s.add_all([m, Setting(key="online_card", value={"text": "0000 SINOV"}), NurTx(tg_id=A, amount=90, kind="invite_by", ref="1", reason="sinov")])
            await s.flush()
            n = M.parse_spec(m.spec).n_questions
            mid = m.id
            await s.commit()
        await say(A, f"/start o{mid}")
        await tap(A, "onrg:1")
        nur = next((b for t, b in buttons().items() if t.startswith("💎")), None)
        need(nur and "60 Nur bilan 6 000" in nur.text, "imtihonga yozilish va chegirma taklifi (20% gacha)")
        await tap(A, nur.callback_data)
        need("24 000" in text(), "Nur chegirmasi to'lovdan ayrildi")
        async with Session() as s:
            z = (await s.execute(select(MocSeat).where(MocSeat.moc_id == mid))).scalar_one()
        await tap(A, f"nurq:{z.id}")
        need("30 000" in text() and "chegirmasi" not in text(), "chegirmani qaytarib olsa bo'ladi")
        await tap(A, f"nurp:{z.id}")
        c, r = await api("/o/api/start", init=init(A), m=mid)
        need(c == 402, "to'lamagan odam testni ocha olmaydi")
        await photo(A)
        need("24 000" in text(FIN) and getattr(buttons()["✅ Tasdiqlash"], "style", None) == "success" and
             getattr(buttons()["❌ Rad etish"], "style", None) == "danger", "chek moliyaga boradi, tugmalar yashil va qizil")
        await tap(A, f"nurq:{z.id}")
        need(any(getattr(x, "show_alert", False) for x in OUT), "chek yuborilgach chegirma o'zgarmaydi")
        await tap(FIN, f"onpay:{z.id}:1")
        await tap(FIN, f"onpay:{z.id}:1")
        async with Session() as s:
            need([x.amount for x in (await s.execute(select(ServiceSale))).scalars()] == [24000], "tushumga haqiqiy summa bir marta yozildi")
        c, r = await api("/o/api/start", init=init(A), m=mid)
        need(r.get("ok") and r["n"] == n, "test ochildi")
        need((await api("/o/api/start", init=init(B), m=mid))[0] == 404, "yozilmagan odam testni ocha olmaydi")
        ans = "A" * n
        await api("/o/api/save", m=mid, z=r["seat"], t=r["token"], a=ans)
        _, r = await api("/o/api/submit", m=mid, z=r["seat"], t=r["token"], a=ans)
        need(r.get("submitted"), "javoblar topshirildi")
        c, _ = await api("/o/api/result", init=init(A), z=z.id)
        need(c == 425, "natija muddatdan oldin ko'rinmaydi")
        async with Session() as s:
            m = await s.get(Moc, mid)
            m.keys = {"A": "A" * n}
            await s.commit()
        OUT.clear()
        await online.close(bot, mid, force=True)
        need("Sinov MOC" in text(A) and "Sinov MOC" in text(BOSS), "natija qatnashchiga, xulosa rahbarga boradi")
        c, r = await api("/o/api/result", init=init(A), z=z.id)
        need(c == 200 and r["ok"], "natija sahifasi ochiladi")
        need((await api("/o/api/result", init=init(B), z=z.id))[0] == 403, "boshqa odam natijani ko'ra olmaydi")
        c, r = await api("/o/api/home", init=init(A))
        need(c == 200 and r["center"]["markaz"]["manzil"] and r["history"] and r["nur"] == 30, "kabinet: natija, Nur va markaz ma'lumoti")
        need((await api("/o/api/home", init=init(A)[:-4] + "0000"))[0] == 403, "soxta imzo bilan kabinet ochilmaydi")
        # ---------- xodimlar uchun ----------
        await say(BOSS, "/voronka")
        need("Test yoki imtihonni tugatdi: <b>1</b>" in text(), "rahbar voronkani ko'radi")
        await tap(A, "obw:del")
        async with Session() as s:
            left = [k for k in (await s.execute(select(Setting.key))).scalars() if k.endswith(f":{A}")]
            need(not left and not (await s.execute(select(LearnRun).where(LearnRun.tg_id == A))).first(), "/ochir shaxsiy yozuvlarni o'chiradi")
        need((await api("/s/api/me"))[1]["user"] is None, "o'chirgach saytdan ham chiqadi")


async def run():
    done = {}

    async def polling(self, bot, *a, **k):
        await journey(self, bot)
        done["ok"] = True
        if os.environ.get("KEEP"):
            await asyncio.sleep(3600)
    main.Dispatcher.start_polling = polling
    real = main.Bot
    main.Bot = lambda token, **k: real(token, session=Tg(), **k)
    await main.main()
    print("TAYYOR" if done else "TUGAMADI", flush=True)
    os._exit(0 if done else 1)


if __name__ == "__main__":
    asyncio.run(run())
