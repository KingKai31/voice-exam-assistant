# RISKS (INTERNAL, never shown to judges)

Honest remaining weaknesses after the Session 7 red-team.

## Not verified
- Docker image was never built or run in the dev sandbox (no Docker). Only audited; `make smoke` runs the same uvicorn entrypoint outside Docker.
- Browser speech (mic, TTS, Hindi voices) was never tested in a real browser; works only in Chromium-class browsers with mic permission over localhost/HTTPS.
- Server-side speech-to-text is not implemented (no key); audio is stored but never transcribed.

## Product limits
- All eval numbers are on SYNTHETIC, hand-written data written by the authors; real student speech (accents, noise, ASR errors) will score lower. WER uses simulated hypotheses, not a real recogniser.
- A command word alone ("next", "agla", "submit") is always a command. To answer with that word the student must say it inside a sentence ("the answer is next").
- Math parser is a closed grammar: unknown phrasing returns null (no guess). Ambiguities like "do by teen" vs "do bye teen" depend on the ASR spelling.
- Diagrams: series circuits only, max 12 graph values, max 6 circuit parts, no diagonals/chords, no negative graph values. Lowercase single-letter "a" is a label only when a number follows.
- No auth, no per-student isolation: anyone reaching the port can read or write any session by id. Fine for a local demo, not for a shared host.
- Locking is per exam session in the database; a second /exam/start creates a new, unlocked session (retake loophole).
- No rate limiting. Input is size-capped (10k chars text, 25 MB audio) but a flood of requests is not throttled.
- SQLite file in a bind-mounted ./db; concurrent heavy use is untested.
- Cleaning-vs-verbatim headline depends on a simple cleaner and a rubric we wrote; a smarter engine would differ.
