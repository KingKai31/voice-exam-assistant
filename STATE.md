# STATE

## Last done
Dockerfile binds the host-provided $PORT (default 8000) for CMD and HEALTHCHECK; compose unchanged. (Earlier:)
Full UI redesign of /paper (app/static/paper.html only; server and flow logic untouched). New SwarLekh logo (waveform "S" ending in a pen nib; inline SVG, header mark, favicon). Narrated 7-beat intro: two iridescent figures with papers, beam, count-up to "50 lakh+", logo draw-in, tagline; ambient pad and cues via WebAudio, mute, Skip, Replay, word-by-word captions, play-gate for browser audio rules, remembered in localStorage, skipped under reduced motion. Light premium main view (flamingo-to-white, faint grid, blue glow, white paper card with 3D tilt, previous/next peeks, slim status pill, language and voice pickers, small agent log, glowing cursor). Voice: best neural voice auto-picked, rate .95, sentence pauses. Copy follows the brief; exam title is read from the paper. 193 tests pass; browser smoke OK without speech APIs; Docker not buildable here.

## Next step
Author: `docker compose up --build`, open /paper in Chrome (intro sound and voices cannot be checked headless), try the voice flow. Add SPLINE.txt to use a Spline hero later (not wired yet).
