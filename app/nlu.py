"""Tolerant, multilingual command understanding for the voice exam flow (keyless).

parse(text) turns a short spoken utterance into a navigation intent, or None if it is
not a command (then the caller treats it as an answer). Vocabulary for English, Hindi,
Marathi, Kannada, Tamil and Telugu is merged on purpose: commands work in any supported
language at any time, whichever language the spoken prompts are currently in.

Pipeline: lowercase, drop punctuation, map Indic digits, join known phrases, drop filler
words, map number words to digits, fuzzy-match close spellings, then resolve one intent.
Safeguards keep real answers from being eaten: long utterances, or ones with unknown
words beside the command words, are never commands; a bare number is never a command.

Optional LLM fallback (OFF by default): if LLM_API_KEY is set, utterances the rule parser
could not place are sent to an LLM for classification (see llm_intent). Without the key
the rule parser alone is used, so the app boots and works with no keys.
"""
import difflib
import json
import os
import re
import unicodedata
import urllib.request

# ---- vocabulary ---------------------------------------------------------------------
_W = {
    "question": "english question prashn prashna sawal swal saval kelvi kelvi प्रश्न सवाल प्रश्‍न ಪ್ರಶ್ನೆ கேள்வி ప్రశ్న q",
    "numword": "number no nambar nambr kramank नंबर क्रमांक",
    "go": "go jao ja jaa chalo jaiye चलो जाओ जा",
    "start": "start begin shuru suru shuruaat chalu शुरू सुरू शुरुआत",
    "next": "next agla agli aage pudhe pudhcha pudhil pudhchya अगला आगे पुढे पुढील पुढचा ಮುಂದೆ ಮುಂದಿನ அடுத்து తదుపరి",
    "prev": "previous prev back pichla pichli peeche pehle mage maage magil पिछला पीछे मागे मागील ಹಿಂದೆ முந்தைய మునుపటి",
    "repeat": "repeat again dohrao dohraao dobara phir punha puna दोहराओ दोबारा फिर पुन्हा",
    "read": "read suno sunao aika vacha पढ़ो सुनो ऐका ऐकव वाचा",
    "answerw": "answer jawab jawaab uttar uttara उत्तर जवाब",
    "submit": "submit jama jamaa finish समाप्त जमा सबमिट ಸಲ್ಲಿಸಿ சமர்ப்பி సమర్పించు",
    "skip": "skip chhod chhodo chod chodo sod soda sodun छोड़ो छोड़ सोडा सोड",
    "k_mcq": "mcq mcqs bahuvikalpi bahupryayi bahuvikalp बहुविकल्पीय बहुपर्यायी बहुविकल्प",
    "k_theory": "theory theoretical sidhantik siddhantik descriptive vyakhyatmak सैद्धांतिक सैद्धान्तिक सिद्धांत वर्णनात्मक",
    "k_math": "numerical numericals numeric math maths mathematics ganit ganitik गणित गणितीय संख्यात्मक",
    "k_diagram": "diagram diagrams figure chitra aakruti akruti citra drawing चित्र आकृति आकृती",
}
FILLER = set("""please pls kindly i me my we you can could would will want wish like to the a an of for on in at
    and show open take let lets us now ok okay yes sir madam exam paper test
    wala wali wale ka ki ke ko par pe mein me se ab dijiye kijiye karo karna kar kara karun karen kholo kholiye
    dikhao dikha hai hain tha kya bhai yaar zara jara thoda is
    करो करा करना दीजिए कीजिए है का की के को पर में से अब""".split())
