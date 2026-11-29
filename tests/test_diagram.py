import pytest
from fastapi.testclient import TestClient

from app import capture
from app.diagram import DiagramError, parse_description, readback, render_svg
from app.main import app


def spec(t):
    return parse_description(t)


def test_bar_graph():
    s = spec("bar graph: Monday ten, Tuesday twenty, Wednesday fifteen")
    assert s["type"] == "bar"
    assert [(i["label"], i["value"]) for i in s["items"]] == [
        ("Monday", 10), ("Tuesday", 20), ("Wednesday", 15)]
    svg = render_svg(s)
    assert svg.startswith("<svg") and all(w in svg for w in ("Monday", "Tuesday", "Wednesday", ">20<"))


def test_line_graph_digits_and_decimals():
    s = spec("line graph Jan 5, Feb seven point five, Mar 3")
    assert s["type"] == "line" and [i["text"] for i in s["items"]] == ["5", "7.5", "3"]
    assert "<polyline" in render_svg(s)


def test_right_triangle():
    s = spec("triangle ABC, right angle at B, AB five, BC twelve")
    assert s["vertices"] == ["A", "B", "C"] and s["right_angles"] == ["B"]
    assert s["sides"] == {"AB": "5", "BC": "12"}
    assert readback(s).startswith("Triangle ABC. Right angle at B. AB 5. BC 12.")
    svg = render_svg(s)
    assert all(f">{w}<" in svg for w in ("A", "B", "C", "5", "12"))
    assert "Not to scale" not in svg


def test_triangle_angles_units_spaced_letters():
    s = spec("triangle P Q R, angle P sixty degrees, angle PQR seventy, PQ six cm")
    assert s["vertices"] == ["P", "Q", "R"]
    assert s["angles"] == {"P": "60", "Q": "70"} and s["unit"] == "cm"
    svg = render_svg(s)
    assert "60°" in svg and "70°" in svg and "6 cm" in svg


def test_rectangle_and_square():
    r = spec("rectangle ABCD, AB eight, BC five")
    assert r["shape"] == "rectangle" and r["right_angles"] == list("ABCD")
    assert ">8<" in render_svg(r)
    sq = spec("square PQRS side four")
    assert set(sq["sides"].values()) == {"4"} and len(sq["sides"]) == 4


def test_circle():
    s = spec("circle centre O radius OA five cm")
    assert (s["centre"], s["radius"], s["radius_label"], s["unit"]) == ("O", "5", "OA", "cm")
    assert "r = 5 cm" in render_svg(s)
    assert spec("circle radius do")["radius"] == "2"  # Hinglish number, not a label


def test_series_circuit():
    s = spec("series circuit: battery six volt, switch closed, resistor ten ohm, bulb")
    assert [p["kind"] for p in s["components"]] == ["battery", "switch", "resistor", "bulb"]
    assert "6 volt" in readback(s) and "10 ohm" in readback(s)
    svg = render_svg(s)
    assert all(w in svg for w in ("Battery 6 V", "Switch (closed)", "Resistor 10 Ω", "Bulb"))


@pytest.mark.parametrize("text, msg", [
    ("", "did not hear"),
    ("draw a cat", "cannot draw"),
    ("bar graph Monday", "value for Monday"),
    ("bar graph ten", "without a label"),
    ("bar graph Monday minus five", "Negative"),
    ("triangle ABC AB one BC two CA ten", "cannot make a triangle"),
    ("triangle ABC angle A ninety angle B ninety", "180"),
    ("triangle ABC right angle at B AB five AC three", "longest"),
    ("quadrilateral ABCD AC five", "not a side"),
    ("circuit with a bulb and switch", "battery"),
    ("parallel circuit battery bulb", "series"),
])
def test_invalid(text, msg):
    with pytest.raises(DiagramError) as e:
        parse_description(text)
    assert msg in str(e.value)


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_URL", f"sqlite:///{tmp_path / 't.db'}")
    monkeypatch.setenv("AUDIO_DIR", str(tmp_path / "audio"))
    monkeypatch.setenv("DIAGRAM_DIR", str(tmp_path / "diagrams"))
    capture.reset_engine()
    yield TestClient(app)
    capture.reset_engine()


def answer(c, text):
    q = c.post("/question", json={"prompt_text": "Draw"}).json()["id"]
    return c.post("/answer", data={"question_id": q, "transcript": text}).json()["id"]


def test_api_readback_confirm_render(c, tmp_path):
    a = answer(c, "triangle ABC, right angle at B, AB five, BC twelve")
    r = c.post(f"/answer/{a}/diagram").json()
    assert "Is this correct" in r["speak"] and r["spec"]["type"] == "triangle"
    assert c.get(f"/answer/{a}/diagram.svg").status_code == 404  # nothing before haan
    r = c.post(f"/answer/{a}/diagram/confirm", data={"reply": "nahi"}).json()
    assert r["redo"] and not r["confirmed"] and c.get(f"/answer/{a}").json()["diagram_svg_path"] is None
    assert not c.post(f"/answer/{a}/diagram/confirm", data={"reply": "hmm"}).json()["understood"]
    r = c.post(f"/answer/{a}/diagram/confirm", data={"reply": "haan"}).json()
    assert r["confirmed"] and r["svg_path"].startswith(str(tmp_path / "diagrams"))
    assert c.get(f"/answer/{a}").json()["diagram_svg_path"] == r["svg_path"]
    f = c.get(f"/answer/{a}/diagram.svg")
    assert f.headers["content-type"].startswith("image/svg+xml") and ">12<" in f.text
    # verbatim words are untouched
    assert c.get(f"/answer/{a}").json()["verbatim_text"] == "triangle ABC, right angle at B, AB five, BC twelve"


def test_api_invalid_is_clear_message(c):
    a = answer(c, "draw a cat")
    r = c.post(f"/answer/{a}/diagram")
    assert r.status_code == 422 and "cannot draw" in r.json()["detail"]
    assert c.post(f"/answer/{a}/diagram/confirm", data={"reply": "haan"}).status_code == 422
    assert c.post("/answer/999/diagram").status_code == 404


def test_main_screen_has_diagram_section(c):
    assert 'id="diagram"' in c.get("/").text
