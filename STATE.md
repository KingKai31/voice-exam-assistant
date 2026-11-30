# STATE

## Last done
Voice UX upgrade. Intro: Begin gate, 7 narrated beats with a speech watchdog, "Watch intro" always in the header (auto-skip only if seen in the last 4 hours, ?intro=1 forces it). Languages: English, Hindi, Marathi always; Kannada, Tamil, Telugu when the browser has recognition plus a voice; the selector switches recognition language, TTS voice, spoken prompts (app/i18n.py) and labels. Commands: app/nlu.py is a tolerant multilingual parser (fillers, number words, fuzzy spellings, clarifying questions, bare numbers never navigate); /say takes lang and choose; yes/no accepted in every language. Optional LLM fallback only if LLM_API_KEY is set. Voice: best Natural/Google/Online voice per language, picker, rate .95, sentence pauses. Cards: one queue-driven transition manager (no overlap or stuck cards). Diagram by voice: describe, rough preview, spoken changes, yes saves the SVG; sample paper now has Q7 (diagram). 329 tests pass; browser run with fake speech OK; Docker not buildable here.

## Next step
Author: `docker compose up --build`, open /paper in Chrome, check real voices (Hindi/Marathi) and the intro sound. Gaps: diagram read-back text stays English; intro narration is English only; Kannada/Tamil/Telugu page labels fall back to English.
