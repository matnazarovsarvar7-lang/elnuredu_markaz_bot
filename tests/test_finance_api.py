"""Moliya/rahbar: to'lovni Mini App'da kiritish va qarzdorlar. Bot bilan bir xil servis, takroriy bosishdan himoya."""
from datetime import date, time

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import family_api as F
from app import online_api as API
from app.bot import payments as PM
from app.db.models import Base, Enrollment, Group, Parent, Payment, Setting, Staff, Student, StudentParent
from tests.test_goal import _init


class Bot:
    def __init__(self): self.sent = []
    async def send_message(self, chat_id, text, **kw): self.sent.append((chat_id, text))
    async def send_photo(self, chat_id, *a, **kw): self.sent.append((chat_id, "photo"))


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    monkeypatch.setattr(PM, "Session", sess)
    import sys
    for _n, _m in list(sys.modules.items()):
        if _n.startswith("app.") and hasattr(_m, "Session"):
            monkeypatch.setattr(_m, "Session", sess)
    from app.db import session as DS
    monkeypatch.setattr(DS, "Session", sess)
    monkeypatch.setattr(F, "_today", lambda: date(2026, 12, 1))
    monkeypatch.setattr(PM, "today", lambda: date(2026, 12, 1))
    async with sess() as s:
        fin = Staff(full_name="Moliya", tg_id=31, roles="moliya", current_role="moliya", phone="+998900000031")
        boss = Staff(full_name="Rahbar", tg_id=32, roles="rahbar", current_role="rahbar", phone="+998900000032")
        adm = Staff(full_name="Admin", tg_id=33, roles="admin", current_role="admin", phone="+998900000033")
        tea = Staff(full_name="Ustoz", tg_id=34, roles="oqituvchi", current_role="oqituvchi", phone="+998900000034")
        g = Group(name="9-sinf", days="har", start_time=time(16, 0))
        a, b = Student(full_name="Ali Valiyev"), Student(full_name="Bobur Karimov")
        par = Parent(full_name="Ota", phone="+998900001234", tg_id=77)
        s.add_all([fin, boss, adm, tea, g, a, b, par]); await s.flush()
        s.add(StudentParent(student_id=a.id, parent_id=par.id))
        for st in (a, b):
            s.add(Enrollment(student_id=st.id, group_id=g.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1)))
        await s.commit()
        ids = (a.id, b.id)
    app = web.Application()
    app["bot"] = Bot()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess, c.bot, c.ids = sess, app["bot"], ids
        yield c
    await eng.dispose()


async def _p(cli, path, tg, **kw):
    return await (await cli.post(path, json={"init": _init(tg), **kw})).json()


async def test_only_finance_and_boss(cli):
    for tg in (33, 34, 999):
        assert not (await _p(cli, "/o/api/fin/find", tg, q="Ali"))["ok"]
        assert not (await _p(cli, "/o/api/fin/pay", tg, sid=cli.ids[0], amount=1000, method="naqd"))["ok"]
    assert (await cli.post("/o/api/fin/find", json={"q": "Ali"})).status == 403


async def test_find_and_student_no_full_phone(cli):
    r = await _p(cli, "/o/api/fin/find", 31, q="vali")
    assert [x["name"] for x in r["items"]] == ["Ali Valiyev"] and "+998" not in str(r)
    assert not (await _p(cli, "/o/api/fin/find", 31, q="a"))["items"]            # 2 harfdan kam
    st = await _p(cli, "/o/api/fin/student", 31, sid=cli.ids[0])
    assert st["ok"] and st["name"] == "Ali Valiyev" and st["debt"] > 0 and "+998" not in str(st)
    assert st["parts"][0]["g"] == "9-sinf"


async def test_cash_payment_confirms_notifies_and_dedupes(cli):
    sid = cli.ids[0]
    st = await _p(cli, "/o/api/fin/student", 31, sid=sid)
    r = await _p(cli, "/o/api/fin/pay", 31, sid=sid, amount=100000, method="naqd")
    assert r["ok"] and not r["pending"] and r["debt"] == st["debt"] - 100000
    assert any(c == 77 for c, _ in cli.bot.sent) and any(c == 32 for c, _ in cli.bot.sent)   # ota-ona va rahbar
    again = await _p(cli, "/o/api/fin/pay", 31, sid=sid, amount=100000, method="naqd")
    assert not again["ok"] and "hozirgina" in again["error"]                  # qo'sh bosish
    async with cli.sess() as s:
        rows = (await s.execute(select(Payment))).scalars().all()
        assert len(rows) == 1 and rows[0].status == "tasdiq" and rows[0].method == "naqd"


