# STATE

## Last done
Session 7: red-team and hardening, no new features. Fuzzed every endpoint (garbage, empty, 200k chars, injection, huge ids, bad WAV): only crashes were integer overflow on huge ids/question number; fixed (422/404). Added caps (10k chars text, 25 MB audio), blank-answer rejection, DB dir auto-create, pinned requirements (+requirements-dev.txt), .dockerignore, Docker HEALTHCHECK, `make smoke` (scripts/smoke.py boots keyless, checks /health, /, /config). Diagram fixes: single-letter Hinglish labels ("A ek") and "two resistors". Spoken input is data only (no eval/exec/subprocess in app; SVG text escaped). eval/RISKS.md lists remaining weaknesses (internal). 141 tests pass; Docker itself not buildable here, so unverified.

## Next step
Author: run `docker compose up --build` and `make smoke` locally; see eval/RISKS.md.
