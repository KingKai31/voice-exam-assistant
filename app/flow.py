"""Voice-driven exam flow: one spoken utterance in, one spoken reply out.

POST /exam/{id}/say decides what an utterance is, in this order:
1. An exact navigation command (intent map below), e.g. "agla", "jama karo".
2. If an answer was just read back: haan/nahi (Session 2 mapper).
3. Otherwise the answer itself, stored verbatim and auto-parsed (Session 3).
An answer that is exactly a command phrase ("next") is taken as the command.
After the second "jama karo" the session is locked: no more answers or edits.

Every route needs the session's UUID token (app.auth). Each /say turn is logged
as an agent trace: intent -> action -> verification -> result (TraceEvent).
"""
import hashlib
import json
import logging
import os
import time
import unicodedata
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile
from sqlmodel import Session, select

from app import auth, llm, points, timer, wispr
from app.mcq import choose, is_skip, parse_options, spoken_options
from app.capture import (MAX_AUDIO, Answer, ExamSession, Question, TraceEvent, append_audio,
                         apply_parse, authed, check_text, classify, engine, read_wav, set_engine,
                         _now)
from app.stats import wilson

log = logging.getLogger("exam")
POINT_TYPES = ("text", "short")  # theory questions that accept point-wise dictation
PAPER = Path(__file__).parent.parent / "data" / "sample_paper.json"

# Exact-match command phrases (after lowercasing and dropping punctuation).
INTENTS = {
    "next": ["agla", "agla sawal", "agla prashn", "aage", "next", "next question",
             "अगला", "अगला सवाल", "आगे"],
    "prev": ["pichla", "pichla sawal", "peeche", "previous", "previous question",
             "back", "go back", "पिछला", "पिछला सवाल", "पीछे"],
    "repeat": ["dohrao", "dohraao", "sawal dohrao", "phir se", "repeat question",
               "repeat the question", "दोहराओ", "सवाल दोहराओ", "फिर से"],
    "read_answer": ["jawaab suno", "jawab suno", "mera jawaab suno", "mera jawab suno",
                    "read my answer", "read answer", "जवाब सुनो", "मेरा जवाब सुनो"],
    "submit": ["jama karo", "submit", "submit karo", "जमा करो"],
}
_PHRASE = {p: k for k, ps in INTENTS.items() for p in ps}


def _norm(text):
    # Drop punctuation only; \W would also eat Devanagari vowel signs.
    s = "".join(" " if unicodedata.category(ch).startswith("P") else ch
                for ch in (text or "").lower())
    return " ".join(s.split())


def intent_of(text):
    """Return the command for an utterance, or None if it is not a command."""
    return _PHRASE.get(_norm(text))


def load_paper(path=None):
    p = Path(path or os.getenv("PAPER_PATH") or PAPER)
    return json.loads(p.read_text(encoding="utf-8"))


router = APIRouter(prefix="/exam")


def _questions(db, sid):
    return db.exec(select(Question).where(Question.session_id == sid)
                   .order_by(Question.number)).all()


def _latest(db, qid):
    return db.exec(select(Answer).where(Answer.question_id == qid)
                   .order_by(Answer.id.desc())).first()


def _session(db, request, sid=None):
    """The authenticated session (credentials required; sid, if given, must match)."""
    return authed(db, request, sid)


def _review(db, qs):
    out = []
    for q in qs:
        a = _latest(db, q.id)
        status = ("confirmed" if a and a.confirmed else "unconfirmed" if a
                  else "skipped" if q.skipped else "unconfirmed")
        out.append({"number": q.number, "answered": a is not None, "status": status})
    return out


def _state(db, s):
    qs = _questions(db, s.id)
    q = qs[s.current]
    a = _latest(db, q.id)
    return {"session_id": s.token, "candidate_id": s.candidate_id, "timer": timer.view(s),
            "auto_submitted": s.auto_submitted, "locked": s.locked, "reviewing": s.reviewing,
            "current": s.current, "total": len(qs),
            "question": {"id": q.id, "number": q.number, "type": q.type,
                         "prompt_text": q.prompt_text,
                         "options": parse_options(q.options_json), "skipped": q.skipped},
            "answer": a.model_dump(mode="json") if a else None,
            "pending_answer_id": s.pending_answer_id, "review": _review(db, qs)}


