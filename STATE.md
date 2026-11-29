# STATE

## Last done
Session 2: verbatim answer capture. SQLModel/SQLite models (ExamSession, Question, Answer). POST /answer stores transcript byte-for-byte and optional 16kHz WAV (saved to audio_samples/, sha256 stored). GET /answer/{id} read-back; POST /answer/{id}/confirm maps haan/ha/theek hai/yes/ok (and Devanagari) to confirmed, nahi/na/galat/badlo/no/repeat to redo; redo adds a new row, old rows kept. Main screen shows and speaks exact text with Confirm/Redo/Speak confirmation. Compose persists ./audio_samples and ./db.

## Next step
Session 3: question flow (load questions per session) and math expression handling on top of the verbatim transcript. Note: "theek hai na" currently counts as "no" (refusals checked first).
