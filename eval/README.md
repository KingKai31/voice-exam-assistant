# eval

Two separate things. Do not read one as the other.

## 1. Regression unit checks (`python -m eval`, or `make eval`)

Deterministic and keyless. Writes eval/results.md. The cases in eval/data are written by the
author alongside the parsers, so they are regression tests (does the code still do what it was
written to do?), NOT accuracy measurements.

- math_parse.json: spoken -> notation (app.mathparse)
- diagram_spec.json: spoken -> spec subset or expected error (app.diagram)
- command_intent.json: commands (app.flow) and haan/nahi mapping (app.capture)

## 2. Real-audio recognition accuracy (`python -m eval.real`)

Runs real recordings through the active recogniser and scores against human transcripts.
Reports corpus WER with a bootstrap 95% CI (resampling utterances), the word-error proportion
with a Wilson 95% interval (optimistic: errors cluster within utterances), and ready-to-send %
(engine text equals the human text after lowercasing and dropping punctuation) with a Wilson
interval. Writes eval/real_results.md. Nothing real has been measured in this repository yet.

    # 100-200 utterances from a public Indian-speech set (HF_TOKEN; accept the terms on the page)
    pip install datasets soundfile numpy
    python scripts/fetch_indian_speech.py hf --dataset ai4bharat/Svarah --n 150 --out clips/
    # or your own clips: a folder of name.wav (16 kHz mono) + name.txt human transcripts
    python scripts/fetch_indian_speech.py local --dir my_clips --out clips/
    # or export a live session's audio + engine text, then type the human transcripts in
    python scripts/export_clips.py --token <session token> --out clips/

    WISPR_API_KEY=... python -m eval.real clips/manifest.jsonl --source "Svarah test, n=150"
    python -m eval.real clips/manifest.jsonl --engine manifest   # score recorded engine_text (e.g. browser engine)

Sources (check each dataset card for current terms; the clips are not committed here):
AI4Bharat Svarah (Indian-accented English, CC BY 4.0) and Lahaja (Hindi, CC BY 4.0).

Not part of the Docker image; the app does not import it.
