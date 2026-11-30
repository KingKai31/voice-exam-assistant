"""Real-audio evaluation: run recorded clips through the active recogniser and
score the output against human transcripts.

    python -m eval.real clips/manifest.jsonl [--engine active|wispr|manifest] [--limit N]

manifest.jsonl, one JSON object per line:
    {"id": "u1", "audio": "u1.wav", "text": "<human reference>",
     "engine_text": "<optional: text a recogniser already produced>", "lang": "en"}
`audio` is relative to the manifest; WAV must be 16 kHz mono.

Engines
- wispr:    send each clip to Wispr (needs WISPR_API_KEY).
- manifest: score the `engine_text` already in the manifest, e.g. browser-engine
            text exported from a real session with scripts/export_clips.py.
- active:   wispr if a key is set, else manifest (the same choice the app makes).

Reported: corpus WER with a bootstrap 95% CI (resampling utterances), the
word-error proportion with a Wilson 95% interval (optimistic: errors cluster
within utterances), and ready-to-send % = utterances whose engine text matches
the human text exactly after normalisation (i.e. no edit would be needed), with
a Wilson 95% interval. Text is lowercased and punctuation dropped before scoring.
"""
import argparse
import json
import sys
from pathlib import Path

from app import wispr
from app.stats import bootstrap_ratio, wilson
from eval.metrics import norm, utterance_errors

HERE = Path(__file__).parent


class EvalError(Exception):
    pass


def load_manifest(path):
    path = Path(path)
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        r = json.loads(line)
        if not r.get("text", "").strip():
            raise EvalError(f"{path.name} line {n}: missing human reference text")
        r["_audio"] = path.parent / r["audio"] if r.get("audio") else None
        rows.append(r)
    if not rows:
        raise EvalError("manifest is empty")
    return rows


def _wispr_recognise(wav_bytes, row):
    return wispr.transcribe(wav_bytes)["text"]


def run(rows, engine="active", recogniser=None, limit=None):
    """Score rows. `recogniser(wav_bytes, row) -> text` is injectable (tests)."""
    if engine == "active":
        engine = "wispr" if (recogniser or wispr.configured()) else "manifest"
    rows = rows[:limit] if limit else rows
    per = []
    for r in rows:
        if engine == "manifest":
            if r.get("engine_text") is None:
                raise EvalError(f"{r.get('id')}: no engine_text and no recogniser available "
                                "(set WISPR_API_KEY or use a manifest with engine_text)")
            hyp = r["engine_text"]
        else:
            if r["_audio"] is None or not r["_audio"].is_file():
                raise EvalError(f"{r.get('id')}: audio file missing")
            hyp = (recogniser or _wispr_recognise)(r["_audio"].read_bytes(), r)
        errs, words = utterance_errors(r["text"], hyp)
        per.append({"id": r.get("id"), "ref": r["text"], "hyp": hyp, "errs": errs, "words": words,
                    "exact": norm(r["text"]) == norm(hyp), "lang": r.get("lang")})
    return summarise(per, engine)


def summarise(per, engine):
    errs, words = sum(p["errs"] for p in per), sum(p["words"] for p in per)
    ready = sum(p["exact"] for p in per)
    w_lo, w_hi = bootstrap_ratio([(p["errs"], p["words"]) for p in per])
    e_lo, e_hi = wilson(errs, words)
    r_lo, r_hi = wilson(ready, len(per))
    return {"engine": engine, "utterances": len(per), "ref_words": words, "word_errors": errs,
            "wer": errs / words if words else 0.0, "wer_ci_bootstrap": (w_lo, w_hi),
            "wer_ci_wilson": (e_lo, e_hi), "ready": ready, "ready_pct": ready / len(per),
            "ready_ci_wilson": (r_lo, r_hi), "per_utterance": per}


def render(res, source="(unspecified)"):
    pct = lambda x: f"{100 * x:.1f}%"
    ci = lambda t: f"{pct(t[0])} to {pct(t[1])}"
    return "\n".join([
        "# Real-audio results", "",
        f"Source: {source}", f"Engine: {res['engine']}",
        f"Utterances: {res['utterances']}; reference words: {res['ref_words']}", "",
        "| Metric | Value | 95% CI |", "|---|---|---|",
        f"| WER | {pct(res['wer'])} | {ci(res['wer_ci_bootstrap'])} (bootstrap over utterances) |",
        f"| Word-error proportion | {res['word_errors']}/{res['ref_words']} | "
        f"{ci(res['wer_ci_wilson'])} (Wilson; optimistic, errors cluster) |",
        f"| Ready-to-send | {res['ready']}/{res['utterances']} = {pct(res['ready_pct'])} | "
        f"{ci(res['ready_ci_wilson'])} (Wilson) |", "",
        "Ready-to-send here = engine text equals the human transcript after lowercasing and "
        "dropping punctuation. In a live exam the equivalent is the audit endpoint's "
        "accepted_first_time figure.", ""])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m eval.real")
    ap.add_argument("manifest")
    ap.add_argument("--engine", choices=["active", "wispr", "manifest"], default="active")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--source", default="local manifest")
    ap.add_argument("--out", default=str(HERE / "real_results.md"))
    a = ap.parse_args(argv)
    try:
        res = run(load_manifest(a.manifest), a.engine, limit=a.limit)
    except (EvalError, wispr.WisprError) as e:
        sys.exit(f"eval.real: {e}")
    text = render(res, a.source)
    Path(a.out).write_text(text, encoding="utf-8")
    print(text)
    return res


if __name__ == "__main__":
    main()
