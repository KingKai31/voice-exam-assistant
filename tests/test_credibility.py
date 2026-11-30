import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import llm, nlu, timer, wispr
from app.main import app
from tests.test_capture import c, start_exam, wav  # noqa: F401  (c is a fixture)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def begin(c, cand=None):  # noqa: F811
    r = start_exam(c, cand).json()
    return r["token"], r


def say(c, tok, text, **kw):  # noqa: F811
    return c.post(f"/exam/{tok}/say", data={"text": text, **kw.pop("data", {})}, **kw)


# ---------- security: UUID token, IDOR ----------

def test_token_is_uuid4_and_state_uses_it(c):  # noqa: F811
    tok, r = begin(c)
    assert uuid.UUID(tok).version == 4 and r["state"]["session_id"] == tok
    assert "exam_token" in c.cookies


def test_every_route_rejects_missing_credentials(c):  # noqa: F811
    tok, _ = begin(c)
    q = c.post("/question", json={"prompt_text": "x"}).json()["id"]
    a = c.post("/answer", data={"question_id": q, "transcript": "hello"}).json()["id"]
    anon = TestClient(app)
    reqs = [("get", f"/exam/{tok}"), ("get", f"/exam/{tok}/status"), ("get", f"/exam/{tok}/paper"),
            ("get", f"/exam/{tok}/timer"), ("get", f"/exam/{tok}/trace"), ("get", f"/exam/{tok}/audit"),
            ("get", "/exam/me"), ("post", f"/exam/{tok}/say"), ("post", f"/exam/{tok}/goto"),
            ("post", "/question"), ("post", "/answer"), ("get", f"/answer/{a}"),
            ("get", f"/answer/{a}/audio"), ("get", f"/question/{q}/answers"),
            ("post", f"/answer/{a}/parse"), ("post", f"/answer/{a}/confirm"),
            ("post", f"/answer/{a}/diagram"), ("get", f"/answer/{a}/diagram.svg")]
    body = {"/question": {"json": {"prompt_text": "x"}}, "/answer": {"data": {"question_id": q}},
            f"/exam/{tok}/say": {"data": {"text": "agla"}}, f"/answer/{a}/confirm": {"data": {"reply": "haan"}}}
    for method, url in reqs:
        r = getattr(anon, method)(url, **body.get(url, {}))
        assert r.status_code == 401, (url, r.status_code)


def test_other_candidates_cannot_touch_my_session(c):  # noqa: F811
    tok, _ = begin(c)
    q = c.post("/question", json={"prompt_text": "x"}).json()["id"]
    a = c.post("/answer", data={"question_id": q, "transcript": "mine"}).json()["id"]
    other = TestClient(app)
    tok2 = other.post("/exam/start", data={"candidate_id": "someone-else"}).json()["token"]
    assert tok2 != tok
    # my URL + their credentials: refused; their credentials on my ids: not found
    assert other.get(f"/exam/{tok}/paper").status_code == 403
    assert other.post(f"/exam/{tok}/say", data={"text": "agla"}).status_code == 403
    assert other.get(f"/answer/{a}").status_code == 404
    assert other.get(f"/question/{q}/answers").status_code == 404
    assert other.post("/answer", data={"question_id": q, "transcript": "forged"}).status_code == 404
    assert other.post(f"/answer/{a}/confirm", data={"reply": "haan"}).status_code == 404
    # integer ids and malformed tokens
    assert other.get("/exam/1/paper").status_code == 403
    assert TestClient(app).get("/exam/1/paper", headers=bearer("1")).status_code == 401
    assert TestClient(app).get(f"/exam/{tok}/paper", headers=bearer(str(uuid.uuid4()))).status_code == 401
    # my answer is intact
    assert c.get(f"/answer/{a}").json()["verbatim_text"] == "mine"


def test_bearer_works_without_cookie(c):  # noqa: F811
    tok, _ = begin(c)
    fresh = TestClient(app)
    assert fresh.get(f"/exam/{tok}/paper", headers=bearer(tok)).status_code == 200


