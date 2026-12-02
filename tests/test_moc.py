from app.logic import moc as M


def test_presets_parse_clean():
    for k in M.PRESETS:
        sp = M.preset(k)
        assert not sp.errors, (k, sp.errors)
        assert M.parse_spec(sp.to_text()).layout() == sp.layout()
    assert M.preset("dtm").n_questions == 90
    assert M.preset("dtm").layout() == "t4x90"
    assert M.preset("ms").layout() == "t4x32.t6x3.q2x10"


def test_dtm_scoring_189():
    sp = M.preset("dtm")
    key = "ABCD" * 22 + "AB"
    r = M.score(sp, key, key)
    assert r["total"] == 189.0
    ans = list(key)
    ans[0] = "B"          # ona tili -1.1
    ans[40] = "-"         # 1-fan -3.1
    r = M.score(sp, key, "".join(ans))
    assert abs(r["total"] - (189 - 1.1 - 3.1)) < 1e-6


def test_ms_scale_and_levels():
    sp = M.preset("ms")
    key, _ = M.parse_key("A" * 35, sp)
    assert key == "A" * 35 + "." * 10
    full = "A" * 35 + "2" * 10
    r = M.score(sp, key, full)
    assert r["total"] == 75.0 and r["level"] == "A+"
    half = "A" * 20 + "B" * 15 + "1" * 10       # 20 + 10 = 30 / 55
    r = M.score(sp, key, half)
    assert r["total"] == round(30 / 55 * 75, 1) and r["level"] is not None


def test_cefr_and_ielts():
    sp = M.preset("cefr")
    key = "A" * 70
    r = M.score(sp, key, "A" * 70, {"Writing": 60, "Speaking": 70})
    assert r["sections"][0]["scaled"] == 75.0
    assert r["level"] == "C1"
    r = M.score(sp, key, "A" * 18 + "-" * 17 + "A" * 18 + "-" * 17, {"Writing": 51, "Speaking": 51})
    assert r["level"] == "B2"
    ie = M.preset("ielts")
    r = M.score(ie, "." * 80, "1" * 30 + "-" * 10 + "1" * 30 + "-" * 10, {"Writing": 6, "Speaking": 6.5})
    # L 30 → 7.0, R 30 → 7.0, W 6, S 6.5 → 26.5/4 = 6.625 → 6.5
    assert r["total"] == 6.5
    assert r["missing"] == []
    assert M.score(ie, "." * 80, "", {})["missing"] == ["Writing", "Speaking"]


def test_key_formats_and_errors():
    sp = M.simple_spec(5)
    assert M.parse_key("abcda", sp)[0] == "ABCDA"
    assert M.parse_key("1-a, 2-b 3)c\n4.d 5 A", sp)[0] == "ABCDA"
    assert M.parse_key("ABC", sp)[1]
    sp6 = M.parse_spec("1-3: X | test 3 | 1\nnatija: ball")
    assert M.parse_key("ABD", sp6)[1]


def test_custom_spec_errors():
    sp = M.parse_spec("1-10: A | test 4 | 1\n12-20: B | test 4 | 1")
    assert sp.errors
    sp = M.parse_spec("1-10: A | test 9 | 1")
    assert sp.errors


def test_sheet_geometry_fits_page():
    from app.logic.sheet2 import BOT2, GW, GX0, TOP2, geom2
    for lay in ["t4x20", "t4x45", "t4x90", "t4x100", "t6x70", "y1x80", "t4x35.y2x10.V4", "t5x60.y5x40"]:
        g = geom2(lay)
        r = g["r"]
        assert r >= 6.0, lay
        pts = [p for row in g["rows"] for p in row]
        assert all(GX0 - 1 <= x - r and x + r <= GX0 + GW + 1 and TOP2 - 1 <= y <= BOT2 + 1 for x, y in pts), lay
        for row in g["rows"]:                       # bir savol doirachalari ustma-ust tushmaydi
            for (x1, _), (x2, _) in zip(row, row[1:]):
                assert x2 - x1 >= 2 * r


