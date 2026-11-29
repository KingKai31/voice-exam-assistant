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
from app.mathparse import parse_spoken
from sqlmodel import Field, Session, SQLModel, create_engine, select


def _now():
    return datetime.now(timezone.utc)


class ExamSession(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=_now)


class Question(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    session_id: int = Field(foreign_key="examsession.id")
    number: int
    prompt_text: str
    type: str = "text"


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


_engine = None


def engine():
    global _engine
    if _engine is None:
        url = os.getenv("DB_URL", "sqlite:///exam.db")
        _engine = create_engine(url, connect_args={"check_same_thread": False})
        SQLModel.metadata.create_all(_engine)
        _add_missing_columns(_engine)
    return _engine


def _add_missing_columns(eng):
    """Add new nullable Answer columns to DBs created by older versions."""
    with eng.begin() as conn:
        have = {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(answer)")}
        for col in ("parsed_notation", "parsed_latex"):
            if col not in have:
                conn.exec_driver_sql(f"ALTER TABLE answer ADD COLUMN {col} VARCHAR")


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


class QuestionIn(BaseModel):
    prompt_text: str
    number: int = 1
    session_id: int | None = None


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
    if not transcript and audio is None:
        raise HTTPException(400, "Provide a transcript and/or a 16kHz WAV file.")
    path = sha = None
    if audio is not None:
        data = await audio.read()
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
        if db.get(Question, question_id) is None:
            raise HTTPException(404, "Question not found.")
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
        r = parse_spoken(a.verbatim_text) if a.verbatim_text else None
        a.parsed_notation = r["notation"] if r else None
        a.parsed_latex = r["latex"] if r else None
        db.add(a); db.commit(); db.refresh(a)
        return a


@router.post("/answer/{answer_id}/confirm")
def confirm(answer_id: int, reply: str = Form(...)):
    with Session(engine()) as db:
        a = db.get(Answer, answer_id)
        if a is None:
            raise HTTPException(404, "Answer not found.")
        kind = classify(reply)
        if kind == "yes":
            a.confirmed = True
            db.add(a); db.commit()
        return {"answer_id": answer_id, "confirmed": a.confirmed,
                "redo": kind == "no", "understood": kind is not None}