def _say_question(qs, i):
    q = qs[i]
    out = f"Question {q.number} of {len(qs)}. {q.prompt_text}"
    if q.type == "mcq":
        out += " " + spoken_options(parse_options(q.options_json))
    return out


def _say_review(review):
    parts = [f"Question {r['number']}: {r['status']}." for r in review]
    return "Review. " + " ".join(parts)


def _reply(db, s, intent, speak):
    db.add(s); db.commit(); db.refresh(s)
    return {"intent": intent, "speak": speak, "state": _state(db, s)}


def _candidate_key(label):
    return " ".join((label or "").lower().split())


@router.post("/start")
def start(request: Request, response: Response, candidate_id: str = Form(...)):
    """Start the exam for a candidate, or resume it if the caller already holds that
    candidate's token. A second start for the same candidate without the token is
    refused (no retakes): the invigilator must reset the record."""
    label = " ".join(candidate_id.split())
    if not 1 <= len(label) <= 64:
        raise HTTPException(422, "Candidate id must be 1 to 64 characters.")
    key = _candidate_key(label)
    paper = load_paper()
    with Session(engine()) as db:
        old = db.exec(select(ExamSession).where(ExamSession.candidate_key == key)).first()
        if old is not None:
            if auth.token_of(request) != old.token:
                raise HTTPException(409, "This candidate has already started the exam. "
                                    "Ask the invigilator if you need access again.")
            timer.enforce(db, old)
            return _resumed(db, response, request, old)
        s = ExamSession(token=auth.new_token(), candidate_id=label, candidate_key=key,
                        allowed_seconds=timer.allowed_seconds(paper),
                        dictionary_json=json.dumps(wispr.dictionary_for(paper), ensure_ascii=False))
        db.add(s)
        try:
            db.commit()
        except Exception:  # unique index: a concurrent start for the same candidate
            db.rollback()
            raise HTTPException(409, "This candidate has already started the exam.")
        db.refresh(s)
        for item in paper["questions"]:
            db.add(Question(session_id=s.id, number=item["number"],
                            prompt_text=item["prompt_text"], type=item.get("type", "text"),
                            options_json=json.dumps(item["options"]) if item.get("options") else None))
        db.commit()
        _cookie(response, request, s.token)
        qs = _questions(db, s.id)
        intro = f"{paper['title']}. {len(qs)} questions. " + _say_question(qs, 0)
        r = _reply(db, s, "start", intro)
        r["token"] = s.token
        return r


