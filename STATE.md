# STATE

## Last done
Fixed a false self-check failure ("no answer row") on instantly locked MCQ answers: the check now verifies the saved, locked row. 387 tests pass. Committed on branch fix-mcq-self-check. Demo video re-recorded with the fix.

Earlier:
Added .env.example (WISPR_API_KEY, LLM_API_KEY, EXAM_BASE_MINUTES, COMPENSATORY_MIN_PER_HOUR; all optional, blank).

Previously:
MCQ: choose() ignores filler, matches option text, resolves ordinal/cardinal clashes, None only on zero/conflicting options; MCQ answers lock immediately (no yes/no), a new option replaces; pending non-MCQ answers are replaced by a fresh answer (re-ask only if unusable). TTS speaks sentence-sized chunks, keep-alive every 5s. 386 tests pass.

Earlier:
Session (fix-responsive-ui + math): restored accessible math on the responsive layout. Math/numerical/chemistry answers render via local KaTeX (htmlAndMathml, mhchem, render-a11y-string in app/static/vendor/katex) in role="math" with spoken aria-label and a "heard as:" line; app/mathspeak.py builds the spoken form; flow auto-parses spoken math (mathparse). Candidate ID optional (blank -> guest-xxxxxxxx). Responsive shell, bundled Sora/Fraunces and English voice default kept; no external requests.

Previous:
Integrated the voice-warmth branch and the credibility branch onto main (branch integrate-all). Warm spoken copy and the phonetic SPOKEN_NAME ("Swar Lekh") from voice-ux stay; so do app/nlu.py multilingual commands, app/i18n.py prompts, diagram-by-voice and the Q7 diagram sample. On top of that: UUID session tokens on every route, one session per candidate (candidate ID field), compensatory timer with 15/5/1 warnings and server auto-submit, resume on reload, whole-answer read-back ("Here's your full answer, exactly as I heard it ... Shall I keep it? Say yes or confirm"), agent step-trace panel, server-side Wispr path with the Engine badge and 16 kHz WAV capture (keyless browser fallback), audio + sha256 + engine text + final text per answer, audit endpoint, real-audio eval tooling (`python -m eval.real`). The rigged "7 of 22" headline and synthetic WER row stay deleted. Conflicts were in app/flow.py, app/paper.py, app/static/paper.html, tests and STATE.md; the `/say` turn now runs main's nlu/diagram logic inside the credibility trace/audio wrapper. 360 tests pass (main 329, minus 1 deliberately dropped test of the deleted cleaning metric, plus 32 new credibility tests). App boots with no keys (`make smoke`); headless browser smoke OK.

## Next step
Author: try a real mic in Chrome; try a real mic in Chrome; run `python -m eval.real` on real clips and put the numbers in eval/results.md; test with a real WISPR_API_KEY (field names unverified); decide the invigilator reset for lost tokens. Gaps: aria-label uses the server spoken form (renderA11yString output is comma-chopped and fails on \\vphantom), kept only as fallback; spoken math is English in all languages; resume/timer/trace strings are English except resume, diagram read-back stays English.
