import io
import os
import wave
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from app.capture import check_text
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
    return {"wispr_key_set": bool(os.getenv("WISPR_API_KEY"))}


@app.post("/intake")
async def intake(transcript: str | None = Form(None), audio: UploadFile | None = File(None)):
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
    # Server-side speech-to-text needs a key; none is configured yet.
    return {"received": True, "transcript": None, "audio_seconds": round(secs, 2),
            "note": "Speech-to-text key not set; use browser speech or send text."}
