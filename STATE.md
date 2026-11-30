# STATE

## Last done
Credibility hardening. Server-side Wispr transcription (key never reaches the browser; mock-tested, live schema unverified), 16 kHz mono WAV capture in the browser with keyless Web Speech fallback, per-answer audio + sha256 + engine text + final text, Engine badge from /config. Real-audio eval (`python -m eval.real`, clip fetch/export scripts) with bootstrap and Wilson intervals; results.md now labels author-written unit checks as regression checks and the "7 of 22" headline is gone. Exam layer: compensatory timer with 15/5/1 warnings and server auto-submit, reload resume, whole-answer read-back and confirm, candidate id and audit endpoint. Security: UUID4 session token required on every session/question/answer route, one session per candidate, /question authenticated. Agent step-trace (intent, action, verification, result) logged and shown; optional LLM path, off by default. Tests green; headless browser smoke with a mock Wispr server passed.

## Next step
Author: run `python -m eval.real` on real clips (Svarah/Lahaja subset or recordings) and put the numbers in results.md; test with a real WISPR_API_KEY and fix any field-name mismatch; `docker compose up --build` (not buildable here); decide the invigilator reset flow for lost tokens.
