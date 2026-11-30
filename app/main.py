import io
import wave
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session

from app import llm, wispr
from app.capture import authed, check_text, engine
from app.capture import router as capture_router
from app.diagram import router as diagram_router
from app.flow import router as flow_router
from app.paper import router as paper_router

STATIC = Path(__file__).parent / "static"

app = FastAPI(title="voice-exam-assistant")
app.include_router(capture_router)
app.include_router(flow_router)
app.include_router(diagram_router)
app.include_router(paper_router)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.exception_handler(OverflowError)
async def _too_big(request, exc):
    return JSONResponse({"detail": "Number too large."}, status_code=422)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/paper")
def paper_page():
    return FileResponse(STATIC / "paper.html")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/config")
def config():
    """Which recogniser is active. Never returns a key."""
    w = wispr.configured()
    return {"wispr_key_set": w, "engine": "wispr" if w else "browser", "llm_enabled": llm.enabled()}


@app.post("/intake")
async def intake(request: Request, transcript: str | None = Form(None),
                 audio: UploadFile | None = File(None)):
    check_text(transcript)
    if transcript and transcript.strip():
        return {"received": True, "transcript": transcript.strip()}
    if audio is None:
        raise HTTPException(400, "Provide a transcript or a 16kHz WAV file.")
    data = await audio.read()
    try:
        with wave.open(io.BytesIO(data)) as w:
            rate, secs = w.getframerate(), w.getnframes() / w.getframerate()
    except (wave.Error, EOFError, ZeroDivisionError):
        raise HTTPException(400, "Audio must be a valid WAV file.")
    if rate != 16000:
        raise HTTPException(400, f"WAV must be 16kHz, got {rate}Hz.")
    if wispr.configured():
        with Session(engine()) as db:  # the Wispr quota is only spent for a real session
            authed(db, request)
        try:
            r = wispr.transcribe(data)
        except wispr.WisprError as e:
            raise HTTPException(502, f"Transcription failed: {e}")
        return {"received": True, "transcript": r["text"], "language": r["language"],
                "audio_seconds": round(secs, 2), "engine": "wispr"}
    return {"received": True, "transcript": None, "audio_seconds": round(secs, 2),
            "note": "Speech-to-text key not set; use browser speech or send text."}
