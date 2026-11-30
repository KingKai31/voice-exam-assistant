"""Voice-driven exam flow: one spoken utterance in, one spoken reply out.

POST /exam/{id}/say decides what an utterance is, in this order:
1. A navigation command, understood tolerantly in English/Hindi/Marathi/Kannada/Tamil/
   Telugu (app.nlu): next, previous, repeat, submit, skip, open question N, open the
   first MCQ / theory / numerical / diagram question. During point-wise dictation only
   exact command words count.
2. If an answer was just read back: yes/no in any supported language (a diagram answer
   also accepts a spoken correction).
3. Otherwise the answer itself, stored verbatim and auto-parsed.
Spoken replies are phrased in the request's `lang` (app.i18n). An utterance is only ever
stored as an answer when it is not a command; `choose=1` (no question opened yet) never
stores anything. After the second "submit" the session is locked.
"""
import json
import logging
import os
import unicodedata
from pathlib import Path

from fastapi import APIRouter, Form, HTTPException
from sqlmodel import Session, select

from app import nlu, points
from app.capture import Answer, ExamSession, Question, apply_parse, check_text, classify, engine
from app.diagram import DiagramError, describe, parse_description, save_diagram
from app.i18n import lang_of, t
from app.mcq import choose, is_skip, parse_options

log = logging.getLogger("exam")
POINT_TYPES = ("text", "short")  # theory questions that accept point-wise dictation
PAPER = Path(__file__).parent.parent / "data" / "sample_paper.json"

# Exact-match command phrases (strict map, kept for reference and exact lookups).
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
    """Return the command for an exact phrase, or None if it is not one."""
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


def _say_question(qs, i, lang="en"):
    q = qs[i]
    out = t(lang, "q_of", n=q.number, total=len(qs)) + f" {q.prompt_text}"
    if q.type == "mcq":
        out += " " + " ".join(t(lang, "option", id=o["id"], text=o["text"])
                              for o in parse_options(q.options_json))
    elif q.type == "diagram":
        out += " " + t(lang, "d_hint")
    return out


def _say_review(review, lang="en"):
    parts = [t(lang, "review_item", n=r["number"], status=t(lang, "st_" + r["status"]))
             for r in review]
    return t(lang, "review") + " " + " ".join(parts)


def _reply(db, s, intent, speak):
    db.add(s); db.commit(); db.refresh(s)
    return {"intent": intent, "speak": speak, "state": _state(db, s)}


@router.post("/start")
def start(lang: str = Form("en")):
    paper = load_paper()
    with Session(engine()) as db:
        s = ExamSession(); db.add(s); db.commit(); db.refresh(s)
        for item in paper["questions"]:
            db.add(Question(session_id=s.id, number=item["number"],
                            prompt_text=item["prompt_text"], type=item.get("type", "text"),
                            options_json=json.dumps(item["options"]) if item.get("options") else None))
        db.commit()
        qs = _questions(db, s.id)
        return _reply(db, s, "start", f"{paper['title']}. " + _say_question(qs, 0, lang_of(lang)))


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


def _command(db, s, intent, lang="en"):
    qs = _questions(db, s.id)
    if intent in ("next", "prev"):
        step = 1 if intent == "next" else -1
        i = s.current + step
        if not 0 <= i < len(qs):
            return t(lang, "last_q" if step == 1 else "first_q")
        s.current, s.pending_answer_id, s.reviewing = i, None, False
        return _say_question(qs, i, lang)
    if intent == "repeat":
        return _say_review(_review(db, qs), lang) if s.reviewing else _say_question(qs, s.current, lang)
    if intent == "read_answer":
        a = _latest(db, qs[s.current].id)
        if a is None or not a.verbatim_text:
            return t(lang, "no_answer")
        st = t(lang, "st_confirmed" if a.confirmed else "st_unconfirmed")
        if a.option_id:
            return t(lang, "chose_status", id=a.option_id, status=st)
        if a.points_json:
            return t(lang, "your_answer", text=points.spoken(json.loads(a.points_json)), status=st)
        return t(lang, "your_answer", text=a.verbatim_text, status=st)
    # submit: first time opens review, second time locks.
    if s.locked:
        return t(lang, "already_submitted")
    if not s.reviewing:
        s.reviewing, s.pending_answer_id = True, None
        return _say_review(_review(db, qs), lang) + " " + t(lang, "submit_again")
    s.locked, s.reviewing, s.pending_answer_id = True, False, None
    return t(lang, "submitted")


