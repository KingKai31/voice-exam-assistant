# STATE

## Last done
Live status panel: GET /exam/{id}/status (per question number/type/status in current|confirmed|answered-unconfirmed|skipped|unanswered, plus counts and summary like "2 of 6 done, 1 skipped"). Plain table on the main screen refreshes after every reply. Read-only over existing session state; no answer/parse changes. "Skipped" = unanswered and before the current question (no skip state is stored). Voice announce on navigation not added: the existing spoken reply already reads the new question. 145 tests pass; Docker unverified here.

## Next step
Author: run `docker compose up --build` and `make smoke` locally; UI styling comes later; see eval/RISKS.md.