def test_question_endpoint_needs_session_and_cannot_target_others(c):  # noqa: F811
    assert TestClient(app).post("/question", json={"prompt_text": "x"}).status_code == 401
    begin(c)
    other = TestClient(app)
    other.post("/exam/start", data={"candidate_id": "b"})
    n = other.get(f"/exam/me").json()["state"]["total"]
    c.post("/question", json={"prompt_text": "extra"})
    assert other.get("/exam/me").json()["state"]["total"] == n  # went to my session only


def test_retake_loophole_closed(c):  # noqa: F811
    tok, _ = begin(c, "Asha K")
    thief = TestClient(app)
    for label in ("Asha K", "  asha   k "):
        assert thief.post("/exam/start", data={"candidate_id": label}).status_code == 409
    assert TestClient(app).post("/exam/start").status_code == 200  # blank id starts a guest session
    # the holder of the token resumes the same session instead
    r = TestClient(app).post("/exam/start", data={"candidate_id": "asha k"}, headers=bearer(tok))
    assert r.status_code == 200 and r.json()["token"] == tok and r.json()["intent"] == "resume"


# ---------- timer ----------

def _shift(monkeypatch, seconds):
    real = timer.clock
    monkeypatch.setattr(timer, "clock", lambda: real() + timedelta(seconds=seconds))


def test_compensatory_time_formula(monkeypatch):
    monkeypatch.delenv("COMPENSATORY_MIN_PER_HOUR", raising=False)
    assert timer.allowed_seconds({"duration_minutes": 60}) == 80 * 60
    assert timer.allowed_seconds({"duration_minutes": 180}) == 240 * 60
    assert timer.allowed_seconds({"duration_minutes": 90, "compensatory": False}) == 90 * 60
    monkeypatch.setenv("COMPENSATORY_MIN_PER_HOUR", "0")
    assert timer.allowed_seconds({"duration_minutes": 60}) == 60 * 60


def test_timer_warnings_then_auto_submit(c, monkeypatch):  # noqa: F811
    monkeypatch.setenv("EXAM_BASE_MINUTES", "90")  # +30 -> 120 min
    tok, r = begin(c)
    t = r["state"]["timer"]
    assert t["allowed_seconds"] == 120 * 60 and t["remaining_seconds"] >= 120 * 60 - 5
    assert c.get(f"/exam/{tok}/timer").json()["warning"] is None
    say(c, tok, "my first answer is here")
    for left_min, warn in [(14, 15), (4, 5), (0.5, 1)]:
        real = datetime.now(timezone.utc)
        monkeypatch.setattr(timer, "clock", lambda m=left_min, real=real: real + timedelta(seconds=(120 - m) * 60))
        v = c.get(f"/exam/{tok}/timer").json()
        assert v["warning"] == warn and f"{warn} minute" in v["speak"]
        assert c.get(f"/exam/{tok}/timer").json()["warning"] is None  # announced once
    real = datetime.now(timezone.utc)
    monkeypatch.setattr(timer, "clock", lambda: real + timedelta(seconds=120 * 60 + 1))
    v = c.get(f"/exam/{tok}/timer").json()
    assert v["locked"] is True and v["auto_submitted"] is True and v["remaining_seconds"] == 0
    st = c.get(f"/exam/{tok}").json()
    assert st["locked"] and st["auto_submitted"]
    assert say(c, tok, "a late answer").status_code == 409
    q = c.post("/question", json={"prompt_text": "late"})
    assert q.status_code == 409
    # answer stored before the deadline is kept
    assert st["answer"]["verbatim_text"] == "my first answer is here"


def test_late_resume_announces_one_warning(c, monkeypatch):  # noqa: F811
    monkeypatch.setenv("EXAM_BASE_MINUTES", "60")  # 80 min
    tok, _ = begin(c)
    real = datetime.now(timezone.utc)
    monkeypatch.setattr(timer, "clock", lambda: real + timedelta(seconds=79.5 * 60))
    assert c.get(f"/exam/{tok}/timer").json()["warning"] == 1
    assert c.get(f"/exam/{tok}/timer").json()["warning"] is None


