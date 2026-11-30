"""Tolerant multilingual commands, confirm words, localized prompts, diagram from voice."""
import pytest
from fastapi.testclient import TestClient

from app import nlu
from app.main import app
from app.i18n import S, t
from tests.test_capture import _n, c, start_exam  # noqa: F401  (c is a fixture)

OPEN1 = {"intent": "open_number", "n": 1}


def kind(k, nth=1):
    return {"intent": "open_kind", "kind": k, "nth": nth}


@pytest.mark.parametrize("text,want", [
    # open Q1
    ("first question", OPEN1), ("question one", OPEN1), ("start", OPEN1), ("begin", OPEN1),
    ("pehla sawal", OPEN1), ("pehla prashna", OPEN1), ("please start the exam", OPEN1),
    ("पहला सवाल", OPEN1), ("पहिला प्रश्न", OPEN1), ("प्रश्न एक", OPEN1), ("shuru karo", OPEN1),
    # open by number, with fillers, number words in each language
    ("question 3", {"intent": "open_number", "n": 3}), ("question three", {"intent": "open_number", "n": 3}),
    ("teen number", {"intent": "open_number", "n": 3}), ("go to 3", {"intent": "open_number", "n": 3}),
    ("can you please go to question five", {"intent": "open_number", "n": 5}),
    ("prashn don", {"intent": "open_number", "n": 2}), ("प्रश्न तीन", {"intent": "open_number", "n": 3}),
    ("प्रश्न दोन", {"intent": "open_number", "n": 2}), ("सवाल चार", {"intent": "open_number", "n": 4}),
    ("question saat", {"intent": "open_number", "n": 7}), ("chalo question 6", {"intent": "open_number", "n": 6}),
    ("ಪ್ರಶ್ನೆ ಮೂರು", {"intent": "open_number", "n": 3}), ("கேள்வி மூன்று", {"intent": "open_number", "n": 3}),
    ("ప్రశ్న మూడు", {"intent": "open_number", "n": 3}),
    # open by type
    ("first MCQ", kind("mcq")), ("MCQ one", kind("mcq")), ("first multiple choice", kind("mcq")),
    ("multiple choice question", kind("mcq")), ("MCQ two", kind("mcq", 2)),
    ("theory question", kind("theory")), ("first theory", kind("theory")),
    ("numerical", kind("math")), ("math question", kind("math")), ("ganit", kind("math")),
    ("diagram question", kind("diagram")), ("गणित का सवाल", kind("math")),
    ("bahupryayi", kind("mcq")), ("सैद्धांतिक प्रश्न", kind("theory")), ("sidhantik", kind("theory")),
    ("बहुपर्यायी प्रश्न", kind("mcq")), ("पहला बहुविकल्पीय", kind("mcq")), ("चित्र प्रश्न", kind("diagram")),
    # next / previous / repeat / submit / skip / read
    ("next", {"intent": "next"}), ("agla", {"intent": "next"}), ("next question please", {"intent": "next"}),
    ("agla sawal kya hai bhai", {"intent": "next"}), ("पुढे", {"intent": "next"}), ("पुढील प्रश्न", {"intent": "next"}),
    ("अगला", {"intent": "next"}), ("ಮುಂದೆ", {"intent": "next"}), ("அடுத்து", {"intent": "next"}),
    ("previous", {"intent": "prev"}), ("go back", {"intent": "prev"}), ("pichla sawal", {"intent": "prev"}),
    ("मागे", {"intent": "prev"}), ("पिछला", {"intent": "prev"}),
    ("repeat the question", {"intent": "repeat"}), ("dohrao", {"intent": "repeat"}),
    ("phir se", {"intent": "repeat"}), ("पुन्हा", {"intent": "repeat"}), ("दोहराओ", {"intent": "repeat"}),
    ("submit", {"intent": "submit"}), ("jama karo", {"intent": "submit"}), ("जमा करा", {"intent": "submit"}),
    ("submit karo", {"intent": "submit"}), ("సమర్పించు", {"intent": "submit"}),
    ("skip", {"intent": "skip"}), ("chhod do", {"intent": "skip"}), ("सोडा", {"intent": "skip"}),
    ("read my answer", {"intent": "read_answer"}), ("jawab suno", {"intent": "read_answer"}),
    # forgiving: misrecognised spellings still resolve
    ("nexxt question", {"intent": "next"}), ("previus question", {"intent": "prev"}),
    ("sumbit", {"intent": "submit"}), ("thyory question", kind("theory")),
])
def test_commands_resolve(text, want):
    assert nlu.parse(text) == want