async def test_card_by_finance_goes_to_boss_but_boss_confirms_directly(cli):
    a, b = cli.ids
    r = await _p(cli, "/o/api/fin/pay", 31, sid=a, amount=50000, method="karta")
    assert r["ok"] and r["pending"]
    assert any(c == 32 and "tasdiq kutilmoqda" in t for c, t in cli.bot.sent)
    assert not any(c == 77 for c, _ in cli.bot.sent)                          # tasdiqlanmaguncha ota-onaga chek bormaydi
    r2 = await _p(cli, "/o/api/fin/pay", 32, sid=b, amount=50000, method="karta")
    assert r2["ok"] and not r2["pending"]
    async with cli.sess() as s:
        got = {p.status for p in (await s.execute(select(Payment))).scalars()}
        assert got == {"kutilmoqda", "tasdiq"}


async def test_bad_input(cli):
    sid = cli.ids[0]
    for body in ({"amount": 0}, {"amount": -5}, {"amount": "x"}, {"amount": 300_000_000}, {"amount": 1000, "method": "ijtimoiy"}):
        r = await _p(cli, "/o/api/fin/pay", 31, sid=sid, **{"method": "naqd", **body})
        assert not r["ok"], body
    assert not (await _p(cli, "/o/api/fin/pay", 31, sid=999999, amount=1000, method="naqd"))["ok"]
    assert not (await _p(cli, "/o/api/fin/pay", 31, sid=sid, eid=999999, amount=1000, method="naqd"))["ok"]


async def test_debts_permissions(cli):
    # moliya: oyning 25-sanasigacha yopiq (bugun 1-dekabr); rahbar — doim
    assert not (await _p(cli, "/o/api/fin/debts", 31))["ok"]
    from datetime import date as _d
    from app import family_api as _F
    _F._today = lambda: _d(2026, 12, 26)         # fixture teardown asl qiymatni tiklaydi
    r = await _p(cli, "/o/api/fin/debts", 31)
    assert r["ok"] and len(r["items"]) == 2 and r["total"] > 0 and "+998" not in str(r)
    assert not (await _p(cli, "/o/api/fin/debts", 33))["ok"]                  # admin — hech qachon
    assert not (await _p(cli, "/o/api/fin/debts", 34))["ok"]
    async with cli.sess() as s:
        s.add(Setting(key="admin_sees_debts", value={"on": True})); await s.commit()
    assert not (await _p(cli, "/o/api/fin/debts", 33))["ok"]                  # eski «ruxsat» sozlamasi ham ochmaydi


def test_debt_list_state_rules():
    from app import services as S
    assert S.debt_list_state("moliya", date(2026, 12, 25))[0] is False
    assert S.debt_list_state("moliya", date(2026, 12, 26))[0] is True
    assert S.debt_list_state("rahbar", date(2026, 12, 1))[0] is True
    for d in (date(2026, 12, 1), date(2026, 12, 30)):
        assert S.debt_list_state("admin", d)[0] is False and S.debt_list_state("oqituvchi", d)[0] is False


async def test_pay_undo_only_by_enterer(cli):
    sid = cli.ids[0]
    r = await _p(cli, "/o/api/fin/pay", 31, sid=sid, amount=100_000, method="naqd")
    assert r["ok"] and r["pid"]
    assert not (await _p(cli, "/o/api/fin/pay/undo", 34, pid=r["pid"]))["ok"]      # o'qituvchi — yo'q
    assert not (await _p(cli, "/o/api/fin/pay/undo", 32, pid=r["pid"]))["ok"]      # boshqa xodim (rahbar ham) o'zinikini emas
    u = await _p(cli, "/o/api/fin/pay/undo", 31, pid=r["pid"])
    assert u["ok"] and u["sid"] == sid
    assert not (await _p(cli, "/o/api/fin/pay/undo", 31, pid=r["pid"]))["ok"]      # ikki marta bekor qilib bo'lmaydi
    async with cli.sess() as s:
        net = (await s.execute(select(func.coalesce(func.sum(Payment.amount), 0)))).scalar()
        assert net == 0                                                             # teskari yozuv qo'shildi, summa 0


async def test_close_cash_web(cli):
    r = await _p(cli, "/o/api/fin/close", 31, counted=500_000)
    assert r["ok"] and r["status"] in ("boshlang", "mos", "farq")
    assert not (await _p(cli, "/o/api/fin/close", 31, counted=500_000))["ok"]   # kuniga bir marta
    assert not (await _p(cli, "/o/api/fin/close", 34, counted=1))["ok"]          # o'qituvchi yopa olmaydi
    assert not (await _p(cli, "/o/api/fin/close", 31, counted="x"))["ok"]
    info = await _p(cli, "/o/api/fin/ho/info", 31)
    assert info["ok"] and info["close"]["done"] in ("mos", "farq")


