# diagrams

Confirmed diagram SVGs are written here as `answer_<id>.svg` (set `DIAGRAM_DIR` to change).
Generated files are git-ignored. Code: `app/diagram.py`.

Flow: spoken description (stored verbatim as an Answer) -> `POST /answer/{id}/diagram`
returns a spec and a read-back -> `POST /answer/{id}/diagram/confirm` with haan/nahi ->
on haan the SVG is rendered and its path saved on `Answer.diagram_svg_path`
(`GET /answer/{id}/diagram.svg` serves it). Deterministic rules, no image generation, no keys.

Examples:
- "bar graph: Monday ten, Tuesday twenty, Wednesday fifteen" (or "line graph ...")
- "triangle ABC, right angle at B, AB five, BC twelve"; "triangle PQR, angle P sixty, angle Q seventy, PQ six cm"
- "rectangle ABCD, AB eight, BC five"; "square PQRS side four"
- "circle centre O radius OA five cm"
- "series circuit: battery six volt, switch closed, resistor ten ohm, bulb"