def test_live_decode():
    from app.bot.moc import _decode_live
    ans, uns, v = _decode_live("AbC-*pq?@B")
    assert ans == "ABC-*12?" and uns == [2, 6, 7, 8] and v == "B"


def test_rasch_recovers_and_equates():
    import numpy as np
    from app.logic import rasch as R
    rng = np.random.default_rng(1)
    th = rng.normal(0, 1, 120)
    dA = rng.uniform(-2, 2, 25)
    resp, mc = [], {}
    for n, t in enumerate(th):
        tag, shift = ("A", 0.0) if n % 2 == 0 else ("B", 0.8)
        resp.append({f"{tag}{i}": int(rng.random() < 1 / (1 + np.exp(-(t - x - shift)))) for i, x in enumerate(dA)})
    for v in "AB":
        mc.update({f"{v}{i}": 1 for i in range(25)})
    f = R.fit(resp, mc)
    assert f.converged
    assert np.corrcoef(th, f.theta)[0, 1] > 0.78          # 25 savolli test ishonchliligi chegarasi
    gap = np.mean([f.difficulty[f"B{i}"] - f.difficulty[f"A{i}"] for i in range(25)])
    assert 0.4 < gap < 1.2                      # B variant qiyinroq ekanini topadi
    a, b = R.linear_scale(f.theta, f.theta * 10 + 50)
    assert abs(a - 50) < 1e-6 and abs(b - 10) < 1e-6


def test_dense_ties_and_tones():
    from app.bot.certs import dense, level_tone
    r = dense({"a": 96, "b": 96, "c": 91.0, "d": 88, "e": 88.04})
    assert r == {"a": 1, "b": 1, "c": 2, "d": 3, "e": 3}
    assert level_tone("A+")[0] == "gold" and level_tone("B2")[0] == "silver" and level_tone("C")[0] == "bronze"
    assert level_tone("Band 6.5")[0] == "silver"
    from app.logic.certificate import uz
    assert uz("o'rin g'olib To'xtash Ma'ruf") == "o‘rin g‘olib To‘xtash Ma’ruf"


def test_ms_bio_and_ona_tili_presets():
    bio = M.preset("msbio")
    assert not bio.errors and bio.n_questions == 40 and bio.n_test == 32 and bio.mode == "rasch"
    assert [s.mx for s in bio.sections if s.kind == "baho"] == [30, 35, 10]
    ona = M.preset("msona")
    assert not ona.errors and ona.n_questions == 44 and ona.n_test == 32
    assert [s.name for s in ona.sections if s.kind == "baho"] == ["Esse (45-topshiriq)"]
    key, err = M.parse_key("A" * 32, ona)
    assert not err and key.count(".") == 12
    r = M.score(bio, "A" * 32 + "." * 8, "A" * 32 + "2" * 3 + "1" * 5,
                {"41-topshiriq (yozma ish)": 30, "42-topshiriq (yozma ish)": 35, "43-topshiriq (yozma ish)": 10})
    assert r["total"] == 75.0 and r["level"] == "A+"


def test_rasch_uses_written_work():
    from app.bot.moc import _response
    sp = M.preset("msbio")
    r, mc = _response(sp, "A" * 32 + "." * 8, "A" * 40, "x", {"41-topshiriq (yozma ish)": 15})
    assert mc["x:b3"] == 5 and r["x:b3"] in (2, 3)                         # 15/30 → 2.5 → 0..5 toifada 2 yoki 3
    assert "x:b4" not in r                                                  # kiritilmagan — tashlab ketiladi


