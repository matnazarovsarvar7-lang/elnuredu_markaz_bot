"""Rahbar pul harakati: davrlar, o'sish/kamayish, eng yaxshi/yomon, qayerdan-qayerga."""
from datetime import date

from app import flow_api as FA


def _data():
    pays = [{"date": date(2026, 10, 5), "method": "naqd", "amount": 1_000_000, "real": True, "status": "tasdiq"},
            {"date": date(2026, 11, 5), "method": "karta", "amount": 3_000_000, "real": True, "status": "tasdiq"},
            {"date": date(2026, 12, 2), "method": "naqd", "amount": 2_000_000, "real": True, "status": "tasdiq"},
            {"date": date(2025, 12, 2), "method": "naqd", "amount": 1_000_000, "real": True, "status": "tasdiq"}]
    exps = [{"date": date(2026, 11, 7), "category": "ijara", "amount": 1_500_000, "method": "naqd", "real": True},
            {"date": date(2026, 12, 3), "category": "ijara", "amount": 500_000, "method": "naqd", "real": True}]
    sales = [{"date": date(2026, 12, 4), "service": "Chop", "amount": 100_000, "method": "naqd", "qty": 1, "profit": 0}]
    outs = [{"date": date(2026, 12, 5), "amount": 300_000, "method": "naqd"}]
    return {"pays": pays, "exps": exps, "sales": sales, "outs": outs}


def test_buckets_and_quarter_bounds():
    b = FA.bucket_of("chorak", date(2026, 12, 6))
    assert b[0] == date(2026, 10, 1) and b[1] == date(2026, 12, 31)
    assert FA.bucket_of("chorak", date(2026, 2, 1))[1] == date(2026, 3, 31)
    assert FA.bucket_of("oy", date(2026, 2, 10))[1] == date(2026, 2, 28)
    bl = FA.buckets("oy", date(2026, 12, 6))
    assert len(bl) == 12 and bl[-1][0] == date(2026, 12, 1) and bl[0][0] == date(2026, 1, 1)


def test_summary_growth_best_worst_yoy():
    r = FA.summarize(_data(), "oy", date(2026, 12, 6))
    cur, prev = r["cur"], r["prev"]
    assert cur["tushum"] == 2_100_000 and cur["chiqim"] == 800_000 and cur["sof"] == 1_300_000 and cur["open"]
    assert prev["tushum"] == 3_000_000 and prev["sof"] == 1_500_000
    assert cur["d_tushum"] == -30.0                       # noyabrdan kamaygan
    assert r["best"]["label"].startswith("noy") and r["worst"]["label"].startswith("okt")
    assert r["yoy"]["tushum"] == 1_000_000 and r["yoy"]["d_tushum"] == 110.0
    assert {x["k"]: x["v"] for x in r["out"]} == {"ijara": 500_000, "Oylik va avans": 300_000}
    assert [x["k"] for x in r["in"]] == ["Naqd to'lovlar", "Karta to'lovlar", "Xizmat sotuvi"]


def test_pct_zero_prev_is_none():
    assert FA.pct(5, 0) is None and FA.pct(150, 100) == 50.0


def test_digest_and_history_text():
    from app.bot import money_digest as MD
    sm = FA.summarize(_data(), "hafta", date(2026, 12, 7))      # dushanba: o'tgan hafta 30.11–06.12
    t = MD.digest_text(sm)
    assert "Haftalik pul xulosasi" in t and "30.11–06.12" in t
    assert "2 100 000" in t and "Sof natija" in t               # 2 mln to'lov + 100k xizmat
    h = MD.history_text(sm)
    assert "Haftalik pul tarixi" in h and "30.11" in h
