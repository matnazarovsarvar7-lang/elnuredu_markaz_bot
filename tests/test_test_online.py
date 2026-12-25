"""Guruh testini onlayn yechish: ochish, boshlash, saqlash, topshirish, yopish, ruxsatlar."""
from datetime import date, datetime, time, timedelta

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import online_api as API
from app import test_online as TO
from app.bot import tests_flow as TF
from app.db.models import (Base, Enrollment, Group, Parent, Staff, Student, StudentParent, Test, TestPaper,
                           TestQuestion)
from tests.test_goal import _init


class Bot:
    def __init__(self):
        self.sent = []

    async def send_message(self, tg, text, **kw):
        self.sent.append((tg, text))


@pytest.fixture
async def env(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    for m in (TO, TF, API):
        monkeypatch.setattr(m, "Session", sess)
    async with sess() as s:
        boss = Staff(full_name="Rahbar", tg_id=1, roles="rahbar", current_role="rahbar")
        tea = Staff(full_name="Ustoz", tg_id=3, roles="oqituvchi", current_role="oqituvchi")
        other = Staff(full_name="Boshqa", tg_id=4, roles="oqituvchi", current_role="oqituvchi")
        s.add_all([boss, tea, other]); await s.flush()
        g = Group(name="9-sinf", days="har", start_time=time(16, 0), teacher_id=tea.id)
        a = Student(full_name="Aliyev Vali", phone="+998900000001", tg_id=3001)
        b = Student(full_name="Boshqa Bola", phone="+998900000002", tg_id=3002)
        par = Parent(full_name="Ota", phone="+998900000009", tg_id=2001)
        s.add_all([g, a, b, par]); await s.flush()
        s.add(StudentParent(student_id=a.id, parent_id=par.id))
        d = date(2026, 12, 1)
        ea = Enrollment(student_id=a.id, group_id=g.id, join_date=d, registered_at=d)
        eb = Enrollment(student_id=b.id, group_id=g.id, join_date=d, registered_at=d)
        s.add_all([ea, eb]); await s.flush()
        t = Test(group_id=g.id, topic="Kasrlar", n_questions=4, status="tasdiq", meta={"mode": "online"})
        s.add(t); await s.flush()
        for i in range(1, 5):
            s.add(TestQuestion(test_id=t.id, qid=i, variant="A", level="1", text=f"[[1|2]] + {i}?",
                               options=["a", "b", "c", "d"], answer="B", topic="Kasr" if i < 3 else "Daraja"))
        for e, code in ((ea, "P1"), (eb, "P2")):
            s.add(TestPaper(test_id=t.id, enrollment_id=e.id, code=code, variant="A", qids=[1, 2, 3, 4],
                            perms=[[0, 1, 2, 3]] * 4, key="BBBB"))
        await s.commit()
        ids = {"t": t.id, "ea": ea.id, "eb": eb.id}
    app = web.Application()
    app["bot"] = Bot()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        yield c, sess, ids, app["bot"]
    await eng.dispose()


def _close(h=5):
    return TO.now() + timedelta(hours=h)


async def _pid(sess, eid):
    async with sess() as s:
        return (await s.execute(select(TestPaper).where(TestPaper.enrollment_id == eid))).scalar_one().id


async def test_open_validation_and_permissions(env):
    c, sess, ids, bot = env
    tid = ids["t"]
    assert "daqiqa" in (await TO.open_online(bot, 3, tid, 2, _close()))["err"]
    assert "Yopilish" in (await TO.open_online(bot, 3, tid, 30, TO.now() - timedelta(hours=1)))["err"]
    assert "huquq" in (await TO.open_online(bot, 4, tid, 30, _close()))["err"]          # boshqa ustoz
    r = await TO.open_online(bot, 3, tid, 30, _close())
    assert r["ok"] and r["n"] == 2
    assert any(tg == 2001 for tg, _ in bot.sent)                                          # ota-onaga xabar


async def test_full_flow_and_result_visibility(env):
    c, sess, ids, bot = env
    await TO.open_online(bot, 3, ids["t"], 30, _close())
    pid = await _pid(sess, ids["ea"])
    r = await (await c.post("/o/api/fam/ot/list", json={"init": _init(2001)})).json()
    assert [x["state"] for x in r["items"]] == ["new"] and "Boshqa" not in str(r)
    st = await (await c.post("/o/api/fam/ot/start", json={"init": _init(2001), "pid": pid})).json()
    assert st["ok"] and st["n"] == 4 and 0 < st["left"] <= 1800 and "answer" not in str(st["questions"]) and "key" not in str(st)
    assert (await (await c.post("/o/api/fam/ot/save", json={"init": _init(2001), "pid": pid, "a": "B-B-", "lv": 2})).json())["ok"]
    st2 = await (await c.post("/o/api/fam/ot/start", json={"init": _init(2001), "pid": pid})).json()
    assert st2["answers"] == "B-B-"                                                        # davom ettirish
    sub = await (await c.post("/o/api/fam/ot/submit", json={"init": _init(2001), "pid": pid, "a": "BBAA", "lv": 1})).json()
    assert sub["ok"] and sub["correct"] == 2
    again = await c.post("/o/api/fam/ot/submit", json={"init": _init(2001), "pid": pid, "a": "BBBB"})
    assert again.status == 409
    res = await (await c.post("/o/api/fam/ot/result", json={"init": _init(2001), "pid": pid})).json()
    assert res["correct"] == 2 and res["review"] is False and "questions" not in res      # ochiq paytda kalit yo'q
    assert (await TO.close_now(bot, 3, ids["t"]))["ok"]
    res = await (await c.post("/o/api/fam/ot/result", json={"init": _init(2001), "pid": pid})).json()
    assert res["review"] and res["questions"][2]["mine"] == "A" and res["questions"][2]["key"] == "B"
    tp = {r["name"]: r["pct"] for r in res["topics"]["rows"]}
    assert tp == {"Kasr": 100, "Daraja": 0}
    assert res["topics"]["strong"] == ["Kasr"] and res["topics"]["weak"] == ["Daraja"]
    async with sess() as s:
        assert (await s.get(TestPaper, pid)).leaves == 2                                  # eng ko'p hisobot (2, keyin 1)


async def test_other_family_blocked(env):
    c, sess, ids, bot = env
    await TO.open_online(bot, 3, ids["t"], 30, _close())
    pid_a = await _pid(sess, ids["ea"])
    r = await c.post("/o/api/fam/ot/start", json={"init": _init(3002), "pid": pid_a})     # boshqa o'quvchi
    assert r.status == 409
    r = await c.post("/o/api/fam/ot/start", json={"init": _init(3001), "pid": pid_a})     # o'quvchining o'zi
    assert r.status == 200


async def test_timer_deadline_autofinalize_and_missed(env):
    c, sess, ids, bot = env
    await TO.open_online(bot, 3, ids["t"], 30, _close())
    pid = await _pid(sess, ids["ea"])
    assert (await c.post("/o/api/fam/ot/start", json={"init": _init(2001), "pid": pid})).status == 200
    await TO.save(2001, pid, "BBBB")
    async with sess() as s:                                           # 40 daqiqa oldin boshlagan — vaqti o'tgan
        p = await s.get(TestPaper, pid); p.started_at = TO.now() - timedelta(minutes=40); await s.commit()
    assert (await TO.save(2001, pid, "BBBB")).get("over")
    assert await TO.finalize_test(bot, ids["t"]) == 1
    async with sess() as s:
        p = await s.get(TestPaper, pid)
        assert p.answers == "BBBB" and p.correct == 4 and p.via == "online"
    pb = await _pid(sess, ids["eb"])                                   # hech boshlamagan, test yopildi
    await TO.close_now(bot, 3, ids["t"])
    async with sess() as s:
        t = await s.get(Test, ids["t"]); p = await s.get(TestPaper, pb)
        assert TO.state_of(t, p) == "missed"
    assert (await TO.begin(3002, pb))["err"]
    await TO.finalize_job(bot)
    assert any("yopildi" in x for _, x in bot.sent)                    # ustozga xulosa


async def test_reset_and_finish_warning(env):
    c, sess, ids, bot = env
    await TO.open_online(bot, 3, ids["t"], 30, _close())
    pid = await _pid(sess, ids["ea"])
    await TO.begin(2001, pid); await TO.submit(2001, pid, "BBBB")
    assert (await TO.reset_attempt(3, pid))["ok"] and (await TO.begin(2001, pid))["ok"]
    assert (await TO.reset_attempt(4, pid))["err"]
    w = await TF.finish_exam(bot, 3, ids["t"])
    assert w["warn"] == "online_open"
    await TO.close_now(bot, 3, ids["t"])
    assert (await TF.finish_exam(bot, 3, ids["t"])).get("warn") != "online_open"


async def test_close_notifies_parent_and_profile_and_wall(env):
    c, sess, ids, bot = env
    await TO.open_online(bot, 3, ids["t"], 30, _close())
    pid = await _pid(sess, ids["ea"])
    await TO.begin(2001, pid); await TO.submit(2001, pid, "BAAA", leaves=4)
    await TO.close_now(bot, 3, ids["t"])
    bot.sent.clear()
    await TO.finalize_job(bot)
    mine = [x for tg, x in bot.sent if tg == 2001]
    assert mine and "1 / 4" in mine[0] and "Takrorlash kerak: Daraja" in mine[0]
    r = await (await c.post("/o/api/fam/ot/profile", json={"init": _init(2001), "kid": 1})).json()
    assert r["ok"] and r["tests"] == 1 and r["avg"] == 25
    assert r["best"] == 25 and r["history"][-1]["pct"] == 25 and r["history"][-1]["topic"] == "Kasrlar" and r["trend"] is None
    items = await (await c.post("/o/api/fam/ot/list", json={"init": _init(2001)})).json()
    assert all("close_in" in x for x in items["items"])
    assert (await c.post("/o/api/fam/ot/profile", json={"init": _init(2001), "kid": 2})).status == 409   # boshqa bola
    w = await (await c.post("/o/api/fam/wall", json={"init": _init(2001)})).json()
    assert w["ok"] and w["items"] == []
    async with sess() as s:
        t = await s.get(Test, ids["t"]); gt = await TO.group_topics(s, t)
        assert {x["name"] for x in gt["rows"]} == {"Kasr", "Daraja"}


async def test_noshow_gets_zero_and_reopen_clears(env):
    c, sess, ids, bot = env
    await TO.open_online(bot, 3, ids["t"], 30, _close())
    pa, pb = await _pid(sess, ids["ea"]), await _pid(sess, ids["eb"])
    await TO.begin(2001, pa); await TO.submit(2001, pa, "BBBB")
    await TO.close_now(bot, 3, ids["t"])                       # pb umuman kirmadi
    async with sess() as s:
        p = await s.get(TestPaper, pb); t = await s.get(Test, ids["t"])
        assert p.answers == "----" and p.correct == 0 and TO.state_of(t, p) == "missed"
        assert (await TO.progress(s, t))["missed"] == 1 and (await TO.progress(s, t))["done"] == 1
    items = await (await c.post("/o/api/fam/ot/list", json={"init": _init(3002)})).json()
    assert items["items"][0]["state"] == "missed" and items["items"][0]["correct"] == 0
    assert (await TO.begin(3002, pb))["err"]
    bot.sent.clear(); await TO.finalize_job(bot)
    assert any("topshirilmadi" in x for _, x in bot.sent)                  # ota-onaga 0 haqida xabar
    # finish_exam: 0 ball bilan yakunlanadi (ogohlantirishsiz)
    r = await TF.finish_exam(bot, 3, ids["t"])
    assert r.get("ok"), r
    async with sess() as s:
        from app.db.models import ExamResult
        res = {x.enrollment_id: x.percent for x in (await s.execute(select(ExamResult))).scalars()}
        assert res[ids["eb"]] == 0.0 and res[ids["ea"]] == 100.0


async def test_reopen_removes_zero(env):
    c, sess, ids, bot = env
    await TO.open_online(bot, 3, ids["t"], 30, _close())
    pb = await _pid(sess, ids["eb"])
    await TO.close_now(bot, 3, ids["t"])
    assert (await TO.open_online(bot, 3, ids["t"], 30, _close()))["ok"]
    async with sess() as s:
        p = await s.get(TestPaper, pb); t = await s.get(Test, ids["t"])
        assert p.answers is None and p.via is None and TO.state_of(t, p) == "new"
    assert (await TO.begin(3002, pb))["ok"]


async def test_late_submit_ignores_new_answers(env):
    c, sess, ids, bot = env
    await TO.open_online(bot, 3, ids["t"], 30, _close())
    pid = await _pid(sess, ids["ea"])
    await TO.begin(2001, pid); await TO.save(2001, pid, "BB--")
    async with sess() as s:
        p = await s.get(TestPaper, pid); p.started_at = TO.now() - timedelta(minutes=31); await s.commit()
    r = await TO.submit(2001, pid, "BBBB")                      # muddatdan keyin yangi javoblar bilan
    assert r["ok"] and r["correct"] == 2


async def test_unreached_students_reported_and_menu_button(env):
    c, sess, ids, bot = env
    async with sess() as s:                                          # Boshqa Bola ham, ota-onasi ham botga ulanmagan
        b = (await s.execute(select(Student).where(Student.full_name == "Boshqa Bola"))).scalar_one()
        b.tg_id = None; await s.commit()
    r = await TO.open_online(bot, 3, ids["t"], 30, _close())
    assert r["ok"] and r["unreached"] == ["Boshqa Bola"] and r["sent"] >= 1
    async with sess() as s:
        assert await TO.reachable(s, 1) and not await TO.reachable(s, 2)
    from app.bot import keyboards as K
    assert any(b.text == K.B_OTEST for row in K.parent_menu(app=True).keyboard for b in row)
    assert any(b.text == K.B_OTEST for row in K.parent_menu().keyboard for b in row)
    assert any(b.text == K.B_OTEST for row in K.student_menu().keyboard for b in row)


async def test_fix_question_after_online_approve_rekeys_papers(env):
    c, sess, ids, bot = env
    await TO.open_online(bot, 3, ids["t"], 30, _close())
    pa = await _pid(sess, ids["ea"])
    await TO.begin(2001, pa); await TO.submit(2001, pa, "BBBB")           # hammasi to'g'ri (kalit BBBB)
    r = await TF.fix_question(3, ids["t"], 1, text="Yangi savol?", options=["1", "2", "3", "4"], answer="C")
    assert r["ok"] and r["papers"] == 2
    async with sess() as s:
        p = await s.get(TestPaper, pa)
        assert p.key == "CBBB" and p.correct == 3                          # javob harfi o'zgardi, ball qayta hisoblandi
        q = (await s.execute(select(TestQuestion).where(TestQuestion.test_id == ids["t"], TestQuestion.qid == 1))).scalar_one()
        assert q.text == "Yangi savol?" and q.options == ["1", "2", "3", "4"]
    assert (await TF.fix_question(4, ids["t"], 1, answer="A"))["err"]       # boshqa ustoz — huquq yo'q
    assert (await TF.fix_question(3, ids["t"], 1, answer="E"))["err"]
    assert (await TF.fix_question(3, ids["t"], 1, options=["a", "", "c", "d"]))["err"]
    async with sess() as s:
        t = await s.get(Test, ids["t"]); t.printed_at = TO.now(); await s.commit()
    assert "tahrirlab" in (await TF.fix_question(3, ids["t"], 1, answer="A"))["err"]   # chop etilgan — mumkin emas


async def test_add_student_to_online_test(env):
    c, sess, ids, bot = env
    async with sess() as s:
        g = (await s.execute(select(Group))).scalar_one()
        n = Student(full_name="Yangi Kelgan", phone="+998900000077", tg_id=3077)
        s.add(n); await s.flush()
        d = date(2026, 12, 1)
        e = Enrollment(student_id=n.id, group_id=g.id, join_date=d, registered_at=d)
        s.add(e); await s.commit(); eid = e.id
        t = await s.get(Test, ids["t"])
        assert [x["eid"] for x in await TO.candidates(s, t)] == [eid]
    await TO.open_online(bot, 3, ids["t"], 30, _close())
    assert (await TO.add_student(bot, 4, ids["t"], eid))["err"]                 # boshqa ustoz — huquq yo'q
    r = await TO.add_student(bot, 3, ids["t"], eid)
    assert r["ok"] and r["open"] and r["sent"] == 1 and r["name"] == "Yangi Kelgan"
    assert (await TO.add_student(bot, 3, ids["t"], eid))["err"]                 # ikki marta emas
    pid = await _pid(sess, eid)
    assert (await TO.begin(3077, pid))["ok"]                                    # o'zi ochib yecha oladi
    async with sess() as s:
        assert await TO.candidates(s, await s.get(Test, ids["t"])) == []
        p = await s.get(TestPaper, pid)
        assert sorted(p.qids) == [1, 2, 3, 4] and len(p.key) == 4
