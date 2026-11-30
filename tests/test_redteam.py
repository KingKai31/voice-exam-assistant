import pytest
from fastapi.testclient import TestClient

from app import capture
from app.diagram import DiagramError, parse_description
from app.main import app
from tests.test_capture import qid, start_exam, wav  # noqa: F401
from tests.test_capture import c as _c  # noqa: F401

GARBAGE = ["", "   ", "\x00", "x" * 50_000, "x plus " * 3000, "(" * 2000 + "x" + ")" * 2000,
           "'; DROP TABLE answer;--", "__import__('os').system('id')",
           "<script>alert(1)</script>", "{{7*7}} ${7*7}", "‮😀 अगला",
           "triangle " + "AB five, " * 2000, "bar graph: " + "Monday ten, " * 2000,
           "circuit " + "resistor " * 3000, "circle radius " + "9" * 3000,
           "bar graph: A 1e999, B -5", "angle A " + "9" * 400]


@pytest.fixture
def c(_c):
    return TestClient(app, raise_server_exceptions=False)


def test_garbage_never_crashes_any_endpoint(c):
    q = qid(c)
    sid = start_exam(c).json()["state"]["session_id"]
    for t in GARBAGE:
        assert c.post(f"/exam/{sid}/say", data={"text": t}).status_code < 500
        assert c.post("/intake", data={"transcript": t}).status_code < 500
        r = c.post("/answer", data={"question_id": q, "transcript": t})
        assert r.status_code < 500
        if r.status_code == 200:
            i = r.json()["id"]
            for url, data in [(f"/answer/{i}/parse", {}), (f"/answer/{i}/diagram", {}),
                              (f"/answer/{i}/diagram/confirm", {"reply": "haan"}),
                              (f"/answer/{i}/confirm", {"reply": t})]:
                assert c.post(url, data=data).status_code < 500, (url, t[:30])


def test_huge_ids_are_clean_errors(c):
    start_exam(c)
    for u in ["/answer/99999999999999999999", "/exam/99999999999999999999",
              "/question/99999999999999999999/answers"]:
        assert c.get(u).status_code in (401, 403, 404, 422)
    assert c.post("/question", json={"prompt_text": "x", "number": 10**30}).status_code == 422
    assert c.post("/answer", data={"question_id": 10**30, "transcript": "x"}).status_code == 404


def test_overlong_and_blank_rejected_with_message(c):
    q = qid(c)
    r = c.post("/answer", data={"question_id": q, "transcript": "x" * 10_001})
    assert r.status_code == 413 and "too long" in r.json()["detail"]
    assert c.post("/answer", data={"question_id": q, "transcript": "   "}).status_code == 400
    sid = start_exam(c).json()["state"]["session_id"]
    r = c.post(f"/exam/{sid}/say", data={"text": "   "}).json()
    assert "didn't catch" in r["speak"] and r["state"]["answer"] is None


def test_input_is_data_only(c, tmp_path):
    q = qid(c)
    bad = "__import__('os').system('touch " + str(tmp_path / "pwned") + "')"
    a = c.post("/answer", data={"question_id": q, "transcript": bad}).json()
    assert c.post(f"/answer/{a['id']}/parse").status_code == 200
    assert c.post(f"/answer/{a['id']}/diagram").status_code == 422
    assert not (tmp_path / "pwned").exists()
    assert c.get(f"/answer/{a['id']}").json()["verbatim_text"] == bad


def test_diagram_svg_escapes_markup():
    from app.diagram import render_svg
    svg = render_svg(parse_description('bar graph: <script>alert ten, "x"&y twenty'))
    assert "<script>" not in svg


def test_command_word_inside_sentence_is_an_answer(c):
    sid = start_exam(c).json()["state"]["session_id"]
    r = c.post(f"/exam/{sid}/say", data={"text": "the answer is next"}).json()
    assert r["intent"] == "answer" and r["state"]["answer"]["verbatim_text"] == "the answer is next"


def test_single_letter_hinglish_labels():
    s = parse_description("bar graph: A ek, B do, C teen, D char")
    assert [(i["label"], i["text"]) for i in s["items"]] == [("A", "1"), ("B", "2"), ("C", "3"), ("D", "4")]
    with pytest.raises(DiagramError):  # "a value ten" is still a missing label
        parse_description("bar graph with a value ten")


def test_n_resistors():
    s = parse_description("series circuit battery six volt, two resistors")
    assert [p["kind"] for p in s["components"]] == ["battery", "resistor", "resistor"]
    with pytest.raises(DiagramError):
        parse_description("circuit battery 99999999999 resistors")


def test_db_parent_dir_created(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_URL", f"sqlite:///{tmp_path}/new/sub/e.db")
    capture.reset_engine()
    capture.engine()
    assert (tmp_path / "new" / "sub" / "e.db").exists()
    capture.reset_engine()
