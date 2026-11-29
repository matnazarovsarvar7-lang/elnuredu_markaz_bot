"""Qatnashchi kabineti: natija sahifasi ma'lumoti va rasmli sertifikat."""
import io
from datetime import date
from types import SimpleNamespace as NS

from PIL import Image

from app.logic import certificate as C
from app.logic import moc as M
from app.logic import result_view as RV

SPEC = ("nom: Milliy sertifikat\n1-6: Test | test 4 | 1\n7-8: Yozma | yozma 2 | 1\nnatija: shkala 100\n"
        "daraja: 70 A; 46 C\nmavzu: 1-3 Algebra; 4-6 Geometriya")


def _seat(i, ans, key="ABCDAB"):
    sp = M.parse_spec(SPEC)
    r = M.score(sp, key + "..", ans)
    return NS(id=i, result=r, absent=False, answers=ans, variant="A", name=f"Q{i}", student_id=None, tg_id=100 + i)


def test_gauge_next_level():
    sp = M.parse_spec(SPEC)
    g = RV.gauge(sp, 50.0, 100.0)
    assert [x["name"] for x in g["levels"]] == ["C", "A"]
    assert g["next"] == {"name": "A", "need": 20.0}
    assert RV.gauge(sp, 80, 100)["next"] is None


def test_questions_status_and_trap():
    sp = M.parse_spec(SPEC)
    key = "ABCDAB.."
    all_ans = ["ABCDAB21", "BBCDAB20", "BBCDAC10", "BACDA-02"]
    qs = RV.questions(sp, key, all_ans[1], all_ans)
    assert qs[0]["st"] == "bad" and qs[0]["a"] == "B" and qs[0]["k"] == "A"
    assert qs[0]["trap"] == "B"                     # 75% B ni tanlagan, to'g'ri A — 25%
    assert qs[1]["st"] == "ok" and qs[1]["trap"] == ""
    assert qs[6]["kind"] == "y" and qs[6]["st"] == "ok"          # 2/2
    assert qs[7]["st"] == "bad"                                   # 0/2
    q2 = RV.questions(sp, key, all_ans[3], all_ans)
    assert q2[5]["st"] == "blank" and q2[7]["st"] == "ok"
    assert q2[6]["st"] == "bad"


def test_sections_weak_hist():
    zs = [_seat(1, "ABCDAB22"), _seat(2, "BBCDAA10"), _seat(3, "BACCAB00")]
    me = zs[1]
    secs = RV.sections(me.result, [z.result for z in zs if z is not me])
    assert secs[0]["you"] == round(100 * 4 / 6) and secs[0]["avg"] == 75
    me.result["topics"] = {"Algebra": [2, 3], "Geometriya": [2, 3], "Ehtimollik": [0, 2]}
    weak, strong = RV.weak_topics(me.result)
    assert weak[0]["name"] == "Ehtimollik" and weak[0]["miss"] == 2
    assert strong is None
    h = RV.histogram([10, 50, 55, 90], 100, 55)
    assert sum(h["bars"]) == 4 and h["mine"] == 5 and h["better"] == 67


def test_detail_consistent_with_result():
    sp = M.parse_spec(SPEC)
    zs = [_seat(1, "ABCDAB22"), _seat(2, "BBCDAA10"), _seat(3, "BACCAB00")]
    for k, z in enumerate(sorted(zs, key=lambda z: -z.result["total"]), 1):
        z.result["rank"] = k
    moc = NS(title="MOC №3", date=date(2026, 11, 23), keys={"A": "ABCDAB.."}, meta={"sol": {"pages": 3}},
             booklets={"A": {"pages": 4}})
    d = RV.detail(moc, sp, zs[1], zs)
    assert d["total"] == zs[1].result["total"] and d["n"] == 3 and d["rank"] == zs[1].result["rank"]
    assert d["total_txt"] == M.fmt_total(sp, zs[1].result)
    assert len(d["questions"]) == 8 and d["sol"]["pages"] == 3 and d["q_pages"] == 4


def test_certificate_with_photo():
    buf = io.BytesIO()
    Image.new("RGB", (600, 900), (200, 180, 160)).save(buf, "JPEG")
    c = C.Cert(kind="moc_level", name="Madina Yusupova", category="Milliy sertifikat · C daraja",
               body="Sinov imtihonida 47.8 ball bilan C darajasini qo'lga kiritdi.", praise="Barakalla!",
               emblem_big="C", emblem_small="DARAJA", score_big="47.8", date_txt="23-noyabr, 2026",
               number="ELN-2026-00005", verify_url="https://t.me/x?start=c5_ab", photo=buf.getvalue())
    im = C.render(c)
    assert im.size == (C.W, C.H)
    px = im.getpixel((560, 1350))                    # rasm markazi — rasm rangi
    assert abs(px[0] - 200) < 12 and abs(px[1] - 180) < 12
    c.photo = b"not an image"
    assert C.render(c).size == (C.W, C.H)            # buzuq rasm — oddiy (medalli) sertifikat
