# STATE

## Last done
Session (fix-responsive-ui, paper.html + vendor/fonts only): app-shell layout (100dvh header / centered card / right agent panel / docked toolbar), tablet+mobile drawer and settings menu, styled selects, Sora+Fraunces bundled locally (Google Fonts removed), English voice defaults to en-US/en-GB (not en-IN), welcome note sr-only. 360 tests pass.

Previous:
Session (fix-tts-polish2, paper.html only, no server changes): speakSeq now speaks one utterance per passage (paragraph-only chunks, 80 ms gap), rate .95 / pitch 1.02, no cancel-based watchdog (rate-aware fallback timer only), 8 s resume keep-alive, voices awaited before first speak, near-silent warm-up on Begin. CSS: spacing/type tokens, shared focus ring and control sizing, reserved heights, 360px layout rules. 360 tests pass; headless check at 360 and 1280 px: no overflow, no JS errors. Real-voice narration not testable headless.

Previous:
Integrated the voice-warmth branch and the credibility branch onto main (branch integrate-all). Warm spoken copy and the phonetic SPOKEN_NAME ("Swar Lekh") from voice-ux stay; so do app/nlu.py multilingual commands, app/i18n.py prompts, diagram-by-voice and the Q7 diagram sample. On top of that: UUID session tokens on every route, one session per candidate (candidate ID field), compensatory timer with 15/5/1 warnings and server auto-submit, resume on reload, whole-answer read-back ("Here's your full answer, exactly as I heard it ... Shall I keep it? Say yes or confirm"), agent step-trace panel, server-side Wispr path with the Engine badge and 16 kHz WAV capture (keyless browser fallback), audio + sha256 + engine text + final text per answer, audit endpoint, real-audio eval tooling (`python -m eval.real`). The rigged "7 of 22" headline and synthetic WER row stay deleted. Conflicts were in app/flow.py, app/paper.py, app/static/paper.html, tests and STATE.md; the `/say` turn now runs main's nlu/diagram logic inside the credibility trace/audio wrapper. 360 tests pass (main 329, minus 1 deliberately dropped test of the deleted cleaning metric, plus 32 new credibility tests). App boots with no keys (`make smoke`); headless browser smoke OK.

## Next step
Author: `docker compose up --build`; try a real mic in Chrome; run `python -m eval.real` on real clips and put the numbers in eval/results.md; test with a real WISPR_API_KEY (field names unverified); decide the invigilator reset for lost tokens. Gaps: resume/timer/trace strings are English except resume, diagram read-back stays English.
