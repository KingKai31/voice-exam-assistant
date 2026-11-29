# STATE

## Last done
Session 6: eval harness. `python -m eval` / `make eval` prints metrics and writes eval/results.md (deterministic, keyless, no app changes). SYNTHETIC sets in eval/data: math parse (35), diagram spec (17), command intent (16), confirm mapping (12), verbatim WER (17), cleaning (22). Headline: a typical cleaning pass would mis-score 7 of 22 answers vs raw verbatim. Parser limits found: diagram single-letter labels with Hinglish numbers ("A ek") and "two resistors" are unsupported. 132 tests pass.

Earlier: Sessions 1-5 integrated (capture/confirm, math parser, exam flow, diagram), see git history.

## Next step
Session 7 per plan. Known diagram limits: no parallel circuits, no negative graph values, no diagonals/chords; "N resistors" and single-letter labels before Hinglish numbers unsupported.
