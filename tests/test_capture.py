import io
import itertools
import wave

import pytest
from fastapi.testclient import TestClient

from app import capture
from app.main import app


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_URL", f"sqlite:///{tmp_path / 't.db'}")
    monkeypatch.setenv("AUDIO_DIR", str(tmp_path / "audio"))
    capture.reset_engine()
    yield TestClient(app)
    capture.reset_engine()


_n = itertools.count(1)


def start_exam(c, candidate=None):
    """Start an exam as a new candidate; the cookie jar then carries the credentials."""
    return c.post("/exam/start", data={"candidate_id": candidate or f"cand-{next(_n)}"})


def qid(c):
    """A question in the caller's session (starting one if the client has none)."""
    if "exam_token" not in c.cookies:
        start_exam(c)
    return c.post("/question", json={"prompt_text": "Q1"}).json()["id"]


def wav():
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b"\x01\x00" * 1600)
    return b.getvalue()


RAW = "  umm, the the answer is  Two plus two equals FOUR  i think..  अं हाँ\n\tok "


def test_verbatim_byte_identical(c):
    q = qid(c)
    aid = c.post("/answer", data={"question_id": q, "transcript": RAW}).json()["id"]
    got = c.get(f"/answer/{aid}").json()["verbatim_text"]
    assert got.encode("utf-8") == RAW.encode("utf-8")


def test_wav_saved_with_sha(c):
    import hashlib
    q, data = qid(c), wav()
    a = c.post("/answer", data={"question_id": q, "transcript": RAW},
               files={"audio": ("a.wav", data, "audio/wav")}).json()
    assert a["audio_sha256"] == hashlib.sha256(data).hexdigest()
    with open(a["raw_audio_path"], "rb") as f:
        assert f.read() == data
    assert a["verbatim_text"] == RAW


@pytest.mark.parametrize("word", ["haan", "ha", "Theek hai", "yes", "OK.", "हाँ", "ठीक है"])
def test_confirm_yes(c, word):
    aid = c.post("/answer", data={"question_id": qid(c), "transcript": "x"}).json()["id"]
    r = c.post(f"/answer/{aid}/confirm", data={"reply": word}).json()
    assert r["confirmed"] is True and r["redo"] is False
    assert c.get(f"/answer/{aid}").json()["confirmed"] is True


@pytest.mark.parametrize("word", ["theek hai na", "haan theek hai", "Theek hai na?"])
def test_confirm_yes_phrase_beats_trailing_na(c, word):
    aid = c.post("/answer", data={"question_id": qid(c), "transcript": "x"}).json()["id"]
    r = c.post(f"/answer/{aid}/confirm", data={"reply": word}).json()
    assert r["confirmed"] is True and r["redo"] is False


@pytest.mark.parametrize("word", ["nahi", "na", "galat", "badlo", "No", "repeat", "नहीं", "theek nahi"])
def test_confirm_no(c, word):
    aid = c.post("/answer", data={"question_id": qid(c), "transcript": "x"}).json()["id"]
    r = c.post(f"/answer/{aid}/confirm", data={"reply": word}).json()
    assert r["confirmed"] is False and r["redo"] is True
    assert c.get(f"/answer/{aid}").json()["confirmed"] is False


def test_confirm_unknown_stays_unconfirmed(c):
    aid = c.post("/answer", data={"question_id": qid(c), "transcript": "x"}).json()["id"]
    r = c.post(f"/answer/{aid}/confirm", data={"reply": "banana"}).json()
    assert r == {"answer_id": aid, "confirmed": False, "redo": False, "understood": False}


def test_redo_new_row_keeps_old(c):
    q = qid(c)
    a1 = c.post("/answer", data={"question_id": q, "transcript": "first try"}).json()["id"]
    c.post(f"/answer/{a1}/confirm", data={"reply": "nahi"})
    a2 = c.post("/answer", data={"question_id": q, "transcript": "second try"}).json()["id"]
    assert a2 != a1
    rows = c.get(f"/question/{q}/answers").json()
    assert [(r["id"], r["verbatim_text"]) for r in rows] == [(a1, "first try"), (a2, "second try")]
    assert c.get(f"/answer/{a1}").json()["verbatim_text"] == "first try"


def test_answer_needs_input(c):
    assert c.post("/answer", data={"question_id": qid(c)}).status_code == 400
    assert c.post("/answer", data={"question_id": 999, "transcript": "x"}).status_code == 404
