"""Deterministic, keyless metrics. Every function takes plain case lists."""
import re
import unicodedata

from app.capture import classify
from app.diagram import DiagramError, parse_description
from app.flow import intent_of
from app.mathparse import parse_spoken

FILLERS = {"um", "umm", "uh", "er", "erm", "like", "basically", "matlab"}
FILLER_PHRASES = ["you know"]
CORRECTION_MARKERS = ["no wait", "i mean", "sorry", "actually no", "scratch that", "matlab"]
GRAMMAR = {"gonna": "going to", "wanna": "want to", "dont": "don't", "cant": "can't",
           "recieve": "receive", "teh": "the", "alot": "a lot"}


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


def wer(cases, key="hypothesis"):
    """Corpus WER: total word edits / total reference words."""
    errs = words = 0
    for c in cases:
        ref = norm(c["reference"]).split()
        errs += _edit(ref, norm(c[key]).split())
        words += len(ref)
    return ratio(errs, words), words


# ---- cleaned vs verbatim ----

def clean(text):
    """A typical 'smart' engine pass: resolve self-corrections, drop fillers,
    collapse stutters, fix grammar. Deliberately simple and deterministic."""
    t = " " + norm(text) + " "
    for m in CORRECTION_MARKERS:
        # keep what follows the marker, drop the word it corrects
        t = re.sub(rf"\s\S+ {m} ", " ", t)
    for p in FILLER_PHRASES:
        t = t.replace(f" {p} ", " ")
    words = [w for w in t.split() if w not in FILLERS]
    out = []
    for w in words:
        if not out or out[-1] != w:
            out.append(w)
    return " ".join(GRAMMAR.get(w, w) for w in out)


def rubric_score(text, case):
    t = " " + norm(text) + " "
    return (all(f" {norm(p)} " in t for p in case["must_have"])
            and not any(f" {norm(p)} " in t for p in case["must_not"]))


def cleaning_report(cases):
    """altered: cleaned text differs from what was said.
    misscored: rubric score on cleaned text differs from score on verbatim."""
    altered = mis = 0
    for c in cases:
        cl = clean(c["verbatim"])
        altered += cl != norm(c["verbatim"])
        mis += rubric_score(cl, c) != rubric_score(c["verbatim"], c)
    return {"total": len(cases), "altered": altered, "misscored": mis}