async def test_close_zeroes_cash_by_handover(cli):
    from datetime import datetime, timedelta
    from app.bot import cash as CA
    async with cli.sess() as s:                                   # kassa 0 dan boshlangan, 500 000 naqd tushgan
        s.add(Setting(key="cash_opening", value={"amount": 0, "at": (datetime.utcnow() - timedelta(hours=2)).isoformat(timespec="seconds"),
                                                 "day": date.today().isoformat()}))
        eid = (await s.execute(select(Enrollment.id))).scalars().first()
        s.add(Payment(enrollment_id=eid, month="2026-12", amount=500_000, method="naqd", status="tasdiq", paid_date=date.today()))
        await s.commit()
    r = await _p(cli, "/o/api/fin/close", 31, counted=500_000)
    assert r["ok"] and r["status"] == "mos" and r["handed"] == 500_000
    async with cli.sess() as s:
        assert await CA.expected_cash(s) == 0                     # moliya kassasi nol
        pend = await CA._pending(s)
        assert [h.amount for h in pend] == [500_000]              # rahbar qabul qilishi kutilmoqda
    assert any(tg == 32 and "Inkassatsiya" in txt for tg, txt in cli.bot.sent)


async def test_finance_view_itemizes_boss_cash_and_zero_after_close(cli):
    from datetime import datetime, timedelta
    from app import staff_api as SA
    t = date.today()
    async with cli.sess() as s:
        s.add(Setting(key="cash_opening", value={"amount": 0, "at": (datetime.utcnow() - timedelta(hours=2)).isoformat(timespec="seconds"),
                                                 "day": t.isoformat()}))
        boss = (await s.execute(select(Staff).where(Staff.tg_id == 32))).scalar_one()
        eid = (await s.execute(select(Enrollment.id))).scalars().first()
        s.add(Payment(enrollment_id=eid, month="2026-12", amount=300_000, method="naqd", status="tasdiq",
                      paid_date=t, entered_by=boss.id))
        await s.commit()
    async with cli.sess() as s:
        v = await SA.finance_view(s, t)
    assert v["cash"] == 300_000 and v["income"] == 300_000          # rahbar kiritgan naqd moliya kassasida ham ko'rinadi
    it = v["today_pays"]["items"][0]
    assert it["by"] == "Rahbar" and it["student"] == "Ali Valiyev" and v["today_pays"]["by_method"] == {"naqd": 300_000}
    assert v["cash_closed"] is None
    assert (await _p(cli, "/o/api/fin/close", 31, counted=300_000))["ok"]
    async with cli.sess() as s:
        v = await SA.finance_view(s, t)
    assert v["cash"] == 0 and v["cash_closed"]["given"] == 300_000   # yopilgach kassa nol


async def test_boss_flow_endpoint(cli):
    t = F._today()
    async with cli.sess() as s:
        eid = (await s.execute(select(Enrollment.id))).scalars().first()
        s.add(Payment(enrollment_id=eid, month="2026-12", amount=400_000, method="karta", status="tasdiq", paid_date=t))
        await s.commit()
    assert not (await _p(cli, "/o/api/boss/flow", 31, m="oy"))["ok"]          # moliya ko'ra olmaydi
    assert not (await _p(cli, "/o/api/boss/flow", 32, m="x"))["ok"]
    for m in ("kun", "hafta", "oy", "chorak", "yil"):
        r = await _p(cli, "/o/api/boss/flow", 32, m=m)
        assert r["ok"] and r["cur"]["tushum"] == 400_000 and r["rows"], m


async def test_pays_by_date_and_student_history(cli):
    from datetime import timedelta
    t = date.today()
    async with cli.sess() as s:
        eid = (await s.execute(select(Enrollment.id))).scalars().first()
        boss = (await s.execute(select(Staff).where(Staff.tg_id == 32))).scalar_one()
        sid = (await s.execute(select(Enrollment.student_id).where(Enrollment.id == eid))).scalar_one()
        s.add_all([Payment(enrollment_id=eid, month="2026-12", amount=300_000, method="naqd", status="tasdiq", paid_date=t, entered_by=boss.id),
                   Payment(enrollment_id=eid, month="2026-11", amount=250_000, method="karta", status="tasdiq", paid_date=t - timedelta(days=3)),
                   Payment(enrollment_id=eid, month="2026-12", amount=50_000, method="karta", status="kutilmoqda", paid_date=t)])
        await s.commit()
    r = await _p(cli, "/o/api/fin/pays", 31, d1=t.isoformat())                # moliya: bugun
    assert r["ok"] and r["n"] == 1 and r["total"] == 300_000 and r["waiting"] == 1
    assert {x["by"] for x in r["items"]} >= {"Rahbar"} and r["items"][0]["student"] == "Ali Valiyev"
    r = await _p(cli, "/o/api/fin/pays", 31, d1=(t - timedelta(days=3)).isoformat(), d2=t.isoformat())
    assert r["total"] == 550_000 and r["by_method"] == {"naqd": 300_000, "karta": 250_000}
    assert (await _p(cli, "/o/api/fin/pays", 31, d1=t.isoformat(), q="zzz"))["items"] == []
    assert not (await _p(cli, "/o/api/fin/pays", 31, d1="2020-01-01", d2=t.isoformat()))["ok"]   # 3 oydan uzun
    h = (await _p(cli, "/o/api/fin/student", 31, sid=sid))["history"]            # o'quvchi bosilganda tarix
    assert [x["amount"] for x in h][:2] == [300_000, 50_000] or len(h) == 3
    assert sum(1 for x in h if x["status"] == "tasdiq") == 2


