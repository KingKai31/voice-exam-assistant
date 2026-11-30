"""Answer capture and read-back/confirm loop.

Every Answer keeps three things apart: the raw audio (+ sha256, preserved for
audit), the recogniser's text exactly as received (engine_text, also kept in
verbatim_text; this is what is read back), and final_text, what the candidate
confirmed. Nothing in this module may normalize engine/verbatim text (no strip,
no lowercasing, no punctuation fixing); an engine's own polishing is visible in
the audit trail because the audio is kept.
"""
import hashlib
import io
import os
import unicodedata
import uuid
import wave
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from pydantic import Field as PField
from app.auth import session_for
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
    # Identity, credentials and clock (app.auth, app.timer).
    token: str | None = Field(default=None, index=True)  # UUID4 bearer credential
    candidate_id: str | None = None  # label shown in the audit record
    candidate_key: str | None = None  # normalised candidate_id; one session each
    allowed_seconds: int = 3600  # base + compensatory time
    warned: str | None = None  # "15,5" thresholds already announced
    auto_submitted: bool = False
    submitted_at: datetime | None = None
    dictionary_json: str | None = None  # recogniser dictionary seeded at /exam/start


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
    engine: str | None = None  # "wispr" | "browser" | "typed" | "upload"
    engine_text: str | None = None  # recogniser output as received (== verbatim_text)
    detected_language: str | None = None
    final_text: str | None = None  # what the candidate confirmed (set on confirm)
    attempt: int = 1  # 1 = first answer to this question, 2 = after one redo, ...
    confirmed_at: datetime | None = None
    repair_text: str | None = None  # optional LLM suggestion; offered, never auto-applied


class TraceEvent(SQLModel, table=True):
    """One agent turn: intent -> action -> verification -> result."""
    id: int | None = Field(default=None, primary_key=True)
    session_id: int = Field(foreign_key="examsession.id", index=True)
    turn: int
    ts: datetime = Field(default_factory=_now)
    heard: str | None = None
    intent: str | None = None
    path: str = "rules"  # rules | llm
    action: str | None = None
    verified: bool = True
    verification: str | None = None
    result: str | None = None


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
                      "points_json": "VARCHAR", "engine": "VARCHAR", "engine_text": "VARCHAR",
                      "detected_language": "VARCHAR", "final_text": "VARCHAR",
                      "attempt": "INTEGER NOT NULL DEFAULT 1", "confirmed_at": "DATETIME",
                      "repair_text": "VARCHAR"},
           "question": {"options_json": "VARCHAR", "skipped": "BOOLEAN NOT NULL DEFAULT 0"},
           "examsession": {"locked": "BOOLEAN NOT NULL DEFAULT 0",
                           "current": "INTEGER NOT NULL DEFAULT 0",
                           "reviewing": "BOOLEAN NOT NULL DEFAULT 0",
                           "pending_answer_id": "INTEGER",
                           "dictating_answer_id": "INTEGER", "token": "VARCHAR",
                           "candidate_id": "VARCHAR", "candidate_key": "VARCHAR",
                           "allowed_seconds": "INTEGER NOT NULL DEFAULT 3600",
                           "warned": "VARCHAR", "auto_submitted": "BOOLEAN NOT NULL DEFAULT 0",
                           "submitted_at": "DATETIME", "dictionary_json": "VARCHAR"}}
    with eng.begin() as conn:
        for table, cols in new.items():
            have = {r[1] for r in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            for col, ddl in cols.items():
                if col not in have:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
        # One session per candidate and per token, enforced by the database.
        conn.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS ux_session_candidate "
                             "ON examsession(candidate_key)")
        conn.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS ux_session_token "
                             "ON examsession(token)")


def ensure_unlocked(db, question_id):
    """404 if the question is missing, 409 if its exam session is submitted."""
    q = db.get(Question, question_id)
    if q is None:
        raise HTTPException(404, "Question not found.")
    s = db.get(ExamSession, q.session_id)
    if s is not None and s.locked:
        raise HTTPException(409, "Exam is submitted and locked.")
    return q


def authed(db, request, path_token=None):
    """The caller's session, with the clock enforced (auto-submit at zero)."""
    from app import timer
    s = session_for(db, request, path_token)
    timer.enforce(db, s)
    return s


def own_question(db, s, question_id):
    q = db.get(Question, question_id) if 1 <= question_id <= 2**31 - 1 else None
    if q is None or q.session_id != s.id:  # same answer as missing: no enumeration
        raise HTTPException(404, "Question not found.")
    return q


def own_answer(db, s, answer_id):
    a = db.get(Answer, answer_id) if 1 <= answer_id <= 2**31 - 1 else None
    if a is None or db.get(Question, a.question_id).session_id != s.id:
        raise HTTPException(404, "Answer not found.")
    return a


