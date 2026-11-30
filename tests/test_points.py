import json

import pytest

from app.points import apply, spoken, starts_dictation
from tests.test_capture import c  # noqa: F401  (fixture)
from tests.test_flow import say, start  # noqa: F401


@pytest.mark.parametrize("text", ["point one", "Point 1 water", "pehla point", "point ek x",
                                  "first point is this"])
def test_starts(text):
    assert starts_dictation(text)


@pytest.mark.parametrize("text", ["photosynthesis makes food", "the point one made is", "next point",
                                  "end answer", ""])
def test_not_starts(text):
    assert not starts_dictation(text)


def test_apply_english_and_hinglish():
    pts, ended = apply([], "point one Water is wet point two Fire  is hot, end answer")
    assert pts == ["Water is wet", "Fire  is hot,"] and ended
    pts, ended = apply([], "pehla point paani geela hai agla point aag garam hai")
    assert pts == ["paani geela hai", "aag garam hai"] and not ended
    pts, ended = apply(pts, "aur dhuan bhi jawaab khatam")
    assert pts == ["paani geela hai", "aag garam hai aur dhuan bhi"] and ended


def test_flow_points_verbatim_and_readback(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    r = say(c, sid, "point one Plants make FOOD").json()
    assert r["intent"] == "dictating" and r["state"]["pending_answer_id"] is None
    say(c, sid, "using sunlight")
    r = say(c, sid, "agla point oxygen is released").json()
    assert r["intent"] == "dictating"
    r = say(c, sid, "end answer").json()
    assert r["intent"] == "answer"
    assert r["speak"].startswith("Here's your full answer, exactly as I heard it. Point one: Plants make FOOD using sunlight. "
                                 "Point two: oxygen is released.")
    assert "yes" in r["speak"]
    a = r["state"]["answer"]
    assert json.loads(a["points_json"]) == ["Plants make FOOD using sunlight", "oxygen is released"]
    assert a["verbatim_text"] == ("point one Plants make FOOD using sunlight "
                                  "agla point oxygen is released end answer")
    assert say(c, sid, "haan").json()["state"]["answer"]["confirmed"] is True
    assert "Point two" in say(c, sid, "jawaab suno").json()["speak"]


def test_flow_single_utterance_and_redo_keeps_old(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    r = say(c, sid, "pehla point ek agla point do jawaab khatam").json()
    assert r["speak"].startswith("Here's your full answer, exactly as I heard it. Point one: ek. Point two: do.")
    first = r["state"]["answer"]["id"]
    assert say(c, sid, "nahi").json()["intent"] == "redo"
    r = say(c, sid, "point one naya jawaab end answer").json()
    assert r["state"]["answer"]["id"] != first
    old = c.get(f"/answer/{first}").json()
    assert json.loads(old["points_json"]) == ["ek", "do"]


def test_plain_answer_unaffected(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    r = say(c, sid, "Photosynthesis makes food").json()
    a = r["state"]["answer"]
    assert r["intent"] == "answer" and a["points_json"] is None
    assert a["verbatim_text"] == "Photosynthesis makes food"
    assert r["speak"].startswith("Here's your full answer, exactly as I heard it. Photosynthesis makes food.")


def test_command_abandons_dictation(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    say(c, sid, "point one half")
    r = say(c, sid, "agla").json()
    assert r["intent"] == "next" and r["state"]["current"] == 1
