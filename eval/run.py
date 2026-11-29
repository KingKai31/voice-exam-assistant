import json
from pathlib import Path

from eval import metrics as m

HERE = Path(__file__).parent
DATA = HERE / "data"


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def evaluate(data=None):
    """Run every metric. `data` maps file stem -> loaded json (default: /eval/data)."""
    d = data or {n: load(f"{n}.json") for n in
                 ("math_parse", "diagram_spec", "command_intent", "verbatim_wer", "cleaning")}
    rows = []
    for label, fn, cases in [
        ("Math-parse accuracy", m.math_accuracy, d["math_parse"]["cases"]),
        ("Diagram-parse accuracy", m.diagram_accuracy, d["diagram_spec"]["cases"]),
        ("Command-intent accuracy", m.intent_accuracy, d["command_intent"]["cases"]),
        ("Confirm-mapping accuracy", m.confirm_accuracy, d["command_intent"]["confirm_cases"]),
    ]:
        acc, n = fn(cases)
        rows.append((label, f"{acc:.1%}", n))
    w, words = m.wer(d["verbatim_wer"]["cases"])
    rows.append(("Verbatim WER (lower is better)", f"{w:.1%}", words))
    cr = m.cleaning_report(d["cleaning"]["cases"])
    return {"rows": rows, "cleaning": cr}


def render(res):
    cr = res["cleaning"]
    lines = ["# Eval results", "",
             "All test sets are SYNTHETIC (hand-written, in eval/data). Deterministic, keyless.", "",
             "| Metric | Value | N |", "|---|---|---|"]
    lines += [f"| {a} | {b} | {c} |" for a, b, c in res["rows"]]
    lines += ["", "## Headline: cleaned vs verbatim", "",
              f"**{cr['misscored']} of {cr['total']} answers would be mis-scored** if a typical "
              "cleaning pass (resolve self-corrections, drop fillers, collapse stutters, fix grammar) "
              "were applied before scoring, versus the raw verbatim.",
              "",
              f"- Cleaned text differs from what the student said: {cr['altered']} of {cr['total']}.",
              f"- Rubric score changes after cleaning: {cr['misscored']} of {cr['total']}.",
              "- Rubric: all must_have phrases present, no must_not phrase present, on the "
              "verbatim words. Verbatim capture keeps the record exactly as spoken.", ""]
    return "\n".join(lines)


def main():
    text = render(evaluate())
    (HERE / "results.md").write_text(text, encoding="utf-8")
    print(text)