def _cookie(response, request, token):
    response.set_cookie(auth.COOKIE, token, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https", max_age=60 * 60 * 24)


def _resumed(db, response, request, s):
    _cookie(response, request, s.token)
    qs = _questions(db, s.id)
    left = timer.remaining(s)
    if s.locked:
        speak = "Your exam is already submitted."
    else:
        speak = (f"Welcome back. You are on question {qs[s.current].number} of {len(qs)}. "
                 f"{left // 60} minutes remain. " + _say_question(qs, s.current))
    r = _reply(db, s, "resume", speak)
    r["token"] = s.token
    return r


@router.get("/me")
def resume(request: Request, response: Response):
    """Resume the exact server-side state for the credentials presented."""
    with Session(engine()) as db:
        return _resumed(db, response, request, _session(db, request))


def _status(db, s):
    """Per-question progress, read from existing state. 'skipped' = no answer and
    the user has moved past it (it is before the current question)."""
    qs = _questions(db, s.id)
    items = []
    for i, q in enumerate(qs):
        a = _latest(db, q.id)
        if i == s.current:
            st = "current"
        elif a is not None:
            st = "confirmed" if a.confirmed else "answered-unconfirmed"
        else:
            st = "skipped" if q.skipped else "unanswered"
        items.append({"number": q.number, "type": q.type, "status": st,
                      "answered": a is not None, "confirmed": bool(a and a.confirmed)})
    done = sum(1 for x in items if x["confirmed"])
    skipped = sum(1 for x in items if x["status"] == "skipped")
    summary = f"{done} of {len(items)} done"
    if skipped:
        summary += f", {skipped} skipped"
    return {"session_id": s.token, "current": s.current, "total": len(items),
            "counts": {"done": done, "skipped": skipped,
                       "answered_unconfirmed": sum(1 for x in items if x["answered"] and not x["confirmed"]),
                       "unanswered": sum(1 for x in items if not x["answered"])},
            "summary": summary, "questions": items}


@router.get("/{sid}/status")
def status(sid: str, request: Request):
    with Session(engine()) as db:
        return _status(db, _session(db, request, sid))


@router.get("/{sid}")
def state(sid: str, request: Request):
    with Session(engine()) as db:
        return _state(db, _session(db, request, sid))


@router.get("/{sid}/timer")
def timer_view(sid: str, request: Request):
    """Remaining time; consumes at most one due warning (15/5/1 min) per call."""
    with Session(engine()) as db:
        s = _session(db, request, sid)
        v = timer.view(s, announce=True)
        db.add(s); db.commit()
        return {**v, "locked": s.locked}


@router.get("/{sid}/trace")
def trace(sid: str, request: Request):
    with Session(engine()) as db:
        s = _session(db, request, sid)
        rows = db.exec(select(TraceEvent).where(TraceEvent.session_id == s.id)
                       .order_by(TraceEvent.id)).all()
        return [{"turn": t.turn, "ts": t.ts.isoformat(), "heard": t.heard, "path": t.path,
                 "intent": t.intent, "action": t.action,
                 "verification": {"ok": t.verified, "detail": t.verification},
                 "result": t.result} for t in rows]


@router.get("/{sid}/audit")
def audit(sid: str, request: Request):
    """Audit record: candidate, timing and, per answer, audio hash + engine text + final text."""
    with Session(engine()) as db:
        s = _session(db, request, sid)
        rows, firsts = [], 0
        confirmed = 0
        for q in _questions(db, s.id):
            ans = db.exec(select(Answer).where(Answer.question_id == q.id).order_by(Answer.id)).all()
            for a in ans:
                rows.append({"question": q.number, "answer_id": a.id, "attempt": a.attempt,
                             "engine": a.engine, "detected_language": a.detected_language,
                             "engine_text": a.engine_text, "final_text": a.final_text,
                             "audio_sha256": a.audio_sha256, "has_audio": bool(a.raw_audio_path),
                             "confirmed": a.confirmed, "repair_offered": a.repair_text})
            last = _latest(db, q.id)
            if last is not None and last.confirmed:
                confirmed += 1
                firsts += last.attempt == 1
        lo, hi = wilson(firsts, confirmed)
        return {"candidate_id": s.candidate_id, "session_started": s.created_at.isoformat(),
                "submitted": s.locked, "auto_submitted": s.auto_submitted,
                "allowed_seconds": s.allowed_seconds, "answers": rows,
                "accepted_first_time": {"confirmed_questions": confirmed, "accepted": firsts,
                                        "pct": round(100 * firsts / confirmed, 1) if confirmed else None,
                                        "wilson95": [round(100 * lo, 1), round(100 * hi, 1)]}}



def _command(db, s, intent):
    qs = _questions(db, s.id)
    if intent in ("next", "prev"):
        step = 1 if intent == "next" else -1
        i = s.current + step
        if not 0 <= i < len(qs):
            edge = ("This is the last question. Say jama karo to submit."
                    if step == 1 else "This is the first question.")
            return edge
        s.current, s.pending_answer_id, s.reviewing = i, None, False
        return _say_question(qs, i)
    if intent == "repeat":
        return _say_review(_review(db, qs)) if s.reviewing else _say_question(qs, s.current)
    if intent == "read_answer":
        a = _latest(db, qs[s.current].id)
        if a is None or not a.verbatim_text:
            return "No answer yet for this question."
        status = "confirmed" if a.confirmed else "not confirmed"
        if a.option_id:
            return f"You chose option {a.option_id}. It is {status}."
        if a.points_json:
            return f"Your answer: {points.spoken(json.loads(a.points_json))} It is {status}."
        return f"Your answer: {a.verbatim_text}. It is {status}."
    # submit: first time opens review, second time locks.
    if s.locked:
        return "The exam is already submitted."
    if not s.reviewing:
        s.reviewing, s.pending_answer_id = True, None
        return (_say_review(_review(db, qs)) + " Say jama karo again to submit."
                " After that you cannot change any answer.")
    s.locked, s.reviewing, s.pending_answer_id = True, False, None
    return "Exam submitted and locked. No further changes are possible."


def _skip(db, s, q, qs):
    q.skipped = True; db.add(q)
    log.info("question %s skipped (session %s)", q.number, s.id)
    if s.current + 1 < len(qs):
        s.current += 1; s.reviewing = False
        return f"Skipped question {q.number}. " + _say_question(qs, s.current)
    return f"Skipped question {q.number}. This is the last question. Say jama karo to submit."


READBACK = " Say confirm to lock, or redo."
REPAIR_WORDS = {"suggestion", "use suggestion", "repaired", "use repair", "use suggested"}
ACTIONS = {"next": "advance to the next question", "prev": "go to the previous question",
           "repeat": "re-read the question", "read_answer": "read the stored answer back",
           "submit": "open review, or lock the exam on the second request",
           "confirm": "lock the confirmed answer", "redo": "discard the read-back, await a new answer",
           "answer": "store the answer exactly as heard and read it back in full",
           "dictating": "fold the utterance into the point list", "skip": "skip this MCQ",
           "reask": "ask for the option again", "goto": "move focus", "start": "open the exam",
           "resume": "restore saved state", None: "no action; ask the candidate to repeat"}


class Utt:
    """One utterance: the engine text plus the audio it came from."""
    def __init__(self, text, eng="typed", lang=None, audio=None):
        self.text, self.eng, self.lang, self.audio = text, eng, lang, audio


def _attach(db, a, u, q):
    """Record engine provenance and keep the audio on a new Answer."""
    set_engine(a, a.verbatim_text, u.eng, u.lang)
    a.attempt = len(db.exec(select(Answer.id).where(Answer.question_id == q.id)).all()) + 1
    if u.audio:
        append_audio(a, u.audio)


def _finish(db, s, a):
    pts = points.clean(json.loads(a.points_json or "[]"))
    a.points_json = json.dumps(pts, ensure_ascii=False)
    db.add(a)
    s.dictating_answer_id, s.pending_answer_id = None, a.id
    return _reply(db, s, "answer", "Here is your full answer: " + points.spoken(pts) + READBACK)


def _dictate(db, s, text, u):
    """An answer is being dictated: fold this utterance into its points."""
    a = db.get(Answer, s.dictating_answer_id)
    pts, ended = points.apply(json.loads(a.points_json or "[]"), text)
    a.points_json = json.dumps(pts, ensure_ascii=False)
    set_engine(a, f"{a.verbatim_text} {text}", a.engine, a.detected_language)
    if u.audio:
        append_audio(a, u.audio)
    db.add(a)
    if ended:
        return _finish(db, s, a)
    return _reply(db, s, "dictating", "Okay. Say next point, or end answer when done.")


def _final_text(a):
    if a.option_id:
        return a.option_id
    if a.points_json:
        return "\n".join(json.loads(a.points_json))
    return a.verbatim_text


def _lock_answer(db, s, a, text=None):
    a.confirmed, a.confirmed_at = True, _now()
    a.final_text = text if text is not None else _final_text(a)
    db.add(a)
    s.pending_answer_id = None
    return _reply(db, s, "confirm", "Confirmed and locked. Say agla for the next question.")


def _turn(db, s, text, u, ctx):
    """Decide what the utterance is and act (see module docstring)."""
    if not text.strip():
        return _reply(db, s, None, "I did not hear anything. Please say it again.")
    qs0 = _questions(db, s.id)
    q0 = qs0[min(s.current, len(qs0) - 1)] if qs0 else None
    mcq = q0 is not None and q0.type == "mcq" and not s.locked
    if mcq and s.pending_answer_id is None and is_skip(_norm(text)):
        return _reply(db, s, "skip", _skip(db, s, q0, qs0))
    intent = intent_of(text)
    free = s.dictating_answer_id is None and s.pending_answer_id is None
    if (intent is None and free and not s.locked and q0 is not None and q0.type != "mcq"
            and len(text.split()) <= 6 and llm.enabled()):
        intent = llm.resolve(text)  # advisory; None -> treated as an answer
        if intent:
            ctx["path"] = "llm"
    if s.dictating_answer_id is not None and not s.locked:
        if intent is None:
            return _dictate(db, s, text, u)
        s.dictating_answer_id = None  # a command abandons the unfinished dictation
    if intent:
        return _reply(db, s, intent, _command(db, s, intent))
    if s.locked:
        raise HTTPException(409, "Exam is submitted and locked.")
    if s.pending_answer_id is not None:
        a = db.get(Answer, s.pending_answer_id)
        if a.repair_text and _norm(text) in REPAIR_WORDS:
            return _lock_answer(db, s, a, a.repair_text)
        kind = classify(text)
        if kind is None and llm.enabled():
            kind = llm.resolve(text, pending=True)
            if kind:
                ctx["path"] = "llm"
        if kind == "yes":
            return _lock_answer(db, s, a)
        if kind == "no":
            s.pending_answer_id = None
            return _reply(db, s, "redo", "Okay. Say your answer again.")
        return _reply(db, s, None, "Say confirm to lock, or redo.")
    qs = _questions(db, s.id)
    if not qs:
        raise HTTPException(409, "This exam has no questions.")
    q = qs[min(s.current, len(qs) - 1)]
    a = Answer(question_id=q.id, verbatim_text=text)
    _attach(db, a, u, q)
    if q.type in POINT_TYPES and points.starts_dictation(text):
        pts, ended = points.apply([], text)
        a.points_json = json.dumps(pts, ensure_ascii=False)
        db.add(a); db.commit(); db.refresh(a)
        s.reviewing = False
        if ended:
            return _finish(db, s, a)
        s.dictating_answer_id = a.id
        return _reply(db, s, "dictating", "Go ahead. Say next point, or end answer when done.")
    if q.type == "mcq":
        opts = parse_options(q.options_json)
        oid = choose(_norm(text), opts)
        if oid is None:
            return _reply(db, s, "reask", "I did not catch which option. Say option A, B, C or D, "
                          "or say skip.")
        a.option_id = oid
        q.skipped = False; db.add(q)
        db.add(a); db.commit(); db.refresh(a)
        s.pending_answer_id, s.reviewing = a.id, False
        label = next((o["text"] for o in opts if o["id"] == oid), "")
        return _reply(db, s, "answer", f"You chose option {oid}{', ' + label if label else ''}."
                      + READBACK)
    apply_parse(a)
    if llm.enabled():
        a.repair_text = llm.repair(text, q.prompt_text, json.loads(s.dictionary_json or "[]"))
        if a.repair_text:
            ctx["path"] = "llm"
    db.add(a); db.commit(); db.refresh(a)
    s.pending_answer_id, s.reviewing = a.id, False
    speak = f"Here is your full answer: {text}. "
    if a.parsed_notation:
        speak += f"I read the math as {a.parsed_notation}. "
    if a.repair_text:
        speak += f"I may have misheard. Did you mean: {a.repair_text}? Say suggestion to use that. "
    return _reply(db, s, "answer", speak.rstrip() + READBACK)


def _verify(db, s, before, rep, text):
    """Re-read stored state and check the action did what the intent promised."""
    i, qs = rep["intent"], _questions(db, s.id)
    if i in ("next", "prev"):
        moved = s.current - before["current"]
        ok = moved == (1 if i == "next" else -1) or moved == 0
        return ok, f"question index {before['current']} -> {s.current}" + (" (edge, unchanged)" if not moved else "")
    if i in ("answer", "dictating"):
        a = db.get(Answer, s.pending_answer_id or s.dictating_answer_id)
        if a is None:
            return False, "no answer row found"
        ok = a.verbatim_text is not None and a.verbatim_text == a.engine_text
        if i == "answer" and not a.option_id and not a.points_json:
            ok = ok and a.verbatim_text == text  # byte-identical to what was heard
        sha = f"audio sha256 {a.audio_sha256[:12]}" if a.audio_sha256 else "no audio"
        return ok, f"answer {a.id} stored as heard ({len(a.verbatim_text or '')} chars, {a.engine}); {sha}"
    if i == "confirm":
        a = db.get(Answer, before["pending"]) if before["pending"] else None
        return bool(a and a.confirmed and a.final_text), "answer locked, final text recorded"
    if i == "redo":
        return s.pending_answer_id is None, "pending answer cleared"
    if i == "submit":
        return s.reviewing or s.locked, f"reviewing={s.reviewing} locked={s.locked}"
    return 0 <= s.current < max(1, len(qs)), "state consistent"


def trace_turn(db, s, heard, rep, before, ctx):
    """Persist and log intent -> action -> verification -> result for one turn."""
    ok, detail = _verify(db, s, before, rep, heard)
    n = len(db.exec(select(TraceEvent.id).where(TraceEvent.session_id == s.id)).all()) + 1
    ev = TraceEvent(session_id=s.id, turn=n, heard=heard[:200], intent=rep["intent"],
                    path=ctx.get("path", "rules"), action=ACTIONS.get(rep["intent"], ACTIONS[None]),
                    verified=ok, verification=detail, result=(rep["speak"] or "")[:300])
    db.add(ev); db.commit()
    log.info("turn %s intent=%s via=%s verified=%s", n, ev.intent, ev.path, ok)
    rep["trace"] = {"turn": n, "heard": ev.heard, "intent": ev.intent, "path": ev.path,
                    "action": ev.action, "verification": {"ok": ok, "detail": detail},
                    "result": ev.result}
    return rep


def _before(s):
    return {"current": s.current, "pending": s.pending_answer_id}


_RECEIPTS = {}  # (session id, audio sha256) -> (text, language, time): clips this server transcribed


def _wispr_text(db, s, data):
    qs = _questions(db, s.id)
    q = qs[min(s.current, len(qs) - 1)]
    ctxt = q.prompt_text + " " + " ".join(o["text"] for o in parse_options(q.options_json))
    r = wispr.transcribe(data, ctxt.strip(), json.loads(s.dictionary_json or "[]"))
    if len(_RECEIPTS) > 500:
        _RECEIPTS.clear()
    _RECEIPTS[(s.id, hashlib.sha256(data).hexdigest())] = (r["text"], r["language"], time.time())
    return r


@router.post("/{sid}/transcribe")
def transcribe(sid: str, request: Request, audio: UploadFile = File(...)):
    """Server-side Wispr transcription only (no state change). The page then submits the
    text and the same audio to /say, which records the engine as "wispr"."""
    data = audio.file.read(MAX_AUDIO + 1)
    if len(data) > MAX_AUDIO:
        raise HTTPException(413, "Audio too large (max 25 MB).")
    with Session(engine()) as db:
        s = _session(db, request, sid)
        if s.locked:
            raise HTTPException(409, "Exam is submitted and locked.")
        if not wispr.configured():
            raise HTTPException(409, "Server transcription is not configured (no WISPR_API_KEY).")
        read_wav(data)
        try:
            r = _wispr_text(db, s, data)
        except wispr.WisprError as e:
            log.warning("wispr failed: %s", e)
            raise HTTPException(502, "Transcription failed. Please try again or type your answer.")
        return {"text": r["text"], "language": r["language"], "engine": "wispr"}


@router.post("/{sid}/say")
def say(sid: str, request: Request, text: str = Form(""), audio: UploadFile | None = File(None),
        eng: str = Form("typed", alias="engine"), lang: str | None = Form(None)):
    """text is the engine transcript; an answer is stored exactly as received. With
    audio only (and WISPR_API_KEY set) the server transcribes via Wispr itself."""
    check_text(text)
    data = audio.file.read(MAX_AUDIO + 1) if audio is not None else None
    if data is not None and len(data) > MAX_AUDIO:
        raise HTTPException(413, "Audio too large (max 25 MB).")
    if data is not None:
        read_wav(data)  # clean 400 for non-WAV / non-16 kHz audio
    ctx = {"path": "rules"}
    with Session(engine()) as db:
        s = _session(db, request, sid)
        before = _before(s)
        eng = "browser" if eng == "browser" else "typed"
        if data and not text.strip() and wispr.configured():
            try:
                r = _wispr_text(db, s, data)
                text, eng, lang = r["text"], "wispr", r["language"]
            except wispr.WisprError as e:
                log.warning("wispr failed: %s", e)
                rep = _reply(db, s, None, "I could not transcribe that. Please say it again, or type it.")
                rep["engine_error"] = str(e)
                return trace_turn(db, s, "", rep, before, ctx)
        elif data and eng == "typed":
            eng = "browser"
        rc = _RECEIPTS.get((s.id, hashlib.sha256(data).hexdigest())) if data else None
        if rc and rc[0] == text and time.time() - rc[2] < 120:  # server transcribed this very clip
            eng, lang = "wispr", rc[1]
        u = Utt(text, eng, lang, data if (data and text.strip()) else None)
        rep = _turn(db, s, text, u, ctx)
        return trace_turn(db, s, text, rep, before, ctx)
