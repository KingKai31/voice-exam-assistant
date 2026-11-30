import json

import pytest

from app.flow import INTENTS, PAPER, intent_of
from app.mathparse import extract_math
from tests.test_capture import c, start_exam  # noqa: F401  (c is a fixture)


def start(c):  # noqa: F811
    return start_exam(c).json()


def say(c, sid, text):  # noqa: F811
    return c.post(f"/exam/{sid}/say", data={"text": text})


def test_sample_paper_is_synthetic():
    p = json.loads(PAPER.read_text(encoding="utf-8"))
    assert p["synthetic"] is True and len(p["questions"]) == 7
    assert {q["type"] for q in p["questions"]} == {"text", "math", "chemistry", "short", "mcq", "diagram"}
    assert "x square plus two x equals zero" in p["questions"][1]["prompt_text"]


@pytest.mark.parametrize("text,intent", [
    ("agla", "next"), ("Next.", "next"), ("next question", "next"), ("अगला", "next"),
    ("pichla", "prev"), ("Previous", "prev"), ("पिछला", "prev"),
    ("dohrao", "repeat"), ("repeat question", "repeat"), ("दोहराओ", "repeat"),
    ("jawaab suno", "read_answer"), ("Read my answer!", "read_answer"),
    ("jama karo", "submit"), ("Submit", "submit"), ("जमा करो", "submit"),
    ("x square plus two x", None), ("haan", None), ("nahi", None), ("", None),
    ("the next planet is jupiter", None), ("agla sawal kya hai bhai", None),
])
def test_intent_map(text, intent):
    assert intent_of(text) == intent


def test_intents_have_hinglish_and_english():
    assert set(INTENTS) == {"next", "prev", "repeat", "read_answer", "submit"}


def test_start_reads_first_question(c):  # noqa: F811
    r = start(c)
    assert r["state"]["current"] == 0 and r["state"]["total"] == 7
    assert "Question 1 of 7" in r["speak"]
    assert r["state"]["locked"] is False


def test_next_prev_bounds(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    assert say(c, sid, "pichla").json()["speak"] == "This is the first question."
    for i in (1, 2, 3, 4, 5, 6):
        r = say(c, sid, "agla").json()
        assert r["state"]["current"] == i and f"Question {i + 1} of 7" in r["speak"]
    r = say(c, sid, "next").json()
    assert r["state"]["current"] == 6 and "last question" in r["speak"]
    assert say(c, sid, "previous").json()["state"]["current"] == 5
    r = say(c, sid, "dohrao").json()
    assert "Question 6 of 7" in r["speak"] and r["state"]["current"] == 5


def test_answer_parse_readback_confirm(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    say(c, sid, "agla")
    raw = "  answer x square plus two x hai  "
    r = say(c, sid, raw).json()
    assert r["intent"] == "answer"
    a = r["state"]["answer"]
    assert a["verbatim_text"] == raw  # verbatim untouched
    assert a["parsed_notation"] == "x^2 + 2x"
    assert "x squared plus 2 x" in r["speak"] and "Shall I keep it" in r["speak"]
    assert r["state"]["pending_answer_id"] == a["id"]
    assert say(c, sid, "hmm wait").json()["intent"] is None  # not understood
    r = say(c, sid, "haan theek hai").json()
    assert r["intent"] == "confirm" and r["state"]["answer"]["confirmed"] is True
    assert r["state"]["pending_answer_id"] is None
    r = say(c, sid, "jawaab suno").json()
    assert raw in r["speak"] and "confirmed" in r["speak"]


def test_redo_creates_new_answer(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    first = say(c, sid, "sound is slow").json()["state"]["answer"]["id"]
    assert say(c, sid, "nahi").json()["intent"] == "redo"
    r = say(c, sid, "light is faster than sound").json()
    assert r["state"]["answer"]["id"] != first
    assert c.get(f"/answer/{first}").json()["verbatim_text"] == "sound is slow"


def test_review_then_submit_locks(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    say(c, sid, "light travels faster"); say(c, sid, "haan")
    say(c, sid, "agla"); say(c, sid, "x square plus two x")  # left unconfirmed
    r = say(c, sid, "jama karo").json()
    st = r["state"]
    assert st["reviewing"] is True and st["locked"] is False
    assert [q["status"] for q in st["review"]] == ["confirmed", "unconfirmed",
                                                  "unconfirmed", "unconfirmed", "unconfirmed", "unconfirmed", "unconfirmed"]
    assert "Question 1: confirmed" in r["speak"] and "again" in r["speak"]
    r = say(c, sid, "submit").json()
    assert r["state"]["locked"] is True and "Well done" in r["speak"]
    assert c.get(f"/exam/{sid}").json()["locked"] is True


def test_no_edits_after_lock(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    a = say(c, sid, "light is faster").json()["state"]["answer"]
    say(c, sid, "jama karo"); say(c, sid, "jama karo")
    assert say(c, sid, "a new answer").status_code == 409
    assert say(c, sid, "haan").status_code == 409
    qid = a["question_id"]
    assert c.post("/answer", data={"question_id": qid, "transcript": "x"}).status_code == 409
    assert c.post(f"/answer/{a['id']}/confirm", data={"reply": "haan"}).status_code == 409
    assert c.post(f"/answer/{a['id']}/parse").status_code == 409
    assert c.get(f"/answer/{a['id']}").json()["confirmed"] is False
    # Read-only commands still work after lock.
    assert say(c, sid, "agla").json()["state"]["current"] == 1
    assert "already submitted" in say(c, sid, "submit").json()["speak"]


def test_navigation_leaves_review(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    say(c, sid, "jama karo")
    r = say(c, sid, "agla").json()
    assert r["state"]["reviewing"] is False and r["state"]["locked"] is False


def test_unknown_session(c):  # noqa: F811
    assert c.get("/exam/999").status_code == 401
    assert say(c, 999, "agla").status_code == 401


@pytest.mark.parametrize("spoken,notation", [
    ("answer x square plus two x hai", "x^2 + 2x"),
    ("mera jawaab x square plus two x equals zero hai", "x^2 + 2x = 0"),
    ("the answer is x equals zero", "x = 0"),
    ("water ka formula H two O hai", "H2O"),
    ("so it becomes do by teen", "2/3"),
    ("x square plus do x", "x^2 + 2x"),  # pure math still works
])
def test_extract_math_in_sentence(spoken, notation):
    assert extract_math(spoken)["notation"] == notation


@pytest.mark.parametrize("spoken", ["the answer is photosynthesis", "it is a gas",
                                    "I do not know", "main do baar sochta hoon",
                                    "jupiter", "", "kuch bhi"])
def test_extract_math_ignores_prose(spoken):
    assert extract_math(spoken) is None
