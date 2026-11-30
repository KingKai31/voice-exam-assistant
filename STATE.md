# STATE

## Last done
SwarLekh UI restyle of /paper (app/static/paper.html only; server and flow logic untouched). One-time skippable intro (crimson/sky, white text, remembered in localStorage), zoom into main (flamingo/plum, black text), card-swap between steps, small bottom-right agent log, glowing cursor with label. Start reads title, question count and the 3 kinds aloud, then waits for a spoken command (first MCQ / theory question / numerical / agla / question N) before opening a question via /goto. Answer, parse, confirm, lock unchanged. Live region, keyboard keys, typed fallback, reduced-motion kept. 193 tests pass; browser smoke OK without speech APIs; Docker not buildable here.

## Next step
Author: `docker compose up --build`, open /paper in Chrome, verify voice flow. Confirm or replace the intro stat "27 lakh+ [verify figure]".