async def test_student_part_state_not_falsely_paid(cli):
    """Hisoblanmagan (to'lov yo'q) guruh «to'langan» deb ko'rsatilmaydi."""
    from app import services as S
    async with cli.sess() as s:
        sid = (await s.execute(select(Enrollment.student_id))).scalars().first()
    r = await _p(cli, "/o/api/fin/student", 31, sid=sid)
    for p in r["parts"]:
        assert p["state"] in ("qarz", "paid", "free")
        if p["state"] == "free":
            assert p["why"] and p["paid"] == 0 and p["debt"] == 0
    a = S.MonthStatus(enrollment=type("E", (), {"discount_kind": "ijtimoiy"})(), gross=300000, payable=0, paid=0)
    assert a.state[0] == "free" and "Ijtimoiy" in a.state[1]
    assert S.MonthStatus(enrollment=type("E", (), {"discount_kind": None})(), gross=0, payable=0, paid=0).state[0] == "free"
    assert S.MonthStatus(enrollment=type("E", (), {"discount_kind": None})(), gross=3, payable=3, paid=3).state[0] == "paid"


def test_noshow_not_applied_when_student_is_attending_now():
    from app import services as S
    assert S.noshow_waived(1, 2, over=False) is True                       # 1 keldi, 2 kelmadi, hozir ham yo'q
    assert S.noshow_waived(1, 2, over=False, active_now=True) is False     # oxirgi darsga keldi — to'lov hisoblanadi
    assert S.noshow_waived(1, 2, over=True, active_now=True) is True       # oy tugagan: 2 dan kam — qoida o'zgarmaydi
    assert S.noshow_waived(2, 5, over=False) is False


async def test_boss_takes_cash_and_finance_cash_drops(cli):
    from datetime import datetime, timedelta
    from app import staff_api as SA
    t = date.today()
    async with cli.sess() as s:
        s.add(Setting(key="cash_opening", value={"amount": 0, "at": (datetime.utcnow() - timedelta(hours=2)).isoformat(timespec="seconds"),
                                                 "day": t.isoformat()}))
        eid = (await s.execute(select(Enrollment.id))).scalars().first()
        s.add(Payment(enrollment_id=eid, month="2026-12", amount=500_000, method="naqd", status="tasdiq", paid_date=t))
        await s.commit()
    assert not (await _p(cli, "/o/api/fin/take", 31, amount=100_000))["ok"]          # moliya olgan deb yoza olmaydi
    assert not (await _p(cli, "/o/api/fin/take", 32, amount=900_000))["ok"]          # kassadan ko'p
    r = await _p(cli, "/o/api/fin/take", 32, amount=200_000)
    assert r["ok"] and r["left"] == 300_000
    r = await _p(cli, "/o/api/fin/take", 32, amount=300_000)
    assert r["ok"] and r["left"] == 0
    async with cli.sess() as s:
        assert (await SA.finance_view(s, t))["cash"] == 0


async def test_fix_join_date_full_month(cli, monkeypatch):
    """Oy o'rtasida qo'shilgan deb yozilgan, aslida oy boshidan kelgan o'quvchi: sanani 1-ga qo'ysa — to'liq oylik."""
    monkeypatch.setattr(F, "_today", lambda: date(2026, 12, 16))
    monkeypatch.setattr(PM, "today", lambda: date(2026, 12, 16))
    async with cli.sess() as s:
        e = (await s.execute(select(Enrollment).where(Enrollment.student_id == cli.ids[0]))).scalar_one()
        e.join_date = date(2026, 12, 8); await s.commit(); eid = e.id
    st = await _p(cli, "/o/api/fin/student", 31, sid=cli.ids[0])
    p = st["parts"][0]
    assert p["mid"] and p["join"] == "08.12.2026" and p["payable"] < p["fee"]
    assert not (await _p(cli, "/o/api/fin/join", 34, eid=eid, date="2026-12-01"))["ok"]       # o'qituvchi — yo'q
    assert not (await _p(cli, "/o/api/fin/join", 31, eid=eid, date="2027-01-01"))["ok"]       # kelajak — yo'q
    cli.bot.sent.clear()
    r = await _p(cli, "/o/api/fin/join", 31, eid=eid, date="2026-12-01")
    assert r["ok"]
    st = await _p(cli, "/o/api/fin/student", 31, sid=cli.ids[0])
    p = st["parts"][0]
    assert not p["mid"] and p["payable"] == p["fee"]
    assert any(c == 32 and "qo'shilgan sana" in t for c, t in cli.bot.sent)                    # rahbarga xabar


