import json
from pathlib import Path

from eval import metrics as m

HERE = Path(__file__).parent
DATA = HERE / "data"


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def evaluate(data=None):
    """Run the regression unit checks. `data` maps file stem -> loaded json."""
    d = data or {n: load(f"{n}.json") for n in ("math_parse", "diagram_spec", "command_intent")}
    rows = []
    for label, fn, cases in [
        ("Math-parse", m.math_accuracy, d["math_parse"]["cases"]),
        ("Diagram-parse", m.diagram_accuracy, d["diagram_spec"]["cases"]),
        ("Command-intent", m.intent_accuracy, d["command_intent"]["cases"]),
        ("Confirm-mapping", m.confirm_accuracy, d["command_intent"]["confirm_cases"]),
    ]:
        ok, n = fn(cases)
        rows.append((label, f"{round(ok * n)}/{n}", n))
    return {"rows": rows}


def render(res):
    lines = ["# Eval results", "",
             "## Regression unit checks on author-written cases (NOT accuracy)", "",
             "These cases were written by the author while building the parsers, so passing them "
             "shows the code still does what it was written to do. They say nothing about how the "
             "system performs on real students. Deterministic, keyless; N is the number of cases.", "",
             "| Check | Passed | N |", "|---|---|---|"]
    lines += [f"| {a} | {b} | {c} |" for a, b, c in res["rows"]]
    lines += ["", "## Real-audio recognition accuracy", "",
              "Not measured in this repository. Run `python -m eval.real` on real clips "
              "(see eval/README.md) to get WER with confidence intervals and ready-to-send %; it "
              "writes eval/real_results.md. No number is quoted here until that has been run.", "",
              "## Verbatim vs cleaned text", "",
              "Design argument, not a measurement: an engine that removes fillers, resolves "
              "self-corrections or fixes grammar changes what the candidate said, so the exam "
              "record keeps the engine text exactly as received and the raw audio beside it. "
              "Whether a real cleaner changes marks has not been measured; it would need real clips "
              "and a real LLM cleaner.", ""]
    return "\n".join(lines)


def main():
    text = render(evaluate())
    (HERE / "results.md").write_text(text, encoding="utf-8")
    print(text)
