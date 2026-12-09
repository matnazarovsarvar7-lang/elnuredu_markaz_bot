"""Onlayn test natijalari: sarflangan vaqt (daqiqa), aniq foiz, o'rtacha/eng tez/eng sekin, ruxsat, Excel."""
import io
from datetime import timedelta

from openpyxl import load_workbook
from sqlalchemy import select

from app import test_online as TO
from app.bot import test_online_bot as TB
from app.db.models import TestPaper
from tests.test_test_online import Bot, _close, _pid, env  # noqa: F401  (fixture)


def test_fmt_dur():
    assert TO.fmt_dur(None) == "—"
    assert TO.fmt_dur(0) == "0 s" and TO.fmt_dur(45) == "45 s"
    assert TO.fmt_dur(60) == "1 daq" and TO.fmt_dur(73) == "1 daq 13 s" and TO.fmt_dur(1500) == "25 daq"


async def _start(sess, pid, ago_min):
    async with sess() as s:
        p = await s.get(TestPaper, pid)
        p.started_at = TO.now() - timedelta(minutes=ago_min)
        p.via = "online"
        await s.commit()


async def test_spent_time_pct_and_summary(env):
    c, sess, ids, bot = env
    await TO.open_online(bot, 3, ids["t"], 30, _close())
    pa, pb = await _pid(sess, ids["ea"]), await _pid(sess, ids["eb"])
    await _start(sess, pa, 25)
    await _start(sess, pb, 10)
    assert (await TO.submit(3001, pa, "BBBB"))["ok"]            # 25 daq, 4/4
    assert (await TO.submit(3002, pb, "BAAA"))["ok"]            # 10 daq, 1/4
    async with sess() as s:
        t = await s.get(TO.Test, ids["t"])
        R = await TO.results(s, t)
    rows = {r["name"]: r for r in R["rows"]}
    a, b = rows["Aliyev Vali"], rows["Boshqa Bola"]
    assert 1499 <= a["secs"] <= 1503 and a["dur"].startswith("25 daq")
    assert 599 <= b["secs"] <= 603 and b["dur"].startswith("10 daq")
    assert a["pct"] == 100.0 and b["pct"] == 25.0 and not a["auto"] and not b["auto"]
    assert [r["name"] for r in R["rows"]] == ["Aliyev Vali", "Boshqa Bola"]       # foiz kamayish tartibida
    sm = R["sum"]
    assert sm["done"] == 2 and sm["avg"] == 62.5 and sm["fast"] == "Boshqa Bola" and sm["slow"] == "Aliyev Vali"
    assert sm["min_secs"] < sm["avg_secs"] < sm["max_secs"] and sm["auto"] == 0 and sm["minutes"] == 30


async def test_timeout_is_capped_at_limit_and_missed_has_no_time(env):
    c, sess, ids, bot = env
    await TO.open_online(bot, 3, ids["t"], 30, _close())
    pa, pb = await _pid(sess, ids["ea"]), await _pid(sess, ids["eb"])
    await _start(sess, pa, 50)                                   # 30 daqiqalik testda 50 daqiqa oldin boshlagan
    await TO.close_now(bot, 3, ids["t"])                         # avtomatik yakunlanadi; pb umuman kirmagan
    async with sess() as s:
        t = await s.get(TO.Test, ids["t"])
        R = await TO.results(s, t)
    rows = {r["name"]: r for r in R["rows"]}
    a, b = rows["Aliyev Vali"], rows["Boshqa Bola"]
    assert a["secs"] == 30 * 60 and a["auto"] is True            # kechikib yakunlangani vaqtga qo'shilmaydi
    assert b["state"] == "missed" and b["secs"] is None and b["dur"] == "—" and b["pct"] == 0.0
    assert R["sum"]["auto"] == 1 and R["sum"]["done"] == 1


async def test_exact_percent_one_decimal(env):
    c, sess, ids, bot = env
    await TO.open_online(bot, 3, ids["t"], 30, _close())
    pa = await _pid(sess, ids["ea"])
    await _start(sess, pa, 5)
    await TO.submit(3001, pa, "BAAA")
    async with sess() as s:
        p = await s.get(TestPaper, pa)
        p.key = "BBB"; p.correct = 1                             # 1/3 = 33,333… → 33.3
        await s.commit()
        t = await s.get(TO.Test, ids["t"])
        R = await TO.results(s, t)
    assert {r["name"]: r["pct"] for r in R["rows"]}["Aliyev Vali"] == 33.3


async def test_bot_results_permission_text_and_excel(env, monkeypatch):
    c, sess, ids, bot = env
    monkeypatch.setattr(TB, "Session", sess)
    await TO.open_online(bot, 3, ids["t"], 30, _close())
    pa = await _pid(sess, ids["ea"])
    await _start(sess, pa, 12)
    await TO.submit(3001, pa, "BBBB", leaves=2)
    assert await TB.results_pages(ids["t"], 4) == "Huquq yo'q."        # boshqa ustoz ko'ra olmaydi
    r = await TB.results_pages(ids["t"], 3)
    assert not isinstance(r, str)
    pages, kb = r
    txt = "\n".join(pages)
    assert "Aliyev Vali" in txt and "12 daq" in txt and "4/4" in txt and "100%" in txt and "↗2" in txt
    assert "Boshqa Bola" in txt and "boshlamagan" in txt                  # topshirmaganlar alohida
    assert {b.callback_data for row in kb.inline_keyboard for b in row} >= {f"tox:{ids['t']}", f"tor:{ids['t']}"}
    async with sess() as s:
        t = await s.get(TO.Test, ids["t"])
        R = await TO.results(s, t)
    wb = load_workbook(io.BytesIO(TB.results_xlsx(t.topic, "9-sinf", R["rows"], 30)))
    ws = wb.active
    hdr = [x.value for x in ws[2]]
    assert "Vaqt (daqiqa)" in hdr and ws.cell(3, 2).value == "Aliyev Vali"
    assert abs(ws.cell(3, hdr.index("Vaqt (daqiqa)") + 1).value - 12) < 0.1


async def test_exams_list_counts_who_took_the_test(env):
    """Mini App «Testlar holati»: nechta o'quvchi ishlagan, o'rtacha foiz va vaqt."""
    from app import exams_api as XA
    c, sess, ids, bot = env
    await TO.open_online(bot, 3, ids["t"], 30, _close())
    pa = await _pid(sess, ids["ea"])
    async with sess() as s:
        t = await s.get(TO.Test, ids["t"])
        r = await XA.test_counts(s, t)
    assert r["total"] == 2 and r["took"] == 0 and r["avg"] is None and r["open"] and r["mode"] == "online"
    await _start(sess, pa, 8)
    await TO.submit(3001, pa, "BBBA")                            # 3/4 = 75%
    async with sess() as s:
        t = await s.get(TO.Test, ids["t"])
        r = await XA.test_counts(s, t)
    assert (r["took"], r["total"], r["avg"]) == (1, 2, 75.0) and r["avg_dur"].startswith("8 daq")
    await TO.close_now(bot, 3, ids["t"])                         # Boshqa Bola kirmadi → 0
    async with sess() as s:
        t = await s.get(TO.Test, ids["t"])
        r = await XA.test_counts(s, t)
    assert (r["took"], r["missed"], r["total"], r["open"]) == (1, 1, 2, False)