async def test_pay_only_attended_lessons(cli, monkeypatch):
    """«Faqat kelgan kunlari uchun»: dars narxi = oylik ÷ oydagi darslar × kelgan darslar."""
    from app.db.models import Attendance, Lesson
    monkeypatch.setattr(F, "_today", lambda: date(2026, 12, 22))
    monkeypatch.setattr(PM, "today", lambda: date(2026, 12, 22))
    async with cli.sess() as s:
        e = (await s.execute(select(Enrollment).where(Enrollment.student_id == cli.ids[0]))).scalar_one()
        for i, d in enumerate((date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3), date(2026, 12, 4))):
            les = Lesson(group_id=e.group_id, date=d); s.add(les); await s.flush()
            s.add(Attendance(lesson_id=les.id, enrollment_id=e.id, mark="k" if i < 2 else "y"))
        await s.commit(); eid = e.id
    st = await _p(cli, "/o/api/fin/student", 31, sid=cli.ids[0])
    full = st["parts"][0]["payable"]
    assert not st["parts"][0]["by_att"]
    assert not (await _p(cli, "/o/api/fin/attpay", 34, eid=eid, on=True))["ok"]               # o'qituvchi — yo'q
    cli.bot.sent.clear()
    r = await _p(cli, "/o/api/fin/attpay", 31, eid=eid, on=True)
    assert r["ok"]
    p = (await _p(cli, "/o/api/fin/student", 31, sid=cli.ids[0]))["parts"][0]
    from app.logic.calendar import lesson_dates
    days = lesson_dates(2026, 12, "har")
    future = sum(1 for d in days if d >= date(2026, 12, 10))              # S.today() testda 10-dekabr; o'quvchi faol
    assert p["by_att"] == [2, len(days), future] and p["payable"] < full
    assert any(c == 32 and "faqat kelgan" in t for c, t in cli.bot.sent)                      # rahbarga xabar
    assert (await _p(cli, "/o/api/fin/attpay", 31, eid=eid, on=False))["ok"]
    assert (await _p(cli, "/o/api/fin/student", 31, sid=cli.ids[0]))["parts"][0]["payable"] == full


async def _part(cli):
    return (await _p(cli, "/o/api/fin/student", 31, sid=cli.ids[0]))["parts"][0]


async def test_edit_month_amount(cli, monkeypatch):
    """Qisman chiqqan oy summasini qo'lda tahrirlash: Mini App API, chegaralar, qaytarish, guruhdan chiqish."""
    from app import services as S
    from sqlalchemy.orm import selectinload
    monkeypatch.setattr(PM, "today", lambda: date(2026, 12, 22))
    monkeypatch.setattr(F, "_today", lambda: date(2026, 12, 22))
    async with cli.sess() as s:
        e = (await s.execute(select(Enrollment).where(Enrollment.student_id == cli.ids[0]))).scalar_one()
        e.join_date = date(2026, 12, 15); eid = e.id
        await s.commit()
    p = await _part(cli)
    auto, fee = p["payable"], p["fee"]
    assert 0 < auto < fee and p["can_edit"] and not p["manual"]
    url = "/o/api/fin/setfee"
    assert not (await _p(cli, url, 34, eid=eid, amount=fee))["ok"]                 # o'qituvchi — yo'q
    assert not (await _p(cli, url, 33, eid=eid, amount=fee))["ok"]                 # admin — yo'q
    assert not (await _p(cli, url, 31, eid=eid, amount=fee + 1000))["ok"]          # to'liq narxdan ko'p
    assert not (await _p(cli, url, 31, eid=eid, amount=350))["ok"]                 # «350» — xato yozuv
    assert (await _part(cli))["payable"] == auto
    assert (await _p(cli, "/o/api/fin/pay", 31, sid=cli.ids[0], amount=auto, method="naqd"))["ok"]
    cli.bot.sent.clear()
    r = await _p(cli, url, 31, eid=eid, amount=fee)
    assert r["ok"] and r["payable"] == fee and r["paid"] == auto and r["debt"] == fee - auto   # to'langan pul joyida
    assert any(c == 32 and "to'lov summasi" in t for c, t in cli.bot.sent)         # rahbarga xabar
    p = await _part(cli)
    assert p["manual"] and p["debt"] == fee - auto

    async def ms(month):
        async with cli.sess() as s:
            e = (await s.execute(select(Enrollment).where(Enrollment.id == eid).options(
                selectinload(Enrollment.group), selectinload(Enrollment.student)))).scalar_one()
            return await S.month_status(s, e, *month)
    assert not (await ms((2027, 1))).manual                                         # boshqa oyga ta'sir qilmaydi
    r = await _p(cli, url, 32, eid=eid, amount=auto - 5000)
    assert r["over"] == 5000 and r["debt"] == 0
    r = await _p(cli, url, 32, eid=eid, amount=0)
    assert r["ok"] and r["payable"] == 0 and (await ms((2026, 12))).forgiven
    assert (await _p(cli, url, 32, eid=eid, amount=fee))["payable"] == fee
    async with cli.sess() as s:                                                    # keyin guruhdan chiqsa — odatdagi hisob
        e = await s.get(Enrollment, eid); e.left_date = date(2026, 12, 20); await s.commit()
    assert not (await ms((2026, 12))).manual
    async with cli.sess() as s:
        e = await s.get(Enrollment, eid); e.left_date = None; await s.commit()
    r = await _p(cli, url, 31, eid=eid, amount=None)
    assert r["payable"] == auto and not (await _part(cli))["manual"]


