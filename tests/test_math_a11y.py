import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.diagram import describe, parse_description, render_svg
from app.main import app
from app.mathspeak import spoken_math
from tests.test_capture import c, start_exam  # noqa: F401  (c is a fixture)

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"


def go_to(c, qtype):  # noqa: F811
    sid = start_exam(c).json()["state"]["session_id"]
    for _ in range(8):
        p = c.get(f"/exam/{sid}/paper").json()
        if p["questions"][p["focus"]["index"]]["type"] == qtype:
            return sid
        c.post(f"/exam/{sid}/say", data={"text": "agla"})
    raise AssertionError(f"no {qtype} question reached")


def answer(c, sid, text):  # noqa: F811
    r = c.post(f"/exam/{sid}/say", data={"text": text}).json()
    return r, r["state"]["answer"]


@pytest.mark.parametrize("latex,words", [
    ("x^{2} + 2x = 0", "x squared plus 2 x equals 0"),
    ("\\mathrm{H_{2}O}", "H 2 O"),
    ("\\frac{a}{b}", "a over b"),
    ("\\sqrt[3]{x}", "cube root of x"),
    ("\\cos\\left(\\theta\\right)", "cosine of theta"),
])
def test_spoken_math(latex, words):
    assert spoken_math(latex) == words


def test_spoken_math_unvoiceable_is_none():
    assert spoken_math("\\unknownmacro{x}") is None and spoken_math(None) is None


def test_math_answer_has_latex_and_spoken_readback(c):  # noqa: F811
    sid = go_to(c, "math")
    r, a = answer(c, sid, "x square plus two x equals zero")
    assert a["verbatim_text"] == "x square plus two x equals zero"  # never modified
    assert a["parsed_latex"] == "x^{2} + 2x = 0" and a["latex"] == a["parsed_latex"]
    assert a["spoken"] == "x squared plus 2 x equals 0"
    assert r["speak"].startswith("Here's what I heard: x squared plus 2 x equals 0.")
    assert "Shall I keep it" in r["speak"] and "\\" not in r["speak"]
    p = c.get(f"/exam/{sid}/paper").json()
    m = next(q for q in p["questions"] if q["type"] == "math")["answer"]["math"]
    assert m == {"latex": "x^{2} + 2x = 0", "spoken": "x squared plus 2 x equals 0"}


def test_chemistry_formula_parsed(c):  # noqa: F811
    sid = go_to(c, "chemistry")
    _, a = answer(c, sid, "H2O")
    assert a["latex"] == "\\mathrm{H_{2}O}"
    assert a["spoken"] == "H 2 O"


def test_parse_failure_falls_back_to_words(c):  # noqa: F811
    sid = go_to(c, "math")
    r, a = answer(c, sid, "I really do not know this one")
    assert a["verbatim_text"] == "I really do not know this one"
    assert "latex" not in a or not a["latex"]
    p = c.get(f"/exam/{sid}/paper").json()
    assert next(q for q in p["questions"] if q["type"] == "math")["answer"]["math"] is None


def test_theory_answer_not_given_math_view(c):  # noqa: F811
    sid = go_to(c, "text")
    _, a = answer(c, sid, "x square plus two x")
    assert "spoken" not in a


def test_katex_assets_served_locally(c):  # noqa: F811
    for f in ("katex.min.js", "katex.min.css", "mhchem.min.js", "render-a11y-string.min.js"):
        r = c.get(f"/static/vendor/katex/{f}")
        assert r.status_code == 200 and len(r.content) > 1000
    css = c.get("/static/vendor/katex/katex.min.css").text
    fonts = set(re.findall(r"url\(([^)]+\.woff2)\)", css))
    assert fonts
    for f in fonts:
        assert c.get("/static/vendor/katex/" + f).status_code == 200
    assert "http://" not in css and "https://" not in css


def test_no_external_urls_in_page():
    html = (STATIC / "paper.html").read_text(encoding="utf-8")
    refs = re.findall(r'(?:src|href)=["\']([^"\']+)["\']', html)
    assert not [u for u in refs if re.match(r"(https?:)?//", u)]
    assert "googleapis" not in html and "cdn" not in html.lower()
    for need in ("htmlAndMathml", 'role="math"', "aria-label", "heard as:",
                 "kept your words — couldn’t format this one"):
        assert need in html


def test_diagram_svg_has_role_img_and_description():
    spec = parse_description("triangle ABC, right angle at B, AB five, BC twelve")
    svg = render_svg(spec)
    assert 'role="img"' in svg and "aria-label=" in svg
    assert "Right angle at B" in svg and "AB 5" in svg
    assert describe(spec) in svg.replace("&amp;", "&")


def test_diagram_alt_in_paper_state(c):  # noqa: F811
    sid = go_to(c, "diagram")
    c.post(f"/exam/{sid}/say", data={"text": "triangle ABC, right angle at B, AB five, BC twelve"})
    c.post(f"/exam/{sid}/say", data={"text": "yes"})
    q = next(q for q in c.get(f"/exam/{sid}/paper").json()["questions"] if q["type"] == "diagram")
    assert q["answer"]["diagram_url"] and "Right angle at B" in q["answer"]["diagram_alt"]
    assert c.get(q["answer"]["diagram_url"]).headers["content-type"].startswith("image/svg")


def test_blank_candidate_id_starts_guest_session(c):  # noqa: F811
    r = c.post("/exam/start", data={"candidate_id": "   "})
    assert r.status_code == 200 and r.json()["state"]["candidate_id"].startswith("guest-")
    r2 = TestClient(app).post("/exam/start")
    assert r2.status_code == 200 and r2.json()["state"]["candidate_id"] != r.json()["state"]["candidate_id"]