# ---------- resume ----------

def test_resume_restores_exact_state(c):  # noqa: F811
    tok, _ = begin(c)
    say(c, tok, "agla")
    say(c, tok, "Photosynthesis makes food")
    before = c.get(f"/exam/{tok}").json()
    fresh = TestClient(app)  # a reloaded tab: only sessionStorage's token survives
    r = fresh.get("/exam/me", headers=bearer(tok)).json()
    assert r["intent"] == "resume" and "Welcome back" in r["speak"]
    st = r["state"]
    assert st["current"] == before["current"] == 1 and st["pending_answer_id"] == before["pending_answer_id"]
    assert st["answer"]["verbatim_text"] == "Photosynthesis makes food"
    assert st["timer"]["remaining_seconds"] > 0
    # and the resumed client can continue the exam
    assert say(fresh, tok, "haan", headers=bearer(tok)).json()["state"]["answer"]["confirmed"] is True


def test_resume_after_submit_stays_locked(c):  # noqa: F811
    tok, _ = begin(c)
    say(c, tok, "jama karo"); say(c, tok, "jama karo")
    r = TestClient(app).get("/exam/me", headers=bearer(tok)).json()
    assert r["state"]["locked"] and "already submitted" in r["speak"]


# ---------- whole-answer read-back, three columns, audit ----------

def test_full_readback_confirm_and_three_columns(c):  # noqa: F811
    tok, _ = begin(c)
    audio = wav()
    r = c.post(f"/exam/{tok}/say", data={"text": "  Plants make FOOD ", "engine": "browser"},
               files={"audio": ("u.wav", audio, "audio/wav")}).json()
    assert r["speak"].startswith("Here's your full answer, exactly as I heard it.   Plants make FOOD .")
    assert "confirm" in r["speak"] and "redo" in r["speak"]
    a = r["state"]["answer"]
    assert a["engine"] == "browser" and a["engine_text"] == a["verbatim_text"] == "  Plants make FOOD "
    assert a["audio_sha256"] == hashlib.sha256(audio).hexdigest() and a["final_text"] is None
    assert c.get(f"/answer/{a['id']}/audio").content == audio
    r = say(c, tok, "confirm").json()
    assert r["intent"] == "confirm" and "saved" in r["speak"]
    a = r["state"]["answer"]
    assert a["confirmed"] and a["final_text"] == "  Plants make FOOD " and a["engine_text"] == a["final_text"]
    audit = c.get(f"/exam/{tok}/audit").json()
    assert audit["candidate_id"].startswith("cand-")
    row = audit["answers"][0]
    assert row["audio_sha256"] and row["engine"] == "browser" and row["final_text"]
    assert audit["accepted_first_time"]["accepted"] == 1 and audit["accepted_first_time"]["pct"] == 100.0


def test_redo_counts_as_not_first_time(c):  # noqa: F811
    tok, _ = begin(c)
    say(c, tok, "first try"); say(c, tok, "redo")
    say(c, tok, "second try"); say(c, tok, "confirm")
    ft = c.get(f"/exam/{tok}/audit").json()["accepted_first_time"]
    assert ft["confirmed_questions"] == 1 and ft["accepted"] == 0


def test_bad_audio_is_clean_400(c):  # noqa: F811
    tok, _ = begin(c)
    r = c.post(f"/exam/{tok}/say", data={"text": "x"}, files={"audio": ("u.wav", b"not wav", "audio/wav")})
    assert r.status_code == 400


# ---------- Wispr (mocked network) ----------

class FakeWS:
    def __init__(self, reply):
        self.sent, self.reply, self.closed = [], reply, False

    async def send(self, m):
        self.sent.append(json.loads(m))

    async def recv(self):
        return json.dumps(self.reply)

    async def close(self):
        self.closed = True