async def test_edit_month_amount_bot_flow(cli, monkeypatch):
    from types import SimpleNamespace as NS
    from aiogram.fsm.context import FSMContext
    from aiogram.fsm.storage.base import StorageKey
    from aiogram.fsm.storage.memory import MemoryStorage
    from app.bot import fee_edit as FE
    monkeypatch.setattr(PM, "today", lambda: date(2026, 12, 22))
    async with cli.sess() as s:
        e = (await s.execute(select(Enrollment).where(Enrollment.student_id == cli.ids[0]))).scalar_one()
        e.join_date = date(2026, 12, 15); eid = e.id
        await s.commit()

    class Msg:
        def __init__(self, text="", tg=31): self.text, self.from_user, self.out = text, NS(id=tg), []
        async def answer(self, t, **kw): self.out.append((t, kw.get("reply_markup")))
        edit_text = answer

    class CB:
        def __init__(self, data, tg=31): self.data, self.from_user, self.message, self.alerts = data, NS(id=tg), Msg(), []
        async def answer(self, t=None, **kw): self.alerts.append(t)
    st = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=31, user_id=31))
    datas = lambda kb: [b.callback_data for r in kb.inline_keyboard for b in r]  # noqa: E731

    m = Msg()
    await PM._open_student(m, st, cli.ids[0], edit=False)
    assert f"fed:{eid}" in datas(m.out[0][1])
    c = CB("fedl:0"); await FE.show_list(c)                                        # faqat qisman chiqqan o'quvchi
    text, kb = c.message.out[0]
    assert "Ali Valiyev" in text and "15.12 da qo'shilgan" in text and "Bobur" not in text and datas(kb) == [f"fed:{eid}"]
    c = CB("fedl:0", 33); await FE.show_list(c)
    assert not c.message.out and c.alerts == ["Faqat moliya va rahbar."]
    c = CB(f"fed:{eid}"); await FE.open_edit(c, st)
    assert await st.get_state() == FE.FeeEdit.amount.state and f"fedf:{eid}" in datas(c.message.out[0][1])
    m = Msg("salom"); await FE.got_amount(m, st, cli.bot)
    assert "raqam" in m.out[0][0] and await st.get_state()
    m = Msg("150 000 so'm"); await FE.got_amount(m, st, cli.bot)
    assert "150 000" in m.out[0][0].replace("\u00a0", " ") and await st.get_state() is None
    assert (await _part(cli))["payable"] == 150000
    async with cli.sess() as s:
        assert not (await s.execute(select(func.count(Payment.id)))).scalar()      # to'lov yozilmaydi
    c = CB(f"fedf:{eid}"); await FE.set_full(c, st, cli.bot)
    p = await _part(cli)
    assert p["payable"] == p["fee"]
    c = CB("fedl:0"); await FE.show_list(c)
    assert "yo'q ✅" in c.message.out[0][0]
    c = CB(f"feda:{eid}"); await FE.set_auto(c, st, cli.bot)
    assert not (await _part(cli))["manual"]


async def test_manual_full_amount_teacher_share_not_inflated(cli):
    """Markaz chegirmasi bor o'quvchiga shu oy to'liq narx qo'yilsa, ustoz ulushi to'liq narxdan oshmaydi."""
    from datetime import datetime, timedelta
    from app import payroll as PR, services as S
    async with cli.sess() as s:
        tea = (await s.execute(select(Staff).where(Staff.tg_id == 34))).scalar_one()
        e = (await s.execute(select(Enrollment).where(Enrollment.student_id == cli.ids[0]))).scalar_one()
        g = await s.get(Group, e.group_id)
        tea.percent, g.teacher_id = 50, tea.id
        e.discount_kind, e.discount_percent, e.price_override = "markaz", 10, 350000
        s.add(Payment(enrollment_id=e.id, month="2026-12", amount=350000, method="naqd", status="tasdiq", paid_date=date(2026, 12, 3)))
        await s.commit()
        a, b = datetime.utcnow() - timedelta(days=1), datetime.utcnow() + timedelta(days=1)
        assert (await PR.teacher_share(s, tea, a, b))[0] > 175000
        await S.set_month_amount(s, tea, e, 2026, 12, 350000)
        await s.commit()
        assert (await PR.teacher_share(s, tea, a, b))[0] == 175000


