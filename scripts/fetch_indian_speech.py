"""Build an eval manifest from a public Indian-speech set, or from your own clips.

  # Hugging Face (needs `pip install datasets soundfile numpy` and HF_TOKEN; accept
  # the dataset terms on its page first):
  python scripts/fetch_indian_speech.py hf --dataset ai4bharat/Svarah --n 150 --out clips/
  python scripts/fetch_indian_speech.py hf --dataset ai4bharat/Lahaja --n 150 --out clips/

  # Your own recordings: a folder holding name.wav + name.txt (human transcript):
  python scripts/fetch_indian_speech.py local --dir my_clips --out clips/

Writes clips/*.wav (16 kHz mono) and clips/manifest.jsonl for `python -m eval.real`.

Sources and licences (check the dataset card before use or redistribution; the
clips are NOT committed to this repository):
- AI4Bharat Svarah: Indian-accented English read/spoken by ~120 speakers, CC BY 4.0.
- AI4Bharat Lahaja: Hindi, many speakers and accents, CC BY 4.0.
Column names differ between releases; the script picks the first audio column and the
first of text/transcript/sentence/verbatim/normalized present, and fails loudly otherwise.
"""
import argparse
import io
import json
import os
import sys
import wave
from pathlib import Path

TEXT_KEYS = ("text", "transcript", "sentence", "verbatim", "normalized", "transcription")


def to_wav16(samples, rate):
    """float/int sample sequence at `rate` -> 16 kHz mono 16-bit WAV bytes (linear resample)."""
    import numpy as np
    x = np.asarray(samples, dtype="float32")
    if x.ndim > 1:
        x = x.mean(axis=1)
    if x.size and np.abs(x).max() > 1.5:  # int16-scaled input
        x = x / 32768.0
    if rate != 16000 and x.size:
        t = np.linspace(0, x.size - 1, int(x.size * 16000 / rate))
        x = np.interp(t, np.arange(x.size), x)
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(pcm)
    return b.getvalue()


def pick_text(row):
    for k in TEXT_KEYS:
        if isinstance(row.get(k), str) and row[k].strip():
            return row[k].strip()
    raise SystemExit(f"no transcript column found in {sorted(row)}; edit TEXT_KEYS")


def from_hf(dataset, n, out, split, token):
    from datasets import load_dataset  # optional dependency, not in requirements.txt
    ds = load_dataset(dataset, split=split, streaming=True, token=token)
    rows = []
    for i, row in enumerate(ds):
        if i >= n:
            break
        col = next((k for k, v in row.items() if isinstance(v, dict) and "array" in v), None)
        if col is None:
            raise SystemExit(f"no audio column in {sorted(row)}")
        a = row[col]
        name = f"{dataset.split('/')[-1].lower()}_{i:04d}"
        (out / f"{name}.wav").write_bytes(to_wav16(a["array"], a["sampling_rate"]))
        rows.append({"id": name, "audio": f"{name}.wav", "text": pick_text(row),
                     "lang": "hi" if "lahaja" in dataset.lower() else "en", "source": dataset})
    return rows


def from_local(folder, out):
    rows = []
    for wavp in sorted(Path(folder).glob("*.wav")):
        txt = wavp.with_suffix(".txt")
        if not txt.is_file():
            continue
        with wave.open(str(wavp)) as w:
            if w.getframerate() != 16000 or w.getnchannels() != 1:
                raise SystemExit(f"{wavp.name}: must be 16 kHz mono")
        (out / wavp.name).write_bytes(wavp.read_bytes())
        rows.append({"id": wavp.stem, "audio": wavp.name, "text": txt.read_text(encoding="utf-8").strip(),
                     "source": "local"})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    h = sub.add_parser("hf"); h.add_argument("--dataset", required=True)
    h.add_argument("--n", type=int, default=150); h.add_argument("--split", default="test")
    h.add_argument("--out", default="clips")
    l = sub.add_parser("local"); l.add_argument("--dir", required=True); l.add_argument("--out", default="clips")
    a = ap.parse_args(argv)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    if a.mode == "hf":
        token = os.getenv("HF_TOKEN")
        if not token:
            sys.exit("Set HF_TOKEN (and accept the dataset terms on huggingface.co first).")
        rows = from_hf(a.dataset, a.n, out, a.split, token)
    else:
        rows = from_local(a.dir, out)
    if not rows:
        sys.exit("no clips written")
    (out / "manifest.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
                                        encoding="utf-8")
    print(f"wrote {len(rows)} clips + manifest.jsonl to {out}/")


if __name__ == "__main__":
    main()
