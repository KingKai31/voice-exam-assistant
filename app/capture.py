"""Verbatim answer capture and read-back/confirm loop.

Verbatim scoring uses the raw audio + the UNCLEANED transcript stored here,
never a cleaned or Wispr-polished string. Engines that fix grammar or drop
fillers change the student's words, so nothing in this module may normalize
verbatim_text (no strip, no lowercasing, no punctuation fixing).
"""
import hashlib
import io
import os
import unicodedata
import uuid
import wave
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from pydantic import Field as PField
from app.mathparse import extract_math
from sqlmodel import Field, Session, SQLModel, create_engine, select


def _now():
    return datetime.now(timezone.utc)


class ExamSession(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=_now)
    # Exam flow state (app.flow). locked = submitted; no further edits.
    locked: bool = False
    current: int = 0  # 0-based index of the question being answered
    reviewing: bool = False
    pending_answer_id: int | None = None  # answer read back, awaiting haan/nahi
    dictating_answer_id: int | None = None  # point-wise answer still being dictated


class Question(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    session_id: int = Field(foreign_key="examsession.id")
    number: int
    prompt_text: str
    type: str = "text"
    options_json: str | None = None  # MCQ: JSON list of {id, text}
    skipped: bool = False  # MCQ skipped with no answer stored


class Answer(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    question_id: int = Field(foreign_key="question.id", index=True)
    verbatim_text: str | None = None  # exactly as received; None if audio-only
    raw_audio_path: str | None = None
    audio_sha256: str | None = None
    created_at: datetime = Field(default_factory=_now)
    confirmed: bool = False
    # Derived from verbatim_text by app.mathparse; verbatim_text is never changed.
    parsed_notation: str | None = None
    parsed_latex: str | None = None
    # SVG written by app.diagram after the spoken spec is confirmed.
    diagram_svg_path: str | None = None
    option_id: str | None = None  # MCQ: chosen option id, e.g. "B"
    points_json: str | None = None  # point-wise theory answer: JSON list of verbatim points


_engine = None


def engine():
    global _engine
    if _engine is None:
        url = os.getenv("DB_URL", "sqlite:///exam.db")
        if url.startswith("sqlite:///") and ":memory:" not in url:
            Path(url[len("sqlite:///"):]).parent.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(url, connect_args={"check_same_thread": False})
        SQLModel.metadata.create_all(_engine)
        _add_missing_columns(_engine)
    return _engine


def _add_missing_columns(eng):
    """Add columns introduced after a DB was first created."""
    new = {"answer": {"parsed_notation": "VARCHAR", "parsed_latex": "VARCHAR",
                      "diagram_svg_path": "VARCHAR", "option_id": "VARCHAR",
                      "points_json": "VARCHAR"},
           "question": {"options_json": "VARCHAR", "skipped": "BOOLEAN NOT NULL DEFAULT 0"},
           "examsession": {"locked": "BOOLEAN NOT NULL DEFAULT 0",
                           "current": "INTEGER NOT NULL DEFAULT 0",
                           "reviewing": "BOOLEAN NOT NULL DEFAULT 0",
                           "pending_answer_id": "INTEGER",
                           "dictating_answer_id": "INTEGER"}}
    with eng.begin() as conn:
        for table, cols in new.items():
            have = {r[1] for r in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            for col, ddl in cols.items():
                if col not in have:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def ensure_unlocked(db, question_id):
    """404 if the question is missing, 409 if its exam session is submitted."""
    q = db.get(Question, question_id)
    if q is None:
        raise HTTPException(404, "Question not found.")
    s = db.get(ExamSession, q.session_id)
    if s is not None and s.locked:
        raise HTTPException(409, "Exam is submitted and locked.")
    return q


def reset_engine():
    """Drop the cached engine so DB_URL is re-read (used by tests)."""
    global _engine
    _engine = None


def audio_dir() -> Path:
    d = Path(os.getenv("AUDIO_DIR", "audio_samples"))
    d.mkdir(parents=True, exist_ok=True)
    return d


# Confirmation words. Only the short spoken reply is normalized, never the answer.
YES = {"haan", "ha", "han", "haa", "theek hai", "thik hai", "yes", "ok", "okay",
       "हाँ", "हां", "हा", "ठीक है"}
NO = {"nahi", "nahin", "na", "galat", "badlo", "no", "repeat",
      "नहीं", "नही", "ना", "गलत", "बदलो"}


def classify(reply: str) -> str | None:
    """Return "yes", "no", or None for a spoken confirmation."""
    # Drop punctuation only; \W would also eat Devanagari vowel signs.
    s = "".join(" " if unicodedata.category(ch).startswith("P") else ch
                for ch in reply.lower())
    s = " ".join(s.split())
    words = set(s.split())
    def hit(vocab):
        return any(p == s or (" " in p and p in s) or p in words for p in vocab)
    # YES first so "theek hai na" / "haan theek hai" confirm. "theek nahi"
    # still refuses: it contains no YES word or phrase.
    if hit(YES):
        return "yes"
    if hit(NO):
        return "no"
    return None


router = APIRouter()


MAX_TEXT = 10_000          # characters in one spoken answer
MAX_AUDIO = 25 * 1024 * 1024  # bytes in one upload


def check_text(text):
    """Reject over-long input with a clear message (data is never executed)."""
    if text is not None and len(text) > MAX_TEXT:
        raise HTTPException(413, f"Answer too long (max {MAX_TEXT} characters).")


class QuestionIn(BaseModel):
    prompt_text: str = PField(max_length=MAX_TEXT)
    number: int = PField(1, ge=0, le=100_000)
    session_id: int | None = PField(None, ge=1, le=2**31 - 1)


@router.post("/question")
def create_question(q: QuestionIn):
    with Session(engine()) as db:
        sid = q.session_id
        if sid is None:
            s = ExamSession(); db.add(s); db.commit(); db.refresh(s); sid = s.id
        elif db.get(ExamSession, sid) is None:
            raise HTTPException(404, "Session not found.")
        row = Question(session_id=sid, number=q.number, prompt_text=q.prompt_text)
        db.add(row); db.commit(); db.refresh(row)
        return row


@router.post("/answer")
async def create_answer(question_id: int = Form(...),
                        transcript: str | None = Form(None),
                        audio: UploadFile | None = File(None)):
    """Store a new Answer row. Redo = call again; older rows are never touched."""
    check_text(transcript)
    if not (transcript and transcript.strip()) and audio is None:
        raise HTTPException(400, "Provide a transcript and/or a 16kHz WAV file.")
    if not 1 <= question_id <= 2**31 - 1:
        raise HTTPException(404, "Question not found.")
    path = sha = None
    if audio is not None:
        data = await audio.read(MAX_AUDIO + 1)
        if len(data) > MAX_AUDIO:
            raise HTTPException(413, "Audio too large (max 25 MB).")
        try:
            with wave.open(io.BytesIO(data)) as w:
                rate = w.getframerate()
        except (wave.Error, EOFError):
            raise HTTPException(400, "Audio must be a valid WAV file.")
        if rate != 16000:
            raise HTTPException(400, f"WAV must be 16kHz, got {rate}Hz.")
        sha = hashlib.sha256(data).hexdigest()
        p = audio_dir() / f"{uuid.uuid4().hex}.wav"
        p.write_bytes(data)
        path = str(p)
    with Session(engine()) as db:
        ensure_unlocked(db, question_id)
        # transcript is stored exactly as received: no cleaning of any kind.
        a = Answer(question_id=question_id, verbatim_text=transcript,
                   raw_audio_path=path, audio_sha256=sha)
        db.add(a); db.commit(); db.refresh(a)
        return a


@router.get("/answer/{answer_id}")
def read_back(answer_id: int):
    with Session(engine()) as db:
        a = db.get(Answer, answer_id)
        if a is None:
            raise HTTPException(404, "Answer not found.")
        return a


@router.get("/question/{question_id}/answers")
def answers_for(question_id: int):
    with Session(engine()) as db:
        return db.exec(select(Answer).where(Answer.question_id == question_id)
                       .order_by(Answer.id)).all()


@router.post("/answer/{answer_id}/parse")
def parse_answer(answer_id: int):
    """Derive notation from verbatim_text into separate fields (null if unparseable)."""
    with Session(engine()) as db:
        a = db.get(Answer, answer_id)
        if a is None:
            raise HTTPException(404, "Answer not found.")
        ensure_unlocked(db, a.question_id)
        apply_parse(a)
        db.add(a); db.commit(); db.refresh(a)
        return a


def apply_parse(a):
    """Fill parsed fields from verbatim_text; verbatim_text itself is untouched."""
    r = extract_math(a.verbatim_text) if a.verbatim_text else None
    a.parsed_notation = r["notation"] if r else None
    a.parsed_latex = r["latex"] if r else None


@router.post("/answer/{answer_id}/confirm")
def confirm(answer_id: int, reply: str = Form(...)):
    with Session(engine()) as db:
        a = db.get(Answer, answer_id)
        if a is None:
            raise HTTPException(404, "Answer not found.")
        ensure_unlocked(db, a.question_id)
        kind = classify(reply)
        if kind == "yes":
            a.confirmed = True
            db.add(a); db.commit()
        return {"answer_id": answer_id, "confirmed": a.confirmed,
                "redo": kind == "no", "understood": kind is not None}