@pytest.mark.parametrize("text", [
    "the next planet is jupiter", "x square plus two x equals zero", "the answer is next",
    "light travels faster than sound because", "three", "teen", "option b", "haan", "nahi",
    "water is a compound of hydrogen and oxygen", "", "I think question two was about force",
])
def test_answers_are_not_commands(text):
    assert nlu.parse(text) is None


def test_ambiguous_asks_instead_of_guessing():
    assert nlu.parse("question")["intent"] == "clarify"
    assert nlu.parse("first")["intent"] == "clarify"
    assert nlu.parse("first", mcq=True) is None  # inside an MCQ "first" is option A
    assert nlu.parse("go to")["intent"] == "clarify"


def test_strict_mode_keeps_dictation_safe():
    assert nlu.parse("next", strict=True) == {"intent": "next"}
    assert nlu.parse("next point", strict=True) is None
    assert nlu.parse("question three please thanks a lot", strict=True) is None


@pytest.mark.parametrize("text,want", [
    ("yes", "yes"), ("yeah", "yes"), ("OK", "yes"), ("okay", "yes"), ("correct", "yes"),
    ("haan", "yes"), ("ha", "yes"), ("sahi", "yes"), ("theek hai", "yes"), ("ho", "yes"),
    ("hoy", "yes"), ("barobar", "yes"), ("sari", None), ("होय", "yes"), ("बरोबर", "yes"),
    ("हाँ", "yes"), ("ಹೌದು", "yes"), ("ஆம்", "yes"), ("అవును", "yes"),
    ("no", "no"), ("nope", "no"), ("wrong", "no"), ("nahi", "no"), ("na", "no"), ("galat", "no"),
    ("nako", "no"), ("chukeeche", "no"), ("नाही", "no"), ("नको", "no"), ("नहीं", "no"),
    ("இல்லை", "no"), ("కాదు", "no"), ("ಇಲ್ಲ", "no"),
    ("theek nahi", "no"), ("sahi nahi", "no"), ("barobar nahi", "no"), ("maybe", None),
])
def test_confirm_words_any_language(text, want):
    assert nlu.confirm_kind(text) == want


def test_every_language_has_core_prompts():
    for lang in S:
        for key in ("yes_no", "confirmed", "redo", "not_heard", "d_check", "submitted"):
            assert t(lang, key)
    assert t("en", "yes_no").startswith("Shall I keep it?")
    assert "हाँ" in t("hi", "yes_no") and "होय" in t("mr", "yes_no")


# ---- through the API ----

def start(c, **kw):  # noqa: F811
    return start_exam(c).json() if not kw else c.post(
        "/exam/start", data={"candidate_id": f"vx-{id(c)}-{len(c.cookies)}-{next(_n)}", **kw}).json()


def say(c, sid, text, **kw):  # noqa: F811
    return c.post(f"/exam/{sid}/say", data={"text": text, **kw}).json()


def test_prompts_follow_language_and_confirm_works_in_any(c):  # noqa: F811
    sid = start(c, lang="mr")["state"]["session_id"]
    assert "प्रश्न 1" in start(TestClient(app), lang="hi")["speak"]  # another candidate, own cookie jar
    say(c, sid, "तिसरा प्रश्न", lang="mr")
    r = say(c, sid, "some answer words", lang="mr")
    assert "होय" in r["speak"]
    r = say(c, sid, "yes", lang="mr")  # English confirm while the UI is Marathi
    assert r["intent"] == "confirm" and r["state"]["answer"]["confirmed"] is True
    r = say(c, sid, "something else", lang="hi")
    assert say(c, sid, "नहीं", lang="hi")["intent"] == "redo"
    assert "हाँ" in r["speak"]


