"""Optional LLM assist. OFF unless LLM_API_KEY is set; every call returns None on
any failure so the caller falls back to the deterministic rules.

Two uses, both advisory:
- resolve(): classify a short utterance the rules did not recognise as a command.
- repair(): propose a corrected reading of a likely recognition error. It is only
  OFFERED at read-back; the stored engine text is never changed by it.
"""
import json
import logging
import os
import urllib.request

log = logging.getLogger("exam")
URL = os.getenv("LLM_URL", "https://api.anthropic.com/v1/messages")
LABELS = ("next", "prev", "repeat", "read_answer", "submit", "yes", "no", "none")


def enabled():
    return bool(os.getenv("LLM_API_KEY"))


def _ask(system, user):
    body = json.dumps({"model": os.getenv("LLM_MODEL", "claude-haiku-5-5"), "max_tokens": 200,
                       "system": system, "messages": [{"role": "user", "content": user}]}).encode()
    req = urllib.request.Request(URL, body, {"content-type": "application/json",
                                             "x-api-key": os.environ["LLM_API_KEY"],
                                             "anthropic-version": "2023-06-01"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read())["content"][0]["text"].strip()


def resolve(text, pending=False):
    """Label for an utterance: a command, yes/no (when pending) or None."""
    if not enabled():
        return None
    try:
        out = _ask("Classify a spoken exam-assistant utterance (English/Hindi/Hinglish). Reply with one "
                   "word only: next, prev, repeat, read_answer, submit, yes, no, or none. Use none "
                   "unless the speaker is clearly giving that command; an exam answer is none.",
                   text[:300]).lower().strip(" .\n")
    except Exception as e:
        log.warning("llm resolve failed: %s", type(e).__name__)
        return None
    if out not in LABELS or out == "none":
        return None
    if out in ("yes", "no"):
        return out if pending else None
    return None if pending else out


def repair(text, question, dictionary):
    """Corrected reading of text if the LLM is confident it is a recognition error."""
    if not enabled() or not text.strip():
        return None
    try:
        out = _ask("You fix speech-recognition errors only (wrong homophones, split or merged words, "
                   "wrong subject terms). Never change meaning, add content or fix grammar. Reply with "
                   "the corrected text only, or exactly SAME if nothing needs fixing.",
                   f"Question: {question[:400]}\nTerms: {', '.join(dictionary[:40])}\nHeard: {text[:1500]}")
    except Exception as e:
        log.warning("llm repair failed: %s", type(e).__name__)
        return None
    return None if not out or out.upper() == "SAME" or out == text else out[:3000]
