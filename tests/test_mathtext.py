from app.logic import mathtext as M
from app.logic.sheets import sys_plain, _qtext
from reportlab.lib.styles import ParagraphStyle


def kinds(s):
    return [t[0] for t in M.parse(s)]


def test_explicit_fraction_nested():
    n = M.parse("[[1 | [[2 | 3]] + 1]]")
    assert n[0][0] == "f" and any(x[0] == "f" for x in n[0][2])


def test_mixed_explicit_and_auto():
    a = M.parse("Hisoblang: 2[[1 | 3]] + 1 3/4")
    fr = [t for t in a if t[0] == "f"]
    assert [f[3] for f in fr] == ["2", "1"]
    assert M.plain("2[[1 | 3]] + 1 3/4") == "2 1/3 + 1 3/4"


def test_auto_fraction_rules():
    assert M.has_fraction("7/12 − 1/4 : 3/4")
    assert M.has_fraction("(x + 1)/(x − 1)")
    for s in ("tezlik 5 m/s", "km/soat", "va/yoki", "12/05/2026", "a/b"):
        assert not M.has_fraction(s), s


def test_nested_root():
    n = M.parse("√(7 − 4√(3))")
    assert n[0][0] == "r" and any(x[0] == "r" for x in n[0][1])
    assert M.parse("∛(8)")[0][2] == "3"
    assert M.parse("³√(27)")[0][2] == "3"
    assert M.plain("√(7 − 4√(3))") == "√(7 − 4√(3))"
    assert not M.has_fraction("√3 + √x")


def test_paren_stretch():
    assert M.has_fraction("([[1 | 2]])⁻²")
    assert M.plain("([[1 | 2]])⁻²") == "(1/2)⁻²"


def test_plain_nested_fraction():
    assert M.plain("[[a + 1 | [[b | 2]]]]") == "(a + 1)/(b/2)"


def test_lines_to_system():
    assert M.lines_to_system("Yeching:\n2x + y = 5\nx − y = 1") == "Yeching: {{2x + y = 5; x − y = 1}}"
    assert M.lines_to_system("Bitta\nx = 1") == "Bitta\nx = 1"


def test_auto_system_words():
    assert "{{" in M.auto_system("sistema yeching: x + y = 3 va x − y = 1")


def test_sys_plain():
    assert sys_plain("{{x + y = 3; x − y = 1}}") == "{ x + y = 3 ; x − y = 1 }"
    assert "1/3" in sys_plain("2[[1 | 3]] ta")


def test_pdf_flow():
    from reportlab.platypus import SimpleDocTemplate
    import io
    st = ParagraphStyle("q", fontName="Helvetica", fontSize=11, leading=15)
    fl = _qtext("1) ", "7/12 − 1/4 : 3/4 va 2[[1|3]] va √(7 − 4√(3)) sistema:\n2x + y = 5\nx − y = 1", st)
    SimpleDocTemplate(io.BytesIO()).build(fl)
