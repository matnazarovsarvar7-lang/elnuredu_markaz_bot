"""Kirish yo'li: faqat bor fan va maqsadlar, tanlov tekshiruvi, eski o'quvchining yo'li, yo'q fan xabari, rahbar sozlamasi."""
from datetime import datetime

import pytest

from app import learn_api as LA
from app.bot import center, notify, wish
from app.db.models import LearnProgress, LearnQuestion, LearnTopic, Setting, Staff
from app.logic import goal as G
from app.logic import way as W
from tests.test_guest import w  # noqa: F401


def _t(n, x=0):
    return {"sec": [{"topics": [{"lesson": 1, "x": x}] * n + [{"lesson": 0, "x": 0}]}], "exams": []}


EMPTY = {"sec": [], "exams": []}
TR = {"m1": EMPTY, "m2": _t(2), "gm": _t(1), "fz": _t(1), "bi": _t(0)}


def test_only_existing_subjects_and_purposes():
    o = W.offers(TR, None, set(), set())
    assert [(x["f"], x["why"], x["k"]) for x in o] == [("Matematika", ["noldan", "milliy", "attest"], ["m2", "gm"]), ("Fizika", ["noldan", "milliy"], ["fz"])]
    assert [x["f"] for x in W.offers(TR, ["Fizika", "Tarix"], set(), set())] == ["Fizika"]                    # tarix yoqilgan, lekin hech narsasi yo'q
    o = W.offers(TR, ["Tarix"], {"Tarix"}, set())
    assert o == [{"f": "Tarix", "why": ["sinov"], "k": []}]                                                   # faqat ochiq imtihoni bor fan
    assert W.offers(TR, ["Fizika"], set(), {"Fizika"})[0]["why"] == ["noldan", "milliy", "attest"]
    assert W.offers(TR, ["Fizika"], set(), {"Fizika"}, {"Fizika": ["milliy"]})[0]["why"] == ["milliy"]         # rahbar qarori ustun
    assert "prezident" in W.offers({**TR, "m1": _t(1)}, None, set(), set())[0]["why"]


def test_clean_and_derive():
    o = W.offers(TR, None, {"Matematika"}, set())
    ok = {"f": "Matematika", "why": "milliy", "lvl": "0", "k": "mix"}
    assert W.clean(ok, o) == ok
    for bad in ({"f": "Tarix"}, {"why": "zzz"}, {"lvl": "9"}, {"k": "fz"}, {"k": ""}, {"f": "Fizika"}):
        assert W.clean({**ok, **bad}, o) is None, bad
    assert W.clean({"f": "Matematika", "why": "sinov"}, o) == {"f": "Matematika", "why": "sinov", "lvl": "", "k": ""}
    assert W.derive("gm", "Attestatsiya", o) == {"f": "Matematika", "why": "attest", "lvl": "", "k": "gm"}
    assert W.derive("fz", "Attestatsiya", o)["why"] == "noldan" and W.derive("bi", "", o) is None and W.derive(None, "", o) is None


def test_cabinet_asks_level_of_chosen_subject():
    row = Setting(key="lrn:1", value={"way": {"f": "Fizika"}})
    assert G.with_way(["Matematika"], row) == ["Fizika", "Matematika"] and G.with_way(["Matematika"], None) == ["Matematika"]


async def _topic(s, code, track, ready=True):
    s.add(LearnTopic(code=code, track=track, title=code, content={"lesson": [{"h": "x", "p": "y"}]} if ready else {}, sec="A", sec_n=1, pos=1, active=True))


async def test_wish_sent_once_when_subject_appears(w, monkeypatch):  # noqa: F811
    for m in (LA, wish, notify, center):
        monkeypatch.setattr(m, "Session", w.db)
    async with w.db() as s:
        await _topic(s, "m2-1", "m2")
        await _topic(s, "bi-1", "bi", ready=False)
        s.add(Setting(key="wish:7", value={"list": ["Tarix", "Biologiya"]}))
        await s.commit()
    assert await wish.wish_job(w.b) == 0
    async with w.db() as s:
        (await s.get(LearnTopic, 2)).content = {"lesson": [{"h": "x", "p": "y"}]}
        await s.commit()
    assert await wish.wish_job(w.b) == 1 and await wish.wish_job(w.b) == 0
    async with w.db() as s:
        assert (await s.get(Setting, "wish:7")).value == {"list": ["Tarix"]} and await wish.wanted(s) == [("Tarix", 1)]


async def test_boss_picks_purposes(w, monkeypatch):  # noqa: F811
    for m in (LA, center):
        monkeypatch.setattr(m, "Session", w.db)
    async with w.db() as s:
        await _topic(s, "m2-1", "m2")
        s.add(Staff(full_name="R", tg_id=1, roles="rahbar", current_role="rahbar", phone="+998900000001"))
        await s.commit()
    await w.tap(1, "fnw:0:attest")
    await w.tap(7, "fnw:0:milliy")                                          # rahbar bo'lmagan odam o'zgartira olmaydi
    async with w.db() as s:
        assert (await LA._ways(s, (await LA._tracks(s))[1]))[0]["why"] == ["noldan", "milliy"]
        await w.tap(1, "fnl:3")                                             # fizika yoqildi, lekin darsi yo'q: chiqmaydi
    async with w.db() as s:
        assert (await s.get(Setting, "subjects_active")).value == {"list": ["Matematika", "Fizika"]}
        assert [x["f"] for x in await LA._ways(s, (await LA._tracks(s))[1])] == ["Matematika"]
