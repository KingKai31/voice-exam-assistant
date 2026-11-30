import json
import sys
import wave
from pathlib import Path

import pytest

from app.stats import bootstrap_ratio, wilson
from eval import real
from tests.test_capture import wav

ROOT = Path(__file__).parent.parent


def make_clips(tmp_path, rows, with_audio=True):
    lines = []
    for i, r in enumerate(rows):
        r = {"id": f"u{i}", **r}
        if with_audio:
            (tmp_path / f"u{i}.wav").write_bytes(wav())
            r["audio"] = f"u{i}.wav"
        lines.append(json.dumps(r, ensure_ascii=False))
    m = tmp_path / "manifest.jsonl"
    m.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return m


def test_wilson_known_values():
    lo, hi = wilson(50, 100)
    assert (round(lo, 3), round(hi, 3)) == (0.404, 0.596)
    assert wilson(0, 0) == (0.0, 0.0)
    lo, hi = wilson(0, 10)
    assert lo == 0.0 and 0.25 < hi < 0.31


def test_bootstrap_ci_brackets_point_estimate():
    pairs = [(1, 10)] * 20 + [(0, 10)] * 20
    lo, hi = bootstrap_ratio(pairs)
    assert lo < 0.05 < hi and 0 <= lo and hi <= 0.1


def test_real_eval_with_mocked_recogniser(tmp_path):
    m = make_clips(tmp_path, [{"text": "the sun rises in the east"},
                              {"text": "x square plus two x"},
                              {"text": "main ghar jaa raha hoon"}])
    said = {"u0": "The sun rises in the east.", "u1": "x square plus two", "u2": "mein ghar ja raha hoon"}
    res = real.run(real.load_manifest(m), engine="wispr",
                   recogniser=lambda audio, row: said[row["id"]])
    assert res["utterances"] == 3 and res["ref_words"] == 6 + 5 + 5
    assert res["word_errors"] == 1 + 2  # one deleted word; "mein" and "ja" differ
    assert res["ready"] == 1 and res["ready_pct"] == pytest.approx(1 / 3)
    assert res["wer"] == pytest.approx(3 / 16)
    lo, hi = res["ready_ci_wilson"]
    assert 0 < lo < 1 / 3 < hi < 1
    out = real.render(res, "unit test")
    assert "WER" in out and "Ready-to-send" in out and "Wilson" in out and "bootstrap" in out


def test_manifest_engine_uses_recorded_text(tmp_path):
    m = make_clips(tmp_path, [{"text": "hello world", "engine_text": "hello word"}], with_audio=False)
    res = real.run(real.load_manifest(m), engine="manifest")
    assert res["word_errors"] == 1 and res["ready"] == 0


def test_active_engine_falls_back_without_key(tmp_path, monkeypatch):
    monkeypatch.delenv("WISPR_API_KEY", raising=False)
    m = make_clips(tmp_path, [{"text": "a b", "engine_text": "a b"}])
    assert real.run(real.load_manifest(m))["engine"] == "manifest"
    m2 = make_clips(tmp_path, [{"text": "a b"}])
    with pytest.raises(real.EvalError):
        real.run(real.load_manifest(m2))  # no key and no engine_text: refuse, never invent a number


def test_manifest_without_reference_is_rejected(tmp_path):
    m = make_clips(tmp_path, [{"text": ""}])
    with pytest.raises(real.EvalError):
        real.load_manifest(m)


def test_cli_writes_report(tmp_path, monkeypatch):
    monkeypatch.delenv("WISPR_API_KEY", raising=False)
    m = make_clips(tmp_path, [{"text": "one two three", "engine_text": "one two three"},
                              {"text": "four five", "engine_text": "four six"}])
    out = tmp_path / "r.md"
    res = real.main([str(m), "--engine", "manifest", "--out", str(out), "--source", "unit"])
    assert res["word_errors"] == 1 and "Source: unit" in out.read_text(encoding="utf-8")


def test_clip_script_resamples_to_16k_mono(tmp_path):
    np = pytest.importorskip("numpy")
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import fetch_indian_speech as f
    finally:
        sys.path.pop(0)
    data = f.to_wav16(np.sin(np.linspace(0, 50, 8000)), 8000)
    with wave.open(__import__("io").BytesIO(data)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
        assert abs(w.getnframes() - 16000) <= 2
    d = tmp_path / "loc"; d.mkdir()
    (d / "a.wav").write_bytes(wav()); (d / "a.txt").write_text("hello", encoding="utf-8")
    out = tmp_path / "out"; out.mkdir()
    rows = f.from_local(d, out)
    assert rows[0]["text"] == "hello" and (out / "a.wav").is_file()