async def test_attended_only_active_frozen_left_and_holiday(cli, monkeypatch):
    """Summa tugma bosilganda qotadi. Faol: kelgan + tatildan tashqari qolgan darslar; muzlatilgan va chiqqan: faqat kelgani."""
    from app import services as S
    from app.bot import att_history as AH
    from app.bot import holidays as HB
    from app.db.models import Attendance, Freeze, Lesson
    from sqlalchemy.orm import selectinload
    day = [date(2026, 12, 24)]
    for mod, nm in ((PM, "today"), (AH, "today"), (S, "today"), (F, "_today")):
        monkeypatch.setattr(mod, nm, lambda: day[0])
    monkeypatch.setattr(S, "_HOL", [])
    async with cli.sess() as s:
        e = (await s.execute(select(Enrollment).where(Enrollment.student_id == cli.ids[0]))).scalar_one()
        gid, eid = e.group_id, e.id
        (await s.get(Group, gid)).days = "juft"                                    # dekabrda 14 dars: 1, 3, 5 … 26, 29, 31
        e.price_override = 200000
        for d in (1, 3, 5, 8, 10, 12, 15, 17, 19, 22, 24):
            les = Lesson(group_id=gid, date=date(2026, 12, d)); s.add(les); await s.flush()
            s.add(Attendance(lesson_id=les.id, enrollment_id=eid, mark="k" if d in (5, 12, 22, 24) else "y"))
        await S.set_att_pay(s, None, e, 2026, 12, True)
        await s.commit()

    async def ms():
        async with cli.sess() as s:
            e = (await s.execute(select(Enrollment).where(Enrollment.id == eid).options(
                selectinload(Enrollment.group), selectinload(Enrollment.student)))).scalar_one()
            return await S.month_status(s, e, 2026, 12)
    async def press():
        async with cli.sess() as s:
            await S.set_att_pay(s, None, await s.get(Enrollment, eid), 2026, 12, True); await s.commit()
    assert (await ms()).by_att == (4, 14, 3)                                       # tatil yoqilmagan: 26, 29, 31
    await HB.add_holiday(None, 32, date(2026, 12, 28), date(2027, 1, 3), "Yangi yil")
    assert (await ms()).payable == 100000                                          # tatil yoqilishi summani o'zgartirmaydi
    text, kb = await AH.view_month(32, eid, "2026-12")
    assert "🔄" in text and kb.inline_keyboard[0][0].callback_data == f"ahp:{eid}:2026-12:1"
    await press()
    x = await ms()
    assert x.by_att == (4, 12, 1) and x.payable == 83000 and x.hol_days == 2       # 200 000 ÷ 12 × 5
    text, kb = await AH.view_month(32, eid, "2026-12")
    assert "Tatilga tushgan 2 ta dars" in text and "🔄" not in text
    async with cli.sess() as s:                                                    # 26-da kelmadi va muzlatildi: o'zi o'zgarmaydi
        les = Lesson(group_id=gid, date=date(2026, 12, 26)); s.add(les); await s.flush()
        s.add(Attendance(lesson_id=les.id, enrollment_id=eid, mark="y"))
        s.add(Freeze(enrollment_id=eid, start=date(2026, 12, 25), end=date(2027, 1, 25), reason="x", recalc="kutilmoqda"))
        await s.commit()
    for d in (date(2026, 12, 26), date(2026, 12, 30), date(2027, 1, 5)):
        day[0] = d
        assert (await ms()).payable == 83000
    await press()                                                                  # tugma bilan: faqat kelgan 4 dars
    x = await ms()
    assert x.by_att == (4, 12, 0) and x.payable == 67000
    day[0] = date(2026, 12, 24)
    async with cli.sess() as s:                                                    # guruhdan chiqqan
        e = await s.get(Enrollment, eid); e.active, e.left_date = False, date(2026, 12, 24); await s.commit()
    assert (await ms()).payable == 67000


