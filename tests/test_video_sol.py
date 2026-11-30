"""Video yechim: savol → soniya xaritasi (make_video.py chiqishi) va natija JSON'i."""
from datetime import date
from types import SimpleNamespace as NS

from app.logic import moc as M
from app.logic import result_view as RV


def test_parse_vmap_ok_and_errors():
    v, err = RV.parse_vmap({"q": {"1": 6, "2": "95", "45": 2100}}, 45)
    assert err == "" and v == {"1": 6, "2": 95, "45": 2100}
    assert RV.parse_vmap({"q": {}}, 45)[0] is None
    assert RV.parse_vmap([1, 2], 45)[0] is None
    assert RV.parse_vmap({"q": {"46": 5}}, 45)[0] is None           # savol soni dan katta
    assert RV.parse_vmap({"q": {"1": -3}}, 45)[0] is None          # manfiy soniya
    assert RV.parse_vmap({"q": {"x": 3}}, 45)[0] is None
    assert RV.parse_vmap({"q": {"1": 99999}}, 45)[0] is None       # 6 soatdan uzun


def _moc(sol):
    return NS(title="MOC", date=date(2026, 11, 30), keys={"A": "AB"}, meta={"sol": sol}, booklets={"A": {"pages": 1}})


def _seat():
    return NS(id=1, name="Test", variant="A", answers="AB", absent=False,
              result={"total": 2, "total_max": 2, "percent": 100, "level": "", "sections": [], "topics": {}, "rank": 1})


def test_detail_exposes_vmap_only_with_video():
    sp = M.parse_spec("nom: T\n1-2: Test | test 4 | 1\nnatija: foiz")
    z = _seat()
    d = RV.detail(_moc({"video": "https://youtu.be/abc", "vmap": {"1": 6, "2": 95}}), sp, z, [z])
    assert d["sol"]["video"] == "https://youtu.be/abc" and d["sol"]["vmap"] == {"1": 6, "2": 95}
    d = RV.detail(_moc({"vmap": {"1": 6}}), sp, z, [z])            # havola yo'q — xarita ham ko'rsatilmaydi
    assert d["sol"]["vmap"] == {}
    d = RV.detail(_moc({"pages": 3}), sp, z, [z])
    assert d["sol"] == {"pages": 3, "video": "", "vmap": {}}
