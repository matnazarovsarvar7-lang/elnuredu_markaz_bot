from app.logic import attest as A


def test_outlook_by_category():
    assert A.to_stage1(39, 40) == 78.0
    o = dict(A.outlook(62, "birinchi"))
    assert o["Oliy toifa beriladi"] == "2-bosqichda kamida 18 ball"
    assert o["Birinchi toifa saqlanadi"] == "2-bosqichda kamida 8 ball"
    assert "erishib bo'lmaydi" in dict(A.outlook(50, "oliy"))["Oliy toifa saqlanadi"]
    assert "lavozimiga muvofiq emas" in A.text(30, 80, "mutaxassis").lower()


def test_verdict_and_kind():
    assert A.verdict(75, "birinchi") == "Birinchi toifa saqlanadi"
    assert A.verdict(81, "birinchi") == "Oliy toifa beriladi"
    assert A.verdict(65, "birinchi") == "Ikkinchi toifaga tushiriladi"
    assert A.verdict(65, "birinchi", "tashqari") == A.KEEP_OUT          # navbatdan tashqarida tushirilmaydi
    assert A.verdict(50, "oliy", "tashqari") == A.KEEP_OUT
    assert A.clean_kind("x") == "majburiy"


def test_plan_states():
    p = A.plan(62, "birinchi")
    assert [(o["need"], o["ask"], o["state"]) for o in p["opts"]] == [(80, 18, "ask"), (70, 8, "ask")]
    assert p["fall"] == "Ikkinchi toifaga tushiriladi" and not p["warn"]
    p = A.plan(50, "oliy")
    assert p["opts"][0]["state"] == "no" and p["warn"]
    assert not A.plan(50, "oliy", "tashqari")["warn"]                      # navbatdan tashqarida ogohlantirish yo'q
    p = A.plan(None, "ikkinchi")
    assert p["opts"][0]["ask"] is None and p["opts"][0]["state"] == "plan"
    assert A.plan(75, "birinchi")["opts"][1]["state"] == "ok"


def test_text_respects_kind():
    maj = A.text(30, 80, "mutaxassis")
    tash = A.text(30, 80, "mutaxassis", "tashqari")
    assert "muvofiq emas" in maj.lower() and "tushirilmaydi" not in maj
    assert "muvofiq emas" not in tash.lower() and "tushirilmaydi" in tash
    assert A.text(30, 80, "mutaxassis", None) == maj


def test_apply_window_and_deadlines():
    from datetime import date
    w = A.apply_window(date(2026, 12, 2))
    assert w == {"open": False, "start": "2027-01-01", "stop": "2027-03-01", "days": 30}
    w = A.apply_window(date(2027, 2, 10))
    assert w["open"] and w["stop"] == "2027-03-01" and w["days"] == 19
    w = A.apply_window(date(2027, 3, 1))                 # 1-martda qabul to'xtaydi: keyingi oyna avgustda
    assert not w["open"] and w["start"] == "2027-08-01"
    assert A.apply_window(date(2027, 9, 30))["open"] and A.apply_window(date(2027, 10, 1))["start"] == "2028-01-01"
    d = A.deadlines(date(2026, 12, 2))
    assert d["cycle"] == 5 and len(d["exempt"]) == 8 and len(d["docs"]) == 3 and "lex.uz" in d["source"]