_NUMS = {
    1: "one first 1st ek pehla pehle pahla pahila pahile pehli पहला पहली पहले पहिला एक ಒಂದು ಮೊದಲ ஒன்று முதல் ఒకటి మొదటి",
    2: "two second 2nd do don dusra doosra dusre dusri dutiya दो दोन दूसरा दुसरा दुसरे ಎರಡು இரண்டு రెండు",
    3: "three third 3rd teen tin tisra teesra तीन तिसरा तीसरा ಮೂರು மூன்று మూడు",
    4: "four fourth 4th char chaar chautha chauthaa चार चौथा चौथी ನಾಲ್ಕು நான்கு నాలుగు",
    5: "five fifth 5th paanch panch paach pach pachva पांच पाँच पाच ಐದು ஐந்து ఐదు",
    6: "six sixth 6th chhe che chhah chha saha sahava छह छः सहा ಆರು ஆறு ఆరు",
    7: "seven seventh 7th saat sat सात ಏಳು ஏழு ఏడు",
    8: "eight eighth 8th aath आठ ಎಂಟು எட்டு ఎనిమిది",
    9: "nine ninth 9th nau nav नौ नऊ ಒಂಬತ್ತು ஒன்பது తొమ్మిది",
    10: "ten tenth 10th das daha दस दहा ಹತ್ತು பத்து పది",
    11: "eleven", 12: "twelve", 13: "thirteen", 14: "fourteen", 15: "fifteen",
    16: "sixteen", 17: "seventeen", 18: "eighteen", 19: "nineteen", 20: "twenty",
}
ORDINAL = set("""first second third fourth fifth sixth seventh eighth ninth tenth 1st 2nd 3rd 4th 5th
    pehla pehle pahla pahila pehli dusra doosra teesra tisra chautha पहला पहली पहले पहिला दूसरा तीसरा चौथा
    ಮೊದಲ முதல் మొదటి""".split())
# multi-word spellings joined before tokenising
PHRASES = [("multiple choice", "mcq"), ("multi choice", "mcq"), ("multiple-choice", "mcq"),
           ("m c q", "mcq"), ("em si kyu", "mcq"), ("bahu vikalp", "mcq"),
           ("go to", "go"), ("go back", "back"), ("jama karo", "jama"), ("बहु विकल्प", "mcq")]

LOOK = {}
for _c, _ws in _W.items():
    for _w in _ws.split():
        LOOK[_w] = _c
for _n, _ws in _NUMS.items():
    for _w in _ws.split():
        LOOK[_w] = _n
_FUZZ = [w for w in LOOK if w.isascii() and len(w) >= 4 and w not in FILLER]
KIND_OF = {"k_mcq": "mcq", "k_theory": "theory", "k_math": "math", "k_diagram": "diagram"}
KIND_TYPES = {"mcq": ("mcq",), "theory": ("text", "short", "chemistry"),
              "math": ("math",), "diagram": ("diagram",)}


def tokens(text):
    s = unicodedata.normalize("NFC", (text or "").lower())
    s = "".join(str(unicodedata.digit(ch)) if unicodedata.category(ch) == "Nd" else
                (" " if unicodedata.category(ch).startswith("P") else ch) for ch in s)
    s = " " + " ".join(s.split()) + " "
    for a, b in PHRASES:
        s = s.replace(f" {a} ", f" {b} ")
    return s.split()


def _concept(tok):
    c = LOOK.get(tok)
    if c is None and tok.isascii() and len(tok) >= 4:
        m = difflib.get_close_matches(tok, _FUZZ, n=1, cutoff=0.82)
        c = LOOK.get(m[0]) if m else None
    return c


