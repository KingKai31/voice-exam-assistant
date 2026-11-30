# Eval results

## Regression unit checks on author-written cases (NOT accuracy)

These cases were written by the author while building the parsers, so passing them shows the code still does what it was written to do. They say nothing about how the system performs on real students. Deterministic, keyless; N is the number of cases.

| Check | Passed | N |
|---|---|---|
| Math-parse | 35/35 | 35 |
| Diagram-parse | 17/17 | 17 |
| Command-intent | 16/16 | 16 |
| Confirm-mapping | 12/12 | 12 |

## Real-audio recognition accuracy

Not measured in this repository. Run `python -m eval.real` on real clips (see eval/README.md) to get WER with confidence intervals and ready-to-send %; it writes eval/real_results.md. No number is quoted here until that has been run.

## Verbatim vs cleaned text

Design argument, not a measurement: an engine that removes fillers, resolves self-corrections or fixes grammar changes what the candidate said, so the exam record keeps the engine text exactly as received and the raw audio beside it. Whether a real cleaner changes marks has not been measured; it would need real clips and a real LLM cleaner.
