import pytest

from app.mathparse import parse_spoken
from tests.test_capture import c, qid  # noqa: F401  (fixture + helper)

CASES = [
    ("x square plus do x", "x^2 + 2x", "x^{2} + 2x"),
    ("do by teen", "2/3", "\\frac{2}{3}"),
    ("H two O", "H2O", "\\mathrm{H_{2}O}"),
    ("C O two", "CO2", "\\mathrm{CO_{2}}"),
    ("x square plus two x equals zero", "x^2 + 2x = 0", "x^{2} + 2x = 0"),
    ("x cube minus teen", "x^3 - 3", "x^{3} - 3"),
    ("x to the power n", "x^n", "x^{n}"),
    ("square root of x", "sqrt(x)", "\\sqrt{x}"),
    ("root do", "sqrt(2)", "\\sqrt{2}"),
    ("two point five into four", "2.5 * 4", "2.5 \\times 4"),
    ("a upon b", "a/b", "\\frac{a}{b}"),
    ("sin theta", "sin(θ)", "\\sin\\left(\\theta\\right)"),
    ("sin square x plus cos square x barabar hai ek", "sin^2(x) + cos^2(x) = 1",
     "\\sin^{2}\\left(x\\right) + \\cos^{2}\\left(x\\right) = 1"),
    ("log x", "log(x)", "\\log\\left(x\\right)"),
    ("paanch jama saat barabar twelve", "5 + 7 = 12", "5 + 7 = 12"),
    ("twenty three ghata das", "23 - 10", "23 - 10"),
    ("x divided by two", "x/2", "\\frac{x}{2}"),
    ("open bracket a plus b close bracket square", "(a + b)^2",
     "\\left(a + b\\right)^{2}"),
    ("two H two O", "2H2O", "2\\mathrm{H_{2}O}"),
    ("Na Cl", "NaCl", "\\mathrm{NaCl}"),
    ("point five times x", "0.5 * x", "0.5 \\times x"),
    ("minus x plus y", "-x + y", "-x + y"),
]


@pytest.mark.parametrize("spoken,notation,latex", CASES)
def test_parse(spoken, notation, latex):
    assert parse_spoken(spoken) == {"notation": notation, "latex": latex}


@pytest.mark.parametrize("spoken", ["", "the answer is photosynthesis", "do teen",
                                    "x plus", "x²", "हाँ", "open bracket x",
                                    "plus plus", "two point"])
def test_unparseable_is_none(spoken):
    assert parse_spoken(spoken) is None


def test_parse_endpoint_keeps_verbatim(c):  # noqa: F811
    raw = "  x square plus do x  "
    a = c.post("/answer", data={"question_id": qid(c), "transcript": raw}).json()
    r = c.post(f"/answer/{a['id']}/parse").json()
    assert r["verbatim_text"] == raw
    assert r["parsed_notation"] == "x^2 + 2x"
    assert r["parsed_latex"] == "x^{2} + 2x"
    assert c.get(f"/answer/{a['id']}").json()["parsed_notation"] == "x^2 + 2x"


def test_parse_endpoint_unparseable_and_missing(c):  # noqa: F811
    a = c.post("/answer", data={"question_id": qid(c), "transcript": "kuch bhi"}).json()
    r = c.post(f"/answer/{a['id']}/parse").json()
    assert r["parsed_notation"] is None and r["parsed_latex"] is None
    assert c.post("/answer/9999/parse").status_code == 404
