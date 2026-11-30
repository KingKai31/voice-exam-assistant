"""Export a live session's captured audio + engine text as an eval manifest.

  python scripts/export_clips.py --base http://localhost:8000 --token <session token> --out clips/

The session token is in the browser (sessionStorage "exam_token"). Each answer's raw
WAV is saved and listed with its engine_text; `text` is left empty for you to fill with
the human transcript before running `python -m eval.real clips/manifest.jsonl`.
"""
import argparse
import json
import urllib.request
from pathlib import Path


def get(url, token):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--token", required=True)
    ap.add_argument("--out", default="clips")
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    audit = json.loads(get(f"{a.base}/exam/{a.token}/audit", a.token))
    rows = []
    for r in audit["answers"]:
        if not r["has_audio"]:
            continue
        name = f"q{r['question']}_a{r['answer_id']}"
        (out / f"{name}.wav").write_bytes(get(f"{a.base}/answer/{r['answer_id']}/audio", a.token))
        rows.append({"id": name, "audio": f"{name}.wav", "text": "", "engine_text": r["engine_text"],
                     "lang": r["detected_language"], "engine": r["engine"]})
    (out / "manifest.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
                                        encoding="utf-8")
    print(f"exported {len(rows)} clips; fill in each empty \"text\" with the human transcript")


if __name__ == "__main__":
    main()
