# Eval results

All test sets are SYNTHETIC (hand-written, in eval/data). Deterministic, keyless.

| Metric | Value | N |
|---|---|---|
| Math-parse accuracy | 100.0% | 35 |
| Diagram-parse accuracy | 100.0% | 17 |
| Command-intent accuracy | 100.0% | 16 |
| Confirm-mapping accuracy | 100.0% | 12 |
| Verbatim WER (lower is better) | 8.6% | 116 |

## Headline: cleaned vs verbatim

**7 of 22 answers would be mis-scored** if a typical cleaning pass (resolve self-corrections, drop fillers, collapse stutters, fix grammar) were applied before scoring, versus the raw verbatim.

- Cleaned text differs from what the student said: 18 of 22.
- Rubric score changes after cleaning: 7 of 22.
- Rubric: all must_have phrases present, no must_not phrase present, on the verbatim words. Verbatim capture keeps the record exactly as spoken.