def parse(text, strict=False, mcq=False):
    """Return {"intent": ...} or None. strict: used mid-dictation (exact command words only).
    mcq: current question is multiple choice, so a bare ordinal ("first") is an option."""
    toks = tokens(text)
    if not toks or len(toks) > (4 if strict else 9):
        return None
    flags, nums, unknown, known, ordinal = set(), [], 0, 0, False
    for t in toks:
        if t in FILLER:
            continue
        if t.isdigit():
            nums.append(int(t)); known += 1
            continue
        c = _concept(t)
        if c is None:
            unknown += 1
        elif isinstance(c, int):
            nums.append(c); known += 1; ordinal = ordinal or t in ORDINAL
        else:
            flags.add(c); known += 1
    if known == 0 or unknown > (0 if strict or known < 2 else 1):
        return None
    kinds = [KIND_OF[f] for f in flags if f in KIND_OF]
    marker = bool(flags & {"question", "numword", "go"})
    if "answerw" in flags and "read" not in flags:
        return None  # "the answer is next": a sentence about an answer, not a command
    if "read" in flags and "answerw" in flags:
        return {"intent": "read_answer"}
    for f, name in (("submit", "submit"), ("skip", "skip"), ("repeat", "repeat"), ("prev", "prev")):
        if f in flags:
            return {"intent": name}
    if "next" in flags and not kinds:
        return {"intent": "next"}
    if kinds:
        return {"intent": "open_kind", "kind": kinds[0], "nth": nums[-1] if nums else 1}
    if nums and (marker or (ordinal and "question" in flags)):
        return {"intent": "open_number", "n": nums[-1]}
    if "start" in flags and not nums:
        return {"intent": "open_number", "n": 1}
    if mcq and not marker:
        return None  # "first", "teen": an option answer, not navigation
    if ordinal or "question" in flags or "go" in flags:
        return {"intent": "clarify", "ask": "which_num" if "question" in flags else "which_one"}
    return None


# ---- confirmation words (any language, any time) ----------------------------------------
YES = set("""yes confirm confirmed lock कन्फर्म yeah yep yup ok okay correct right sure haan haa han ha sahi theek thik ho hoy hoi barobar
    barobara bilkul hau ji होय हाँ हां हा हो सही ठीक बरोबर बिलकुल हौ ಹೌದು ಸರಿ ஆம் சரி అవును సరే""".split())
NO = set("""no redo dobara dobaara दोबारा nope nah wrong nahi nahin nahee naahi na nako galat chukeeche chukicha chuk badlo repeat
    नहीं नही नाही ना नको गलत चुकीचे बदलो ಇಲ್ಲ ಬೇಡ இல்லை வேண்டாம் కాదు వద్దు""".split())
_NEG_ADJ = NO - {"na", "ना", "repeat", "badlo", "बदलो"}


def confirm_kind(text):
    """'yes', 'no' or None. A negative right after a yes word ('theek nahi') is a no."""
    toks = tokens(text)
    joined = " ".join(toks)
    if not toks:
        return None
    for i, t in enumerate(toks[:-1]):
        if t in YES and toks[i + 1] in _NEG_ADJ:
            return "no"
    if any(t in YES for t in toks) or "theek hai" in joined or "thik hai" in joined or "ठीक है" in joined:
        return "yes"
    if any(t in NO for t in toks):
        return "no"
    return None


# ---- optional LLM fallback (off by default) ---------------------------------------------
def llm_intent(text, timeout=3):
    """Classify an utterance with an LLM when LLM_API_KEY is set; otherwise return None."""
    key = os.getenv("LLM_API_KEY")
    if not key or len(tokens(text)) > 9:
        return None
    prompt = ("Classify this exam-assistant voice command (any Indian language). Reply with JSON only: "
              '{"intent": "next|prev|repeat|submit|skip|read_answer|open_number|open_kind|none", '
              '"n": int?, "kind": "mcq|theory|math|diagram"?}. Utterance: ' + json.dumps(text))
    try:
        req = urllib.request.Request(
            os.getenv("LLM_URL", "https://api.anthropic.com/v1/messages"), method="POST",
            data=json.dumps({"model": os.getenv("LLM_MODEL", "claude-haiku-5-5"), "max_tokens": 60,
                             "messages": [{"role": "user", "content": prompt}]}).encode(),
            headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.loads(r.read())["content"][0]["text"]
        d = json.loads(re.search(r"\{.*\}", out, re.S).group(0))
    except Exception:  # any failure falls back to treating the utterance as an answer
        return None
    if d.get("intent") in (None, "none"):
        return None
    if d["intent"] == "open_kind":
        return {"intent": "open_kind", "kind": d.get("kind", "mcq"), "nth": 1}
    return {k: v for k, v in d.items() if v is not None}
