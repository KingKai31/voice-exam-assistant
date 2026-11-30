"""Deterministic, keyless metrics. Every function takes plain case lists."""
import unicodedata

from app.capture import classify
from app.diagram import DiagramError, parse_description
from app.flow import intent_of
from app.mathparse import parse_spoken

def norm(text):
    """Lowercase, drop punctuation, collapse spaces (for scoring only)."""
    s = "".join(" " if unicodedata.category(c).startswith("P") and c != "'" else c
                for c in (text or "").lower())
    return " ".join(s.replace("'", "").split())


def ratio(hits, total):
    return hits / total if total else 0.0


# ---- accuracy sets ----

def math_accuracy(cases):
    ok = 0
    for c in cases:
        r = parse_spoken(c["spoken"])
        ok += (r["notation"] if r else None) == c["expected"]
    return ratio(ok, len(cases)), len(cases)


def _subset(exp, act):
    if isinstance(exp, dict):
        return isinstance(act, dict) and all(k in act and _subset(v, act[k]) for k, v in exp.items())
    if isinstance(exp, list):
        return isinstance(act, list) and len(exp) == len(act) and all(_subset(e, a) for e, a in zip(exp, act))
    return exp == act


def diagram_accuracy(cases):
    ok = 0
    for c in cases:
        try:
            spec = parse_description(c["spoken"])
        except DiagramError:
            ok += bool(c.get("expected_error"))
            continue
        ok += (not c.get("expected_error")) and _subset(c["expected"], spec)
    return ratio(ok, len(cases)), len(cases)


def intent_accuracy(cases):
    return ratio(sum(intent_of(c["spoken"]) == c["expected"] for c in cases), len(cases)), len(cases)


def confirm_accuracy(cases):
    return ratio(sum(classify(c["spoken"]) == c["expected"] for c in cases), len(cases)), len(cases)


# ---- WER ----

def _edit(ref, hyp):
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i]
        for j, h in enumerate(hyp, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h)))
        prev = cur
    return prev[-1]


def utterance_errors(reference, hypothesis):
    """(word edits, reference words) for one utterance, after norm()."""
    ref = norm(reference).split()
    return _edit(ref, norm(hypothesis).split()), len(ref)


def wer(cases, key="hypothesis"):
    """Corpus WER: total word edits / total reference words."""
    errs = words = 0
    for c in cases:
        e, n = utterance_errors(c["reference"], c[key])
        errs += e
        words += n
    return ratio(errs, words), words
