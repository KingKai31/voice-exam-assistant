# STATE

## Last done
Live exam paper view at /paper (app/static/paper.html, app/paper.py). Renders title, instructions, every question with an answer area; reads the paper aloud on start; voice/typed "question N", "theory/math/mcq question", agla/pichla move a CSS-3D camera focus (scroll + zoom/tilt, others recede); recognised speech is written live (interim greyed), points as "1. 2.", MCQ option, math notation, confirmed answers lock. New GET /exam/{id}/paper and POST /exam/{id}/goto; answer/parse/confirm logic untouched. Keyboard keys S/R/N/P, typed fallback, reduced-motion respected. 193 tests pass; Docker not buildable here.

## Next step
Author: `docker compose up --build`, open /paper in Chrome, try voice navigation and dictation.
