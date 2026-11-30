# RISKS (INTERNAL, never shown to judges)

Honest remaining weaknesses after the Session 7 red-team.

## Not verified
- Docker image was never built or run in the dev sandbox (no Docker). Only audited; `make smoke` runs the same uvicorn entrypoint outside Docker.
- Browser speech (mic, TTS, Hindi voices) was never tested in a real browser; works only in Chromium-class browsers with mic permission over localhost/HTTPS.
- Wispr transcription is implemented from the brief's schema but never run against the live service (docs host unreachable, no key); tested with a mock server only. Fields may need adjusting.
- Mic capture and the Wispr-mode silence detector were exercised only in headless Chromium with a fake audio device, not with real speech or real classroom noise.

## Product limits
- eval/results.md holds regression unit checks on author-written cases, not accuracy. No real-audio WER has been measured; eval.real and the clip scripts exist but have not been run on a real dataset.
- A command word alone ("next", "agla", "submit") is always a command. To answer with that word the student must say it inside a sentence ("the answer is next").
- Math parser is a closed grammar: unknown phrasing returns null (no guess). Ambiguities like "do by teen" vs "do bye teen" depend on the ASR spelling.
- Diagrams: series circuits only, max 12 graph values, max 6 circuit parts, no diagonals/chords, no negative graph values. Lowercase single-letter "a" is a label only when a number follows.
- Sessions are UUID bearer tokens; there is no login, so identity is a self-typed candidate ID and a lost token means an invigilator must reset the record (no admin tool yet). Retakes are blocked per candidate ID, so a candidate can still start under another ID.
- Compensatory time applies to everyone; eligibility is not modelled.
- Confirm/redo audio and keyboard-typed text are not stored as audio; only answer utterances are.
- No rate limiting. Input is size-capped (10k chars text, 25 MB audio) but a flood of requests is not throttled.
- SQLite file in a bind-mounted ./db; concurrent heavy use is untested.
- The verbatim-vs-cleaned point is a design argument; no measurement exists.
