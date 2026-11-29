"""Voice-driven exam flow: one spoken utterance in, one spoken reply out.

POST /exam/{id}/say decides what an utterance is, in this order:
1. An exact navigation command (intent map below), e.g. "agla", "jama karo".
2. If an answer was just read back: haan/nahi (Session 2 mapper).
3. Otherwise the answer itself, stored verbatim and auto-parsed (Session 3).
An answer that is exactly a command phrase ("next") is taken as the command.
After the second "jama karo" the session is locked: no more answers or edits.
"""
import json
import logging
import os
import unicodedata
from pathlib import Path

from fastapi import APIRouter, Form, HTTPException
from sqlmodel import Session, select

from app import points
from app.mcq import choose, is_skip, parse_options, spoken_options
from app.capture import check_text, Answer, ExamSession, Question, apply_parse, classify, engine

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


def _session(db, sid):
    s = db.get(ExamSession, sid)
    if s is None:
        raise HTTPException(404, "Session not found.")
    return s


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
    return {"session_id": s.id, "locked": s.locked, "reviewing": s.reviewing,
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


@router.post("/start")
def start():
    paper = load_paper()
    with Session(engine()) as db:
        s = ExamSession(); db.add(s); db.commit(); db.refresh(s)
        for item in paper["questions"]:
            db.add(Question(session_id=s.id, number=item["number"],
                            prompt_text=item["prompt_text"], type=item.get("type", "text"),
                            options_json=json.dumps(item["options"]) if item.get("options") else None))
        db.commit()
        qs = _questions(db, s.id)
        intro = f"{paper['title']}. {len(qs)} questions. " + _say_question(qs, 0)
        return _reply(db, s, "start", intro)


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
    return {"session_id": s.id, "current": s.current, "total": len(items),
            "counts": {"done": done, "skipped": skipped,
                       "answered_unconfirmed": sum(1 for x in items if x["answered"] and not x["confirmed"]),
                       "unanswered": sum(1 for x in items if not x["answered"])},
            "summary": summary, "questions": items}


@router.get("/{sid}/status")
def status(sid: int):
    with Session(engine()) as db:
        return _status(db, _session(db, sid))


@router.get("/{sid}")
def state(sid: int):
    with Session(engine()) as db:
        return _state(db, _session(db, sid))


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


def _finish(db, s, a):
    pts = points.clean(json.loads(a.points_json or "[]"))
    a.points_json = json.dumps(pts, ensure_ascii=False)
    db.add(a)
    s.dictating_answer_id, s.pending_answer_id = None, a.id
    return _reply(db, s, "answer", points.spoken(pts)
                  + " Say haan to confirm, or nahi to answer again.")


def _dictate(db, s, text):
    """An answer is being dictated: fold this utterance into its points."""
    a = db.get(Answer, s.dictating_answer_id)
    pts, ended = points.apply(json.loads(a.points_json or "[]"), text)
    a.points_json = json.dumps(pts, ensure_ascii=False)
    a.verbatim_text = f"{a.verbatim_text} {text}"
    db.add(a)
    if ended:
        return _finish(db, s, a)
    return _reply(db, s, "dictating", "Okay. Say next point, or end answer when done.")


@router.post("/{sid}/say")
def say(sid: int, text: str = Form(...)):
    """text is the raw transcript; an answer is stored exactly as received."""
    with Session(engine()) as db:
        check_text(text)
        s = _session(db, sid)
        if not text.strip():
            return _reply(db, s, None, "I did not hear anything. Please say it again.")
        qs0 = _questions(db, s.id)
        q0 = qs0[min(s.current, len(qs0) - 1)] if qs0 else None
        mcq = q0 is not None and q0.type == "mcq" and not s.locked
        if mcq and s.pending_answer_id is None and is_skip(_norm(text)):
            return _reply(db, s, "skip", _skip(db, s, q0, qs0))
        intent = intent_of(text)
        if s.dictating_answer_id is not None and not s.locked:
            if intent is None:
                return _dictate(db, s, text)
            s.dictating_answer_id = None  # a command abandons the unfinished dictation
        if intent:
            return _reply(db, s, intent, _command(db, s, intent))
        if s.locked:
            raise HTTPException(409, "Exam is submitted and locked.")
        if s.pending_answer_id is not None:
            kind = classify(text)
            if kind == "yes":
                a = db.get(Answer, s.pending_answer_id)
                a.confirmed = True; db.add(a)
                s.pending_answer_id = None
                return _reply(db, s, "confirm", "Confirmed. Say agla for the next question.")
            if kind == "no":
                s.pending_answer_id = None
                return _reply(db, s, "redo", "Okay. Say your answer again.")
            return _reply(db, s, None, "Say haan to confirm, or nahi to answer again.")
        qs = _questions(db, s.id)
        if not qs:
            raise HTTPException(409, "This exam has no questions.")
        q = qs[min(s.current, len(qs) - 1)]
        a = Answer(question_id=q.id, verbatim_text=text)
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
            return _reply(db, s, "answer", f"You chose option {oid}. "
                          "Say haan to confirm, or nahi to answer again.")
        apply_parse(a)
        db.add(a); db.commit(); db.refresh(a)
        s.pending_answer_id, s.reviewing = a.id, False
        speak = f"You said: {text}. "
        if a.parsed_notation:
            speak += f"I read the math as {a.parsed_notation}. "
        return _reply(db, s, "answer", speak + "Say haan to confirm, or nahi to answer again.")