@pytest.fixture
def fake_wispr(monkeypatch):
    monkeypatch.setenv("WISPR_API_KEY", "test-key-not-real")
    ws = FakeWS({"status": "text", "final": True,
                 "body": {"text": "option B", "detected_language": "en"}})

    async def conn(token):
        ws.token = token
        return ws
    monkeypatch.setattr(wispr, "_connect", conn)
    return ws


def test_config_keyless_and_keyed(c, monkeypatch):  # noqa: F811
    monkeypatch.delenv("WISPR_API_KEY", raising=False)
    cfg = c.get("/config").json()
    assert cfg["engine"] == "browser" and cfg["wispr_key_set"] is False
    monkeypatch.setenv("WISPR_API_KEY", "secret-value-123")
    r = c.get("/config")
    assert r.json()["engine"] == "wispr" and "secret-value-123" not in r.text


def test_wispr_transcription_path(c, fake_wispr):  # noqa: F811
    tok, _ = begin(c)
    say(c, tok, "agla")  # to question 2
    c.post(f"/exam/{tok}/goto", data={"number": 5})  # the photosynthesis MCQ
    r = c.post(f"/exam/{tok}/say", files={"audio": ("u.wav", wav(), "audio/wav")}).json()
    a = r["state"]["answer"]
    assert a["engine"] == "wispr" and a["engine_text"] == "option B" and a["detected_language"] == "en"
    assert a["option_id"] == "B" and a["audio_sha256"]
    msgs = fake_wispr.sent
    assert msgs[0]["type"] == "auth" and msgs[0]["access_token"] == "test-key-not-real"
    assert msgs[0]["language"] == ["en", "hi"]
    ctx = msgs[0]["context"]
    assert ctx["app"] == {"name": "voice-exam-assistant", "type": "other"}
    assert "agla" in ctx["dictionary_context"] and "Carbon dioxide" in ctx["dictionary_context"]
    assert "question 5" in ctx["dictionary_context"] and "photosynthesis" in [d.lower() for d in ctx["dictionary_context"]]
    assert "Which gas do plants take in" in ctx["textbox_contents"]["before_text"]
    assert [m["type"] for m in msgs[1:]] == ["append", "commit"]
    assert msgs[1]["audio_packets"]["audio_encoding"] == "wav" and msgs[2]["total_packets"] == 1
    assert fake_wispr.closed and r["trace"]["intent"] == "answer"


def test_wispr_failure_is_graceful(c, monkeypatch):  # noqa: F811
    monkeypatch.setenv("WISPR_API_KEY", "k")

    async def boom(token):
        raise OSError("network down")
    monkeypatch.setattr(wispr, "_connect", boom)
    tok, _ = begin(c)
    r = c.post(f"/exam/{tok}/say", files={"audio": ("u.wav", wav(), "audio/wav")})
    assert r.status_code == 200 and "could not transcribe" in r.json()["speak"]
    assert r.json()["state"]["answer"] is None


def test_dictionary_seeded_from_paper():
    paper = json.loads(open("data/sample_paper.json", encoding="utf-8").read())
    d = wispr.dictionary_for(paper)
    assert {"agla", "pichla", "dohrao", "question 3", "Carbon dioxide", "New Delhi"} <= set(d)
    assert "lightning" in [x.lower() for x in d] and len(d) <= 120


def test_keyless_app_ignores_audio_only_utterance(c, monkeypatch):  # noqa: F811
    monkeypatch.delenv("WISPR_API_KEY", raising=False)
    tok, _ = begin(c)
    r = c.post(f"/exam/{tok}/say", files={"audio": ("u.wav", wav(), "audio/wav")}).json()
    assert "catch that" in r["speak"]


# ---------- agent trace ----------