def open_question(db, s, qs, number=None, kind=None, nth=1, lang="en"):
    """Move focus to question `number`, or to the nth question of `kind`; speak it."""
    if number is not None:
        idx = next((i for i, q in enumerate(qs) if q.number == number), None)
        miss = t(lang, "no_q_num", n=number)
    else:
        hits = [i for i, q in enumerate(qs) if q.type in nlu.KIND_TYPES.get(kind, ())]
        idx = hits[nth - 1] if 1 <= nth <= len(hits) else None
        miss = t(lang, "no_kind", kind=t(lang, "k_" + str(kind)))
    if idx is None:
        return _reply(db, s, "goto_miss", miss)
    s.current, s.pending_answer_id, s.dictating_answer_id, s.reviewing = idx, None, None, False
    return _reply(db, s, "goto", _say_question(qs, idx, lang))


def _skip(db, s, q, qs, lang="en"):
    q.skipped = True; db.add(q)
    log.info("question %s skipped (session %s)", q.number, s.id)
    head = t(lang, "skipped", n=q.number)
    if s.current + 1 < len(qs):
        s.current += 1; s.reviewing = False
        return head + " " + _say_question(qs, s.current, lang)
    return head + " " + t(lang, "last_q")


def _finish(db, s, a, lang="en"):
    pts = points.clean(json.loads(a.points_json or "[]"))
    a.points_json = json.dumps(pts, ensure_ascii=False)
    db.add(a)
    s.dictating_answer_id, s.pending_answer_id = None, a.id
    return _reply(db, s, "answer", points.spoken(pts) + " " + t(lang, "yes_no"))


def _dictate(db, s, text, lang="en"):
    """An answer is being dictated: fold this utterance into its points."""
    a = db.get(Answer, s.dictating_answer_id)
    pts, ended = points.apply(json.loads(a.points_json or "[]"), text)
    a.points_json = json.dumps(pts, ensure_ascii=False)
    a.verbatim_text = f"{a.verbatim_text} {text}"
    db.add(a)
    if ended:
        return _finish(db, s, a, lang)
    return _reply(db, s, "dictating", t(lang, "okay_point"))


# ---- diagram questions: describe -> rough preview -> yes / spoken change -> final SVG ----

def _diagram_new(db, s, q, text, lang):
    a = Answer(question_id=q.id, verbatim_text=text)
    db.add(a); db.commit(); db.refresh(a)
    s.reviewing = False
    try:
        spec = parse_description(text)
    except DiagramError as e:  # unsupported: say so, offer to describe it differently, never crash
        return _reply(db, s, "diagram_error", f"{e} {t(lang, 'd_unsup')}")
    s.pending_answer_id = a.id
    return _reply(db, s, "diagram", describe(spec) + " " + t(lang, "d_check"))


def _diagram_pending(db, s, a, text, lang):
    kind = classify(text)
    if kind == "yes":
        a.diagram_svg_path = save_diagram(a); a.confirmed = True; db.add(a)
        s.pending_answer_id = None
        return _reply(db, s, "confirm", t(lang, "d_saved"))
    if kind == "no":
        s.pending_answer_id = None
        return _reply(db, s, "redo", t(lang, "d_again"))
    try:  # a full new description replaces the diagram (kept as a new answer)
        parse_description(text)
        return _diagram_new(db, s, db.get(Question, a.question_id), text, lang)
    except DiagramError:
        pass
    try:  # otherwise it is a spoken change: apply it on top of the description so far
        spec = parse_description(f"{a.verbatim_text} {text}")
    except DiagramError as e:
        return _reply(db, s, "diagram_error", f"{e} {t(lang, 'd_failed')}")
    a.verbatim_text = f"{a.verbatim_text} {text}"; db.add(a)
    return _reply(db, s, "diagram", describe(spec) + " " + t(lang, "d_check"))


def _run(db, s, qs, cmd, lang):
    it = cmd["intent"]
    if it == "clarify":
        return _reply(db, s, "clarify", t(lang, cmd["ask"]))
    if it == "open_number":
        return open_question(db, s, qs, number=cmd["n"], lang=lang)
    if it == "open_kind":
        return open_question(db, s, qs, kind=cmd["kind"], nth=cmd.get("nth", 1), lang=lang)
    if it == "skip":
        if s.locked:
            return _reply(db, s, it, t(lang, "already_submitted"))
        return _reply(db, s, it, _skip(db, s, qs[s.current], qs, lang))
    return _reply(db, s, it, _command(db, s, it, lang))


