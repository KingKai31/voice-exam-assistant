# voice-exam-assistant

A voice-first exam assistant: students speak answers (Hindi or English) and the app captures the transcript.

## Run

```
git clone https://github.com/KingKai31/voice-exam-assistant.git
cd voice-exam-assistant
docker compose up --build
```

Open http://localhost:8000 (use Chrome or Edge for browser speech). Health check: http://localhost:8000/health

No keys are needed. Optional: set `WISPR_API_KEY` in your shell before `docker compose up`.

## Test

```
pip install -r requirements.txt pytest httpx
pytest
```
