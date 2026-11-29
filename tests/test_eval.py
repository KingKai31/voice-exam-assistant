import subprocess
import sys
from pathlib import Path

from eval import metrics as m
from eval.run import evaluate, render

ROOT = Path(__file__).parent.parent


def test_wer_known():
    # 1 substitution + 1 deletion over 4 reference words = 0.5
    r, n = m.wer([{"reference": "a b c d", "hypothesis": "a x c"}])
    assert (r, n) == (0.5, 4)
    assert m.wer([{"reference": "Hello, World", "hypothesis": "hello world"}])[0] == 0.0


def test_accuracy_metrics_known():
    assert m.math_accuracy([{"spoken": "x square", "expected": "x^2"},
                            {"spoken": "x square", "expected": "wrong"}]) == (0.5, 2)
    assert m.math_accuracy([{"spoken": "x plus", "expected": None}]) == (1.0, 1)
    assert m.intent_accuracy([{"spoken": "agla", "expected": "next"},
                              {"spoken": "hello", "expected": "next"}]) == (0.5, 2)
    assert m.confirm_accuracy([{"spoken": "haan", "expected": "yes"},
                               {"spoken": "nahi", "expected": "no"}]) == (1.0, 2)
    d = [{"spoken": "circle centre O radius five", "expected": {"type": "circle", "radius": "5"}},
         {"spoken": "draw a dragon", "expected_error": True},
         {"spoken": "circle centre O radius five", "expected": {"radius": "6"}}]
    assert m.diagram_accuracy(d) == (2 / 3, 3)


def test_cleaning_report_known():
    cases = [
        {"verbatim": "it is five no wait six", "must_have": ["six"], "must_not": ["five"]},
        {"verbatim": "um the answer is six", "must_have": ["six"], "must_not": []},
        {"verbatim": "the answer is six", "must_have": ["six"], "must_not": []},
    ]
    assert m.clean("it is five no wait six") == "it is six"
    assert m.cleaning_report(cases) == {"total": 3, "altered": 2, "misscored": 1}


def test_evaluate_end_to_end_and_deterministic():
    a, b = evaluate(), evaluate()
    assert a == b
    assert len(a["rows"]) == 5
    text = render(a)
    assert "SYNTHETIC" in text and "mis-scored" in text


def test_data_sizes_and_marked_synthetic():
    import json
    mins = {"math_parse": 30, "diagram_spec": 15, "command_intent": 15, "verbatim_wer": 15}
    for name, n in mins.items():
        d = json.loads((ROOT / "eval" / "data" / f"{name}.json").read_text(encoding="utf-8"))
        assert d["synthetic"] is True and len(d["cases"]) >= n


def test_python_m_eval_runs(tmp_path):
    out = subprocess.run([sys.executable, "-m", "eval"], cwd=ROOT, capture_output=True,
                         text=True, check=True).stdout
    assert "Math-parse accuracy" in out
    assert (ROOT / "eval" / "results.md").read_text(encoding="utf-8").strip() == out.strip()
