# STATE

## Last done
Session 3: spoken math to structured notation. app/mathparse.py is a deterministic rules/grammar parser (no LLM) for Hinglish/English: numbers (do, teen, paanch, twenty three, point five), + - * / = (jama, ghata, into, by/upon/bata, barabar), square/cube/to the power, root/cube root, sin/cos/tan/log/ln, Greek letters, brackets, chemistry formulas from capitalised symbols ("H two O" -> H2O, LaTeX \mathrm{H_{2}O} renders H₂O). Output goes to new nullable Answer.parsed_notation / Answer.parsed_latex via POST /answer/{id}/parse; verbatim_text is never changed. Anything outside the grammar returns null. Old SQLite DBs get the two columns added on boot. Confirm mapper now checks YES before NO ("theek hai na" confirms; "theek nahi" still refuses). 61 tests pass.

## Next step
Session 4: question flow (load questions per session). Parser limits: chemistry needs capitalised symbols from ASR; lowercase "h two o" is not treated as chemistry; prose around an expression makes it unparseable.
