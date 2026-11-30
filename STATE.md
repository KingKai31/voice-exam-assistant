# STATE

## Last done
Session 8 (branch fix-tts-polish): front-end only, no server/flow changes. Speech output now one utterance per passage (queued, chunked only at paragraph breaks >3000 chars, 80ms gap), rate 0.95 / pitch 1.02, voice picked once after voiceschanged, near-silent warm-up on exam start, 8s Chrome resume keep-alive, rate-aware fallback timeout, no cancel() mid-speech. UI: CSS variable spacing/type scale, centered max-width responsive layout (360px+), unified buttons/inputs/cards/focus ring, reserved heights to avoid layout shift, styled loading/listening/error/empty states, reduced-motion kept. Note: the brief named paper.html/speakSeq; the repo's only page is app/static/index.html, so changes were applied there.

## Next step
Author: try narration in Chrome with real voices (not testable headless); run `docker compose up --build` and `make smoke`; see eval/RISKS.md.