def test_trace_per_turn_and_endpoint(c):  # noqa: F811
    tok, _ = begin(c)
    r = say(c, tok, "agla").json()
    t = r["trace"]
    assert t["intent"] == "next" and t["path"] == "rules" and t["verification"]["ok"] is True
    assert "0 -> 1" in t["verification"]["detail"] and t["action"] and t["result"].startswith("Question 2")
    say(c, tok, "Because light is faster")
    r = say(c, tok, "confirm").json()
    assert r["trace"]["intent"] == "confirm" and r["trace"]["verification"]["ok"]
    log = c.get(f"/exam/{tok}/trace").json()
    assert [e["intent"] for e in log] == ["next", "answer", "confirm"]
    assert "stored as heard" in log[1]["verification"]["detail"]
    g = c.post(f"/exam/{tok}/goto", data={"number": 3}).json()
    assert g["trace"]["intent"] == "goto"


def test_llm_off_by_default_and_path_logged_when_used(c, monkeypatch):  # noqa: F811
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert c.get("/config").json()["llm_enabled"] is False
    tok, _ = begin(c)
    assert say(c, tok, "please go ahead to the following one").json()["trace"]["path"] == "rules"
    monkeypatch.setenv("LLM_API_KEY", "x")
    monkeypatch.setattr(nlu, "llm_intent", lambda text, timeout=3: {"intent": "next"} if "go ahead" in text else None)
    tok2 = TestClient(app).post("/exam/start", data={"candidate_id": "llm-user"}).json()["token"]
    r = c.post(f"/exam/{tok2}/say", data={"text": "go ahead"}, headers=bearer(tok2)).json()
    assert r["intent"] == "next" and r["trace"]["path"] == "llm"
    # a failing LLM falls back to rules: the words become an answer
    monkeypatch.setattr(nlu, "llm_intent", lambda text, timeout=3: None)
    r = c.post(f"/exam/{tok2}/say", data={"text": "the answer is go ahead"}, headers=bearer(tok2)).json()
    assert r["intent"] == "answer" and r["trace"]["path"] == "rules"


def test_llm_repair_is_offered_never_applied(c, monkeypatch):  # noqa: F811
    monkeypatch.setenv("LLM_API_KEY", "x")
    monkeypatch.setattr(llm, "repair", lambda text, q, d: "Plants make food")
    tok, _ = begin(c)
    r = say(c, tok, "plants make foot").json()
    a = r["state"]["answer"]
    assert a["verbatim_text"] == "plants make foot" and a["repair_text"] == "Plants make food"
    assert "Did you mean: Plants make food" in r["speak"] and r["trace"]["path"] == "llm"
    r = say(c, tok, "suggestion").json()
    a = r["state"]["answer"]
    assert a["confirmed"] and a["final_text"] == "Plants make food" and a["engine_text"] == "plants make foot"


def test_transcribe_then_say_records_wispr_engine(c, fake_wispr):  # noqa: F811
    tok, _ = begin(c)
    audio = wav()
    r = c.post(f"/exam/{tok}/transcribe", files={"audio": ("u.wav", audio, "audio/wav")}).json()
    assert r == {"text": "option B", "language": "en", "engine": "wispr"}
    assert c.post(f"/exam/{tok}/goto", data={"number": 5}).status_code == 200
    r = c.post(f"/exam/{tok}/say", data={"text": "option B", "engine": "typed"},
               files={"audio": ("u.wav", audio, "audio/wav")}).json()
    assert r["state"]["answer"]["engine"] == "wispr"
    # the same text with different audio is not credited to Wispr
    r = c.post(f"/exam/{tok}/say", data={"text": "redo", "engine": "typed"})
    r = c.post(f"/exam/{tok}/say", data={"text": "option C", "engine": "typed"},
               files={"audio": ("u.wav", wav() + b"\0\0", "audio/wav")}).json()
    assert r["state"]["answer"]["engine"] == "browser"


def test_transcribe_requires_key_and_credentials(c, monkeypatch):  # noqa: F811
    monkeypatch.delenv("WISPR_API_KEY", raising=False)
    tok, _ = begin(c)
    f = {"audio": ("u.wav", wav(), "audio/wav")}
    assert c.post(f"/exam/{tok}/transcribe", files=f).status_code == 409
    assert TestClient(app).post(f"/exam/{tok}/transcribe", files=f).status_code == 401
