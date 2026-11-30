# voice-exam-assistant

A voice-first exam assistant: students speak answers (Hindi or English) and the app captures the transcript.

## Run

```
git clone https://github.com/KingKai31/voice-exam-assistant.git
cd voice-exam-assistant
docker compose up --build
```

Open http://localhost:8000 (use Chrome or Edge for browser speech). Health check: http://localhost:8000/health

No keys are needed. The page is /paper; "Engine: Browser" in the header means the browser's speech recognition is used. Audio is still recorded (16 kHz mono WAV) and stored with its sha256 for audit.

## Configuration (all optional)

| Variable | Effect |
|---|---|
| `WISPR_API_KEY` | Server-side Wispr transcription ("Engine: Wispr"). The key stays on the server; the browser sends WAV audio to `/exam/{token}/transcribe`. |
| `LLM_API_KEY`, `LLM_MODEL` | Off by default. Lets an LLM classify unrecognised short commands and offer answer repairs; the rules run first and are the fallback, and each trace line records which path was used. Repairs are only offered at read-back, never applied silently. |
| `EXAM_BASE_MINUTES`, `COMPENSATORY_MIN_PER_HOUR` | Exam length (or `duration_minutes` in the paper file) plus compensatory time, default 20 min per hour. Candidates cannot change either. |

The Wispr client follows the schema in the brief (auth `access_token`, `language ["en","hi"]`, `context.app`, `dictionary_context`, `textbox_contents.before_text`, `audio_packets`, `commit`, `body.text`/`detected_language`/`final`). It is tested against a mock only: the API docs host was unreachable when it was written, so confirm field names with a real key (`python -m eval.real --engine wispr`).

## Exam session

- Start with a candidate ID. One session per candidate: a second start without that session's token is refused (409). The audit record (`/exam/{token}/audit`) shows the candidate ID, the three text columns per answer (raw audio + sha256, engine text, confirmed final text) and the accepted-first-time rate.
- The session is a UUID4 token, sent as `Authorization: Bearer` (kept in sessionStorage) or the HttpOnly `exam_token` cookie. Every session, question and answer route needs it; other candidates' ids return 401/403/404.
- Timer: base minutes + 20 min/hour compensatory (DEPwD/MoSJE written-exam guidelines under the RPwD Act 2016; confirm the current circular for your exam body). Spoken and visible warnings at 15, 5 and 1 minutes; the server auto-submits at zero.
- Reloading the page resumes the exact question, answers and clock from the server.
- Every answer is read back in full: "Here is your full answer: ... Say confirm to lock, or redo."
- Each turn shows intent, action, verification and result in the AGENT panel and at `/exam/{token}/trace`.

## Test

```
pip install -r requirements.txt pytest httpx
pytest
```

## Evaluation

`python -m eval` runs regression unit checks on author-written cases (not accuracy). Real accuracy needs real audio: see eval/README.md for `python -m eval.real`. No real-audio number has been measured yet.
