"""Presentation state for the live exam paper view (read-only except focus moves).

GET  /exam/{id}/paper  -> title, instructions, every question with its latest answer,
                          the current focus and the progress status.
POST /exam/{id}/goto   -> move focus to a question number or a kind ("theory", "math", ...).
Answer storage, parsing and confirmation stay in app.flow; nothing here changes them.
"""
import json

from fastapi import APIRouter, Form, HTTPException
from sqlmodel import Session

from app.capture import engine
from app.flow import (POINT_TYPES, _latest, _questions, _reply, _say_question, _session,
                      _status, load_paper)
from app.diagram import DiagramError, parse_description
from app.i18n import lang_of
from app.mcq import parse_options

router = APIRouter(prefix="/exam")

DEFAULT_INSTRUCTIONS = "Answer all questions. Say next for the next question, and submit when you are done."
KINDS = {"theory": POINT_TYPES, "text": ("text",), "short": ("short",), "math": ("math",),
         "chemistry": ("chemistry",), "mcq": ("mcq",), "diagram": ("diagram",)}


def _diagram_url(a):
    if a.diagram_svg_path:
        return f"/answer/{a.id}/diagram.svg"
    try:
        parse_description(a.verbatim_text)
    except DiagramError:
        return None
    return f"/answer/{a.id}/diagram/preview.svg"


def _answer_view(a, dictating, qtype=None):
    if a is None:
        return None
    return {"diagram_url": _diagram_url(a) if qtype == "diagram" and a.verbatim_text else None,
            "diagram_saved": bool(a.diagram_svg_path),"text": a.verbatim_text, "points": json.loads(a.points_json) if a.points_json else None,
            "option_id": a.option_id, "notation": a.parsed_notation,
            "confirmed": a.confirmed, "dictating": dictating}


def paper_state(db, s):
    paper = load_paper()
    qs = _questions(db, s.id)
    st = _status(db, s)
    items = []
    for i, q in enumerate(qs):
        a = _latest(db, q.id)
        items.append({"number": q.number, "type": q.type, "prompt_text": q.prompt_text,
                      "options": parse_options(q.options_json), "status": st["questions"][i]["status"],
                      "focused": i == s.current,
                      "answer": _answer_view(a, bool(a and a.id == s.dictating_answer_id), q.type)})
    return {"session_id": s.id, "title": paper.get("title", "Exam paper"),
            "instructions": paper.get("instructions") or DEFAULT_INSTRUCTIONS,
            "locked": s.locked, "reviewing": s.reviewing,
            "focus": {"index": s.current, "number": qs[s.current].number, "total": len(qs)},
            "summary": st["summary"], "counts": st["counts"], "questions": items}


@router.get("/{sid}/paper")
def paper(sid: int):
    with Session(engine()) as db:
        return paper_state(db, _session(db, sid))


@router.post("/{sid}/goto")
def goto(sid: int, number: int | None = Form(None), kind: str | None = Form(None), lang: str = Form("en")):
    with Session(engine()) as db:
        s = _session(db, sid)
        qs = _questions(db, s.id)
        if number is not None:
            idx = next((i for i, q in enumerate(qs) if q.number == number), None)
            miss = f"There is no question {number}."
        elif kind and kind.lower() in KINDS:
            types = KINDS[kind.lower()]
            # Prefer the first matching question after the current one, then wrap round.
            order = list(range(s.current + 1, len(qs))) + list(range(0, s.current + 1))
            idx = next((i for i in order if qs[i].type in types), None)
            miss = f"There is no {kind} question."
        else:
            raise HTTPException(422, "Give a question number or a kind.")
        if idx is None:
            return _reply(db, s, "goto", miss)
        s.current, s.pending_answer_id, s.dictating_answer_id, s.reviewing = idx, None, None, False
        return _reply(db, s, "goto", _say_question(qs, idx, lang_of(lang)))
