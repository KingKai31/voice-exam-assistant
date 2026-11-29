# eval

Reproducible, deterministic, keyless accuracy harness. Run from the repo root:

    python -m eval        # or: make eval

Prints a metrics table and writes eval/results.md. All data in eval/data is SYNTHETIC.

- math_parse.json: spoken -> notation (app.mathparse)
- diagram_spec.json: spoken -> spec subset or expected error (app.diagram)
- command_intent.json: commands (app.flow) and haan/nahi mapping (app.capture)
- verbatim_wer.json: reference vs simulated recogniser text -> word error rate
- cleaning.json: answers with fillers/self-corrections; shows how many a typical cleaning pass would mis-score vs raw verbatim

Not part of the Docker image; the app does not import it.
