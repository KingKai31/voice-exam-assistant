# STATE

## Last done
Integrated MCQ + live status panel (branch integrate-status). MCQ: options_json/skipped on Question, option_id on Answer, app/mcq.py maps spoken choices and detects skip; 6-question sample paper. Status: GET /exam/{id}/status (number/type/status current|confirmed|answered-unconfirmed|skipped|unanswered, counts, summary) plus a plain table on the main screen refreshed after every reply. Skipped now follows the stored Question.skipped flag. Docker not buildable here, so unverified.

## Next step
Author: run `docker compose up --build` and `make smoke` locally; try MCQ questions 5 and 6 by voice; UI styling comes later; see eval/RISKS.md.
