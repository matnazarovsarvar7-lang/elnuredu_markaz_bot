"""Ilova bor bo'lsa ota-ona/o'quvchi pastki menyusi qisqa; yo'q bo'lsa — to'liq (zaxira)."""
from app.bot import keyboards as K


def _texts(kb):
    return [b.text for row in kb.keyboard for b in row]


def test_parent_menu_trim():
    short = _texts(K.parent_menu(switch=True, app=True))
    assert short == [K.B_CHILD, K.B_OTEST, K.B_HELP, K.B_SWITCH]
    full = _texts(K.parent_menu())
    for b in (K.B_RATING, K.B_HOMEWORK, K.B_MARKET, K.B_PARENT_PAY, K.B_APPEAL):
        assert b in full and b not in short


def test_student_menu_trim():
    assert _texts(K.student_menu(app=True)) == [K.B_ME, K.B_OTEST, K.B_HELP]
    full = _texts(K.student_menu())
    assert K.B_RATING in full and K.B_MARKET in full and K.B_HOMEWORK in full and K.B_APPEAL in full
