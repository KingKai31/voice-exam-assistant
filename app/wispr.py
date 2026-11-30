"""Server-side Wispr Flow transcription (WebSocket). The key never reaches the browser.

Flow per utterance: connect -> {"type":"auth","access_token",language,context}
-> {"type":"append","audio_packets":{...}} per 1 s packet -> {"type":"commit"}
-> read messages until one with body.text and final=true.

Built from the public API description (api-docs.wisprflow.ai: auth with
access_token, language list, context.app, dictionary_context,
context.textbox_contents.before_text, audio_packets, commit, body.text /
detected_language / final). The docs host was not reachable when this was
written, so field names are UNVERIFIED against the live service: run
`python -m eval.real --engine wispr` with a real key before relying on it.
Everything network-facing goes through `_connect`, which tests replace.
"""
import array
import asyncio
import base64
import io
import json
import math
import os
import wave

URL = os.getenv("WISPR_WS_URL", "wss://platform-api.wisprflow.ai/api/v1/dash/ws")
APP = {"name": "voice-exam-assistant", "type": "other"}
LANGS = ["en", "hi"]
PACKET_SECONDS = 1.0
TIMEOUT = 20.0
COMMAND_WORDS = ["agla", "pichla", "dohrao", "jama karo", "jawaab suno", "haan", "nahi",
                 "confirm", "redo", "next point", "end answer", "skip"]
_STOP = set("the a an of in on at to is are was were be and or for with that this these those "
            "which what when where who how why from by as it its into than then there their "
            "your you write name explain solve one two three four give state".split())


class WisprError(Exception):
    pass


def key():
    return os.getenv("WISPR_API_KEY") or None


def configured():
    return bool(key())


def dictionary_for(paper, limit=120):
    """Dictionary seeded from the paper: question numbers, option texts, subject
    terms (longer content words from the prompts) and the spoken command words."""
    out, seen = [], set()

    def add(t):
        t = (t or "").strip()
        if t and t.lower() not in seen and len(out) < limit:
            seen.add(t.lower()); out.append(t)

    for w in COMMAND_WORDS:
        add(w)
    for q in paper.get("questions", []):
        add(f"question {q['number']}"); add(f"prashn {q['number']}")
        for o in q.get("options") or []:
            add(o["text"])
        for w in "".join(c if c.isalnum() else " " for c in q["prompt_text"]).split():
            if len(w) >= 5 and w.lower() not in _STOP and not w.isdigit():
                add(w)
    return out


def _wav_packets(wav_bytes, seconds=PACKET_SECONDS):
    """Split a 16 kHz mono 16-bit WAV into base64 WAV packets of `seconds` each."""
    with wave.open(io.BytesIO(wav_bytes)) as w:
        if w.getframerate() != 16000 or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise WisprError("Audio must be 16 kHz mono 16-bit WAV.")
        frames, step = w.readframes(w.getnframes()), int(16000 * seconds) * 2
    if not frames:
        raise WisprError("Empty audio.")
    packets, volume = [], []
    for i in range(0, len(frames), step):
        chunk = frames[i:i + step]
        buf = io.BytesIO()
        with wave.open(buf, "wb") as o:
            o.setnchannels(1); o.setsampwidth(2); o.setframerate(16000); o.writeframes(chunk)
        packets.append(base64.b64encode(buf.getvalue()).decode())
        s = array.array("h"); s.frombytes(chunk[:len(chunk) // 2 * 2])
        volume.append(round(math.sqrt(sum(x * x for x in s) / max(1, len(s))) / 32768, 4))
    return packets, volume


async def _connect(token):
    import websockets  # lazy: the app boots without the package or a key
    return await websockets.connect(f"{URL}?api_key=Bearer%20{token}", max_size=2**22)


async def _transcribe(wav_bytes, context):
    packets, volume = _wav_packets(wav_bytes)
    ws = await _connect(key())
    try:
        await ws.send(json.dumps({"type": "auth", "access_token": key(), "language": LANGS,
                                  "context": context}))
        for i, (p, v) in enumerate(zip(packets, volume)):
            await ws.send(json.dumps({"type": "append", "position": i, "audio_packets": {
                "packets": [p], "volume": [v], "packet_duration": PACKET_SECONDS,
                "audio_encoding": "wav", "byte_encoding": "base64"}}))
        await ws.send(json.dumps({"type": "commit", "total_packets": len(packets)}))
        while True:
            msg = json.loads(await asyncio.wait_for(ws.recv(), TIMEOUT))
            if msg.get("status") == "error" or msg.get("error"):
                raise WisprError(str(msg.get("error") or msg)[:200])
            body = msg.get("body") or {}
            if "text" in body and msg.get("final", True):
                return {"text": body["text"], "language": body.get("detected_language"),
                        "final": bool(msg.get("final", True))}
    finally:
        await ws.close()


def transcribe(wav_bytes, question_text="", dictionary=None):
    """Return {"text", "language", "final"} or raise WisprError. Blocking."""
    if not configured():
        raise WisprError("WISPR_API_KEY is not set.")
    context = {"app": APP, "dictionary_context": list(dictionary or []),
               "textbox_contents": {"before_text": question_text or "", "after_text": "",
                                    "selected_text": ""}}
    try:
        return asyncio.run(_transcribe(wav_bytes, context))
    except WisprError:
        raise
    except Exception as e:  # network, timeout, bad JSON, missing package
        raise WisprError(f"{type(e).__name__}: {str(e)[:160]}")