def test_natural_navigation_over_api(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    r = say(c, sid, "multiple choice question")
    assert r["intent"] == "goto" and r["state"]["question"]["type"] == "mcq" and r["state"]["current"] == 4
    assert say(c, sid, "teen number")["state"]["current"] == 2
    assert say(c, sid, "go to question seven")["state"]["question"]["type"] == "diagram"
    assert say(c, sid, "numerical")["state"]["question"]["type"] == "math"
    r = say(c, sid, "question 99")
    assert r["intent"] == "goto_miss" and "99" in r["speak"]
    r = say(c, sid, "question")
    assert r["intent"] == "clarify" and r["state"]["answer"] is None


def test_navigation_phrase_never_stored_as_answer(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    for phrase in ("first question", "pehla sawal", "theory question", "agla sawal kya hai bhai"):
        r = say(c, sid, phrase)
        assert r["state"]["answer"] is None, phrase


def test_choose_mode_opens_but_never_answers(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    r = say(c, sid, "banana smoothie", choose=1)
    assert r["intent"] == "unknown" and r["state"]["answer"] is None
    assert say(c, sid, "agla", choose=1)["state"]["current"] == 0  # opens Q1, not Q2
    assert say(c, sid, "first MCQ", choose=1)["state"]["current"] == 4


# ---- diagram questions by voice ----

def to_diagram(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    assert say(c, sid, "diagram question")["state"]["question"]["type"] == "diagram"
    return sid


def test_diagram_voice_describe_correct_confirm(c, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DIAGRAM_DIR", str(tmp_path))
    sid = to_diagram(c)
    r = say(c, sid, "series circuit battery six volt switch closed bulb")
    assert r["intent"] == "diagram" and "Is this correct" in r["speak"] and "yes" in r["speak"]
    aid = r["state"]["pending_answer_id"]
    p = c.get(f"/exam/{sid}/paper").json()["questions"][6]["answer"]
    assert p["diagram_url"] == f"/answer/{aid}/diagram/preview.svg" and p["diagram_saved"] is False
    prev = c.get(p["diagram_url"])
    assert prev.status_code == 200 and "Bulb" in prev.text and "Resistor" not in prev.text
    r = say(c, sid, "add a resistor ten ohm")  # spoken correction on top of the description
    assert r["intent"] == "diagram" and "resistor" in r["speak"].lower()
    assert "Resistor" in c.get(f"/answer/{aid}/diagram/preview.svg").text
    r = say(c, sid, "yes")
    assert r["intent"] == "confirm" and r["state"]["answer"]["confirmed"] is True
    final = c.get(f"/answer/{aid}/diagram.svg")
    assert final.status_code == 200 and "Resistor 10" in final.text
    p = c.get(f"/exam/{sid}/paper").json()["questions"][6]["answer"]
    assert p["diagram_saved"] is True and p["diagram_url"] == f"/answer/{aid}/diagram.svg"


def test_diagram_voice_bar_graph_change_and_redo(c, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DIAGRAM_DIR", str(tmp_path))
    sid = to_diagram(c)
    r = say(c, sid, "bar graph Monday ten Tuesday twenty")
    aid = r["state"]["pending_answer_id"]
    r = say(c, sid, "Tuesday thirty")  # last value wins
    assert "30" in r["speak"] and "20" not in r["speak"]
    assert say(c, sid, "no")["intent"] == "redo"
    r = say(c, sid, "triangle ABC, AB five cm, BC six cm")
    assert r["intent"] == "diagram" and r["state"]["pending_answer_id"] != aid
    r = say(c, sid, "circle with radius four")  # a whole new description replaces it
    assert r["intent"] in ("diagram", "diagram_error")


def test_diagram_unsupported_is_spoken_not_a_crash(c):  # noqa: F811
    sid = to_diagram(c)
    r = say(c, sid, "a picture of my dog")
    assert r["intent"] == "diagram_error" and "cannot draw" in r["speak"]
    assert "differently" in r["speak"] and r["state"]["pending_answer_id"] is None
    r = say(c, sid, "series circuit with just a bulb")  # missing battery
    assert r["intent"] == "diagram_error" and "battery" in r["speak"]
    r = say(c, sid, "series circuit battery six volt bulb")
    r = say(c, sid, "make it parallel")  # change that cannot be applied: keeps the diagram
    assert r["intent"] == "diagram_error" and r["state"]["pending_answer_id"] is not None


def test_diagram_confirm_in_other_language(c, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DIAGRAM_DIR", str(tmp_path))
    sid = to_diagram(c)
    say(c, sid, "series circuit battery six volt bulb", lang="hi")
    r = say(c, sid, "होय", lang="mr")
    assert r["intent"] == "confirm" and "आकृती" in r["speak"]