def read_wav(data):
    """Validate 16 kHz WAV bytes; return (frames, channels, width)."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            rate, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
            frames = w.readframes(w.getnframes())
    except (wave.Error, EOFError):
        raise HTTPException(400, "Audio must be a valid WAV file.")
    if rate != 16000:
        raise HTTPException(400, f"WAV must be 16kHz, got {rate}Hz.")
    return frames, ch, sw


def save_audio(data):
    """Validate and store a WAV; return (path, sha256)."""
    if len(data) > MAX_AUDIO:
        raise HTTPException(413, "Audio too large (max 25 MB).")
    read_wav(data)
    p = audio_dir() / f"{uuid.uuid4().hex}.wav"
    p.write_bytes(data)
    return str(p), hashlib.sha256(data).hexdigest()


def append_audio(a, data):
    """Join another utterance onto an answer's audio (point-wise dictation)."""
    if not a.raw_audio_path or not Path(a.raw_audio_path).is_file():
        a.raw_audio_path, a.audio_sha256 = save_audio(data)
        return
    new, ch, sw = read_wav(data)
    old = Path(a.raw_audio_path).read_bytes()
    oldf, _, _ = read_wav(old)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(ch); w.setsampwidth(sw); w.setframerate(16000)
        w.writeframes(oldf + new)
    joined = buf.getvalue()
    if len(joined) > MAX_AUDIO:
        return  # keep what we have rather than fail the answer
    Path(a.raw_audio_path).write_bytes(joined)
    a.audio_sha256 = hashlib.sha256(joined).hexdigest()


def set_engine(a, text, engine, lang=None):
    """Record recogniser output exactly as received (both columns)."""
    a.verbatim_text = a.engine_text = text
    a.engine, a.detected_language = engine, lang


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
       "confirm", "confirmed", "lock", "lock it", "हाँ", "हां", "हा", "ठीक है", "कन्फर्म"}
NO = {"nahi", "nahin", "na", "galat", "badlo", "no", "repeat", "redo", "dobara", "dobaara",
      "नहीं", "नही", "ना", "गलत", "बदलो", "दोबारा"}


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


@router.post("/question")
def create_question(q: QuestionIn, request: Request):
    """Add a question to the caller's own session (credentials required)."""
    with Session(engine()) as db:
        s = authed(db, request)
        if s.locked:
            raise HTTPException(409, "Exam is submitted and locked.")
        row = Question(session_id=s.id, number=q.number, prompt_text=q.prompt_text)
        db.add(row); db.commit(); db.refresh(row)
        return row


def _attempts(db, question_id):
    return len(db.exec(select(Answer.id).where(Answer.question_id == question_id)).all()) + 1


@router.post("/answer")
async def create_answer(request: Request, question_id: int = Form(...),
                        transcript: str | None = Form(None),
                        audio: UploadFile | None = File(None)):
    """Store a new Answer row. Redo = call again; older rows are never touched."""
    with Session(engine()) as db:
        s = authed(db, request)  # credentials first, then input checks
        check_text(transcript)
        if not (transcript and transcript.strip()) and audio is None:
            raise HTTPException(400, "Provide a transcript and/or a 16kHz WAV file.")
        data = await audio.read(MAX_AUDIO + 1) if audio is not None else None
        q = own_question(db, s, question_id)
        ensure_unlocked(db, q.id)
        path = sha = None
        if data is not None:
            path, sha = save_audio(data)
        # transcript is stored exactly as received: no cleaning of any kind.
        a = Answer(question_id=q.id, raw_audio_path=path, audio_sha256=sha,
                   attempt=_attempts(db, q.id))
        set_engine(a, transcript, "upload" if data is not None else "typed")
        db.add(a); db.commit(); db.refresh(a)
        return a


@router.get("/answer/{answer_id}")
def read_back(answer_id: int, request: Request):
    with Session(engine()) as db:
        s = authed(db, request)
        return own_answer(db, s, answer_id)


@router.get("/answer/{answer_id}/audio")
def answer_audio(answer_id: int, request: Request):
    """The raw audio kept for audit."""
    with Session(engine()) as db:
        a = own_answer(db, authed(db, request), answer_id)
        if not a.raw_audio_path or not Path(a.raw_audio_path).is_file():
            raise HTTPException(404, "No audio for this answer.")
        return FileResponse(a.raw_audio_path, media_type="audio/wav")


@router.get("/question/{question_id}/answers")
def answers_for(question_id: int, request: Request):
    with Session(engine()) as db:
        s = authed(db, request)
        q = own_question(db, s, question_id)
        return db.exec(select(Answer).where(Answer.question_id == q.id)
                       .order_by(Answer.id)).all()


@router.post("/answer/{answer_id}/parse")
def parse_answer(answer_id: int, request: Request):
    """Derive notation from verbatim_text into separate fields (null if unparseable)."""
    with Session(engine()) as db:
        a = own_answer(db, authed(db, request), answer_id)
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
def confirm(answer_id: int, request: Request, reply: str = Form(...)):
    with Session(engine()) as db:
        a = own_answer(db, authed(db, request), answer_id)
        ensure_unlocked(db, a.question_id)
        kind = classify(reply)
        if kind == "yes":
            a.confirmed, a.confirmed_at = True, _now()
            a.final_text = a.final_text or a.verbatim_text
            db.add(a); db.commit()
        return {"answer_id": answer_id, "confirmed": a.confirmed,
                "redo": kind == "no", "understood": kind is not None}