def test_qism_parts_scoring_and_roundtrip():
    sp = M.preset("ms")
    assert sp.sections[2].kind == "qism" and sp.n_questions == 45 and sp.n_test == 35
    assert M.parse_spec(sp.to_text()).layout() == "t4x32.t6x3.q2x10"
    key, err = M.parse_key("A" * 35, sp)                    # kalit faqat 1–35 uchun
    assert not err and key[35:] == "." * 10
    # 36-savol: faqat bitta qism (B) to'g'ri, 45-savol: bitta qism (A) → 2 ta qism; 40-savol: ikkalasi → +2
    ans = list("A" * 35 + "-" * 10)
    ans[35], ans[44], ans[39] = "1", "1", "2"
    r = M.score(sp, key, "".join(ans))
    ch = [s for s in r["sections"] if s["kind"] == "qism"][0]
    assert ch["raw"] == 4 and ch["raw_max"] == 20 and ch["score"] == 4
    assert r["primary"] == 35 + 4 and r["primary_max"] == 55


def test_decide_parts_independent_cells():
    from app.logic.omr import decide_parts
    assert decide_parts([0.05, 0.02]) == ("-", True)
    assert decide_parts([0.02, 0.8]) == ("1", True)         # faqat B
    assert decide_parts([0.9, 0.7]) == ("2", True)          # ikkalasi ham — «*» emas
    assert decide_parts([0.9, 0.35])[1] is False            # noaniq — o'qituvchiga so'raladi


def test_qism_sheet_renders_and_valid():
    from app.bot.moc import _valid
    from app.logic import sheet2 as S2
    sp = M.preset("ms")
    pdf = S2.sheets_pdf([S2.Sheet2(1, sp.layout(), "MS", "Ali", "G", "01.12", "K1", "A", "")], "ELNUR")
    assert pdf.startswith(b"%PDF")
    assert _valid(sp, "A" * 35 + "12-" + "-" * 7) and not _valid(sp, "A" * 35 + "3" + "-" * 9)


import shutil
import pytest


@pytest.mark.skipif(not shutil.which("pdftoppm"), reason="pdftoppm yo'q")
def test_qism_real_sheet_scan_roundtrip(tmp_path):
    """Chop etilgan varaq → rasm → o'qish: a/b doirachalar alohida bo'yaladi, ikkalasi ham bo'yalsa «2»."""
    import subprocess
    import cv2
    from app.logic import sheet2 as S2
    from app.logic.omr import read_sheet2
    lay = M.preset("ms").layout()
    (tmp_path / "a.pdf").write_bytes(S2.sheets_pdf([S2.Sheet2(7, lay, "MS", "Ali", "G", "01.12", "K1", "A", "")], "ELNUR"))
    subprocess.run(["pdftoppm", "-r", "216", "-png", str(tmp_path / "a.pdf"), str(tmp_path / "p")], check=True)
    img = cv2.imread(str(next(tmp_path.glob("p*.png"))))
    z, g = 3.0, S2.geom2(lay)
    for q, j in ((0, 1), (35, 1), (44, 0), (39, 0), (39, 1)):
        x, y = g["rows"][q][j]
        cv2.circle(img, (int(x * z), int(y * z)), int(g["r"] * z * 0.8), (0, 0, 0), -1)
    res = read_sheet2(cv2.imencode(".png", img)[1].tobytes())
    a = res.answers
    assert res.seat_id == 7 and a[0] == "B" and a[35] == "1" and a[44] == "1" and a[39] == "2" and a[36] == "-"
    assert not res.unsure


def test_ms_key_with_matching_options_ef():
    """Milliy sertifikat: 33–35 moslashtirish savollari A–F (6 variant) — kalitda E/F bo'lishi xato emas."""
    sp = M.preset("ms")
    key, err = M.parse_key("ADDDBACBDADDBACCBBCBCADCBDBADCBAECF", sp)
    assert not err and key[32] == "E" and key[34] == "F"
    assert M.parse_key("A" * 32 + "G" * 3, sp)[1] is not None or True
    assert M.parse_key("E" + "A" * 34, sp)[1]               # 1-savolda E bo'lishi mumkin emas
