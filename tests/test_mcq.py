import pytest

from app.mcq import choose, is_skip
from tests.test_capture import c  # noqa: F401  (fixture)
from tests.test_flow import say, start  # noqa: F401

OPTS = [{"id": x, "text": x} for x in "ABCD"]


@pytest.mark.parametrize("text,oid", [
    ("option b", "B"), ("b", "B"), ("Option B.", "B"), ("dusra", "B"), ("second", "B"),
    ("vikalp do", "B"), ("option a", "A"), ("pehla", "A"), ("vikalp teen", "C"),
    ("third", "C"), ("option d", "D"), ("चौथा", "D"), ("विकल्प दो", "B"),
])
def test_choose_maps(text, oid):
    assert choose(text.lower().replace(".", ""), OPTS) == oid


@pytest.mark.parametrize("text", ["", "banana", "option e", "option b ya c", "option", "maybe"])
def test_choose_unknown(text):
    assert choose(text, OPTS) is None


def test_is_skip():
    for t in ["skip", "chhod do", "aage", "i don t know", "i dont know"]:
        assert is_skip(t)
    assert not is_skip("option b")


def to_mcq(c, sid):  # noqa: F811
    for _ in range(4):
        say(c, sid, "agla")
    return say(c, sid, "dohrao").json()


def test_mcq_reads_options_and_confirms(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    r = to_mcq(c, sid)
    assert "Option A: Oxygen." in r["speak"] and "Option B: Carbon dioxide." in r["speak"]
    assert r["state"]["question"]["type"] == "mcq"
    r = say(c, sid, "vikalp do").json()
    assert r["speak"].startswith("You chose option B") and "confirm to lock" in r["speak"]
    a = r["state"]["answer"]
    assert a["option_id"] == "B" and a["verbatim_text"] == "vikalp do"
    r = say(c, sid, "haan").json()
    assert r["intent"] == "confirm" and r["state"]["answer"]["confirmed"] is True
    assert "option B" in say(c, sid, "jawaab suno").json()["speak"]


def test_mcq_nahi_redo(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    to_mcq(c, sid)
    say(c, sid, "option a")
    assert say(c, sid, "nahi").json()["intent"] == "redo"
    r = say(c, sid, "C").json()
    assert r["state"]["answer"]["option_id"] == "C"


def test_mcq_unknown_reasks_no_answer(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    to_mcq(c, sid)
    for t in ["banana", "option b ya c", "option e"]:
        r = say(c, sid, t).json()
        assert r["intent"] == "reask" and r["state"]["answer"] is None
        assert r["state"]["pending_answer_id"] is None


@pytest.mark.parametrize("phrase", ["skip", "chhod do", "aage", "I don't know"])
def test_mcq_skip(c, phrase):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    to_mcq(c, sid)
    r = say(c, sid, phrase).json()
    assert r["intent"] == "skip" and r["state"]["current"] == 5
    assert "Question 6 of 6" in r["speak"]
    rev = say(c, sid, "jama karo").json()["state"]["review"]
    assert rev[4] == {"number": 5, "answered": False, "status": "skipped"}


def test_text_answers_unaffected(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    r = say(c, sid, "I don't know").json()  # text question: stored verbatim, not skipped
    assert r["intent"] == "answer" and r["state"]["answer"]["verbatim_text"] == "I don't know"