async def test_old_attended_only_rows_locked_without_change(cli, monkeypatch):
    """Yangilanishdan oldin bosilganlar: summa o'zgarmay qotadi, rahbarga ro'yxat bir marta boradi."""
    from app import services as S
    from app.bot import att_history as AH
    from app.db.models import Attendance, Lesson
    for mod, nm in ((PM, "today"), (AH, "today"), (S, "today"), (F, "_today")):
        monkeypatch.setattr(mod, nm, lambda: date(2026, 12, 24))
    monkeypatch.setattr(S, "_HOL", [])
    async with cli.sess() as s:
        enrs = (await s.execute(select(Enrollment).order_by(Enrollment.id))).scalars().all()
        (await s.get(Group, enrs[0].group_id)).days = "toq"                        # 13 dars; tatilsiz 11
        lessons = {}
        for d in (4, 7, 9, 11, 14, 16, 18):
            lessons[d] = Lesson(group_id=enrs[0].group_id, date=date(2026, 12, d)); s.add(lessons[d])
        await s.flush()
        for e in enrs:
            e.price_override = 200000
            for d, les in lessons.items():
                s.add(Attendance(lesson_id=les.id, enrollment_id=e.id, mark="k" if d < 12 else "y"))
            s.add(Setting(key=f"attpay_{e.id}_2026-12", value={"by": 1}))
        s.add(Setting(key=S.HOLIDAY_KEY, value={"items": [{"start": "2026-12-28", "end": "2027-01-03", "note": ""}]}))
        s.add(Payment(enrollment_id=enrs[1].id, month="2026-12", amount=91000, method="naqd", status="tasdiq",
                      paid_date=date(2026, 12, 24)))                               # yangi hisob bo'yicha to'lab bo'lgan
        await s.commit()
    assert await AH.lock_old(cli.bot) == 2
    msg = [t for c, t in cli.bot.sent if c == 32][-1].replace("\u00a0", " ")
    assert "108 000" in msg and "91 000" in msg
    a = (await _p(cli, "/o/api/fin/student", 32, sid=cli.ids[0]))["parts"][0]
    b = (await _p(cli, "/o/api/fin/student", 32, sid=cli.ids[1]))["parts"][0]
    assert a["payable"] == 108000 and b["payable"] == 91000 and b["debt"] == 0
    assert await AH.lock_old(cli.bot) == 0


async def test_holiday_does_not_move_december_and_january_share_from_4th(cli, monkeypatch):
    """Dekabrda oy o'rtasida qo'shilganlar summasi tatil bilan o'zgarmaydi; yanvarda ulush 4-yanvardan sanalgan darslarga bo'linadi."""
    from app import services as S
    from app.bot import holidays as HB
    from sqlalchemy.orm import selectinload
    monkeypatch.setattr(S, "_HOL", [])
    monkeypatch.setattr(S, "today", lambda: date(2026, 12, 24))

    async def due(join, y, m):
        async with cli.sess() as s:
            e = (await s.execute(select(Enrollment).where(Enrollment.student_id == cli.ids[0]).options(
                selectinload(Enrollment.group), selectinload(Enrollment.student)))).scalar_one()
            e.join_date, e.price_override, e.group.days = join, 350000, "juft"
            return (await S.month_status(s, e, y, m)).payable
    assert await due(date(2026, 12, 15), 2026, 12) == 200000                       # 8/14
    await HB.add_holiday(None, 32, date(2026, 12, 28), date(2027, 1, 3), "")
    assert await due(date(2026, 12, 15), 2026, 12) == 200000
    assert await due(date(2026, 11, 1), 2027, 1) == 350000                         # to'liq oy
    assert await due(date(2027, 1, 19), 2027, 1) == 175000                         # 5, 7, … 30: 12 darsdan 6 tasi
    await HB.add_holiday(None, 32, date(2027, 1, 21), date(2027, 1, 21), "")       # oy ichidagi yangi dam olish kuni
    assert await due(date(2027, 1, 19), 2027, 1) == 175000                         # aytilgan summa o'zgarmaydi


async def test_attended_only_uses_discounted_fee(cli, monkeypatch):
    """300 000 − 100 000 chegirma: dars narxi 200 000 dan; faol o'quvchida qolgan darslar ham kiradi."""
    from app import services as S
    from app.bot import att_history as AH
    from app.db.models import Attendance, Lesson
    for mod in (PM, AH):
        monkeypatch.setattr(mod, "today", lambda: date(2026, 12, 24))
    monkeypatch.setattr(S, "today", lambda: date(2026, 12, 24))
    monkeypatch.setattr(F, "_today", lambda: date(2026, 12, 24))
    async with cli.sess() as s:
        e = (await s.execute(select(Enrollment).where(Enrollment.student_id == cli.ids[0]))).scalar_one()
        (await s.get(Group, e.group_id)).days = "toq"                              # dekabrda 13 dars: 2, 4, 7 … 30
        e.price_override, e.discount_kind, e.discount_amount = 300000, "markaz", 100000
        for d, mk in ((4, "k"), (7, "k"), (9, "k"), (11, "k"), (14, "y"), (16, "y"), (18, "y")):
            les = Lesson(group_id=e.group_id, date=date(2026, 12, d)); s.add(les); await s.flush()
            s.add(Attendance(lesson_id=les.id, enrollment_id=e.id, mark=mk))
        await s.commit(); eid = e.id
    assert (await _p(cli, "/o/api/fin/attpay", 32, eid=eid, on=True))["ok"]
    p = await _part(cli)
    assert p["by_att"] == [4, 13, 3] and p["payable"] == 108000 and p["net"] == 200000 and p["fee"] == 300000
    text, kb = await AH.view_month(32, eid, "2026-12")
    text = text.replace("\u00a0", " ")
    assert "15 385" in text and "23 077" not in text and "chegirma bilan oylik 200 000" in text
    assert not any((b.callback_data or "").startswith("ahn:") for row in kb.inline_keyboard for b in row)
