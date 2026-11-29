# STATE

## Last done
MCQ flow (branch feature-mcq). Question gains options_json + skipped; Answer gains option_id (columns auto-added to old DBs). app/mcq.py maps spoken choices (option B, B, dusra/second, vikalp do, Devanagari) to option ids and detects skip (skip, chhod do, aage, I don't know). MCQ questions are read aloud with options ("Option A: ..."); a choice is stored verbatim plus option_id, read back as "You chose option B", then haan/nahi. Unclear or ambiguous choice re-asks and stores nothing. Skip marks the question "skipped" in review, stores no answer, logs, and moves on (MCQ only; text answers like "I don't know" are still stored verbatim). Sample paper now has 6 questions (2 synthetic MCQs). 169 tests pass; Docker not buildable here, so unverified.

## Next step
Author: run `docker compose up --build` and `make smoke` locally; try the MCQ questions (5 and 6) by voice in the browser.
