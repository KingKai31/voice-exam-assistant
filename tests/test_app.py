import io
import wave

from fastapi.testclient import TestClient

from app.main import app

c = TestClient(app)


def wav(rate):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(b"\0\0" * rate)
    return b.getvalue()


def test_health():
    assert c.get("/health").json() == {"status": "ok"}


def test_index_and_no_key():
    assert "Record" in c.get("/").text
    assert c.get("/config").json()["wispr_key_set"] is False


def test_intake_text():
    r = c.post("/intake", data={"transcript": " two plus two "})
    assert r.json() == {"received": True, "transcript": "two plus two"}


def test_intake_wav():
    r = c.post("/intake", files={"audio": ("a.wav", wav(16000), "audio/wav")})
    assert r.status_code == 200 and r.json()["received"] is True


def test_intake_rejects_bad():
    assert c.post("/intake", files={"audio": ("a.wav", wav(8000), "audio/wav")}).status_code == 400
    assert c.post("/intake").status_code == 400