@router.post("/{sid}/say")
def say(sid: int, text: str = Form(...), lang: str = Form("en"), choose_mode: str = Form("", alias="choose")):
    """text is the raw transcript; an answer is stored exactly as received."""
    lang = lang_of(lang)
    with Session(engine()) as db:
        check_text(text)
        s = _session(db, sid)
        if not text.strip():
            return _reply(db, s, None, t(lang, "not_heard"))
        qs = _questions(db, s.id)
        q0 = qs[min(s.current, len(qs) - 1)] if qs else None
        is_mcq = q0 is not None and q0.type == "mcq" and not s.locked
        dictating = s.dictating_answer_id is not None and not s.locked
        if choose_mode:  # nothing opened yet: only open/next/start count, never an answer
            cmd = nlu.parse(text) or nlu.llm_intent(text)
            if cmd and cmd["intent"] == "next":
                cmd = {"intent": "open_number", "n": qs[0].number}
            if cmd and cmd["intent"] in ("open_number", "open_kind", "clarify"):
                return _run(db, s, qs, cmd, lang)
            return _reply(db, s, "unknown", t(lang, "choose_prompt"))
        if is_mcq and s.pending_answer_id is None and is_skip(_norm(text)):
            return _reply(db, s, "skip", _skip(db, s, q0, qs, lang))
        cmd = nlu.parse(text, strict=dictating, mcq=is_mcq)
        if cmd is None and not dictating and s.pending_answer_id is None:
            cmd = nlu.llm_intent(text)  # only when LLM_API_KEY is set; otherwise None
        if dictating:
            if cmd is None:
                return _dictate(db, s, text, lang)
            s.dictating_answer_id = None  # a command abandons the unfinished dictation
        if cmd:
            return _run(db, s, qs, cmd, lang)
        if s.locked:
            raise HTTPException(409, "Exam is submitted and locked.")
        if s.pending_answer_id is not None:
            pa = db.get(Answer, s.pending_answer_id)
            if q0 is not None and q0.type == "diagram" and pa is not None:
                return _diagram_pending(db, s, pa, text, lang)
            kind = classify(text)
            if kind == "yes":
                pa.confirmed = True; db.add(pa)
                s.pending_answer_id = None
                return _reply(db, s, "confirm", t(lang, "confirmed"))
            if kind == "no":
                s.pending_answer_id = None
                return _reply(db, s, "redo", t(lang, "redo"))
            return _reply(db, s, None, t(lang, "yes_no"))
        if not qs:
            raise HTTPException(409, "This exam has no questions.")
        q = q0
        if q.type == "diagram":
            return _diagram_new(db, s, q, text, lang)
        a = Answer(question_id=q.id, verbatim_text=text)
        if q.type in POINT_TYPES and points.starts_dictation(text):
            pts, ended = points.apply([], text)
            a.points_json = json.dumps(pts, ensure_ascii=False)
            db.add(a); db.commit(); db.refresh(a)
            s.reviewing = False
            if ended:
                return _finish(db, s, a, lang)
            s.dictating_answer_id = a.id
            return _reply(db, s, "dictating", t(lang, "go_ahead"))
        if q.type == "mcq":
            opts = parse_options(q.options_json)
            oid = choose(_norm(text), opts)
            if oid is None:
                return _reply(db, s, "reask", t(lang, "reask_opt"))
            a.option_id = oid
            q.skipped = False; db.add(q)
            db.add(a); db.commit(); db.refresh(a)
            s.pending_answer_id, s.reviewing = a.id, False
            return _reply(db, s, "answer", t(lang, "chose", id=oid) + " " + t(lang, "yes_no"))
        apply_parse(a)
        db.add(a); db.commit(); db.refresh(a)
        s.pending_answer_id, s.reviewing = a.id, False
        speak = t(lang, "you_said", text=text) + " "
        if a.parsed_notation:
            speak += t(lang, "math_read", n=a.parsed_notation) + " "
        return _reply(db, s, "answer", speak + t(lang, "yes_no"))
