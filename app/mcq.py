"""MCQ helpers: spoken option mapping and skip detection (English + Hinglish)."""
import json
import unicodedata

# Words that carry no choice; dropped before mapping.
FILLER = {"option", "vikalp", "number", "no", "choice", "answer", "is", "the", "my",
          "i", "choose", "select", "mark", "pick", "ka", "ki", "hai", "wala", "chahiye",
          "विकल्प", "नंबर", "का", "है"}
# Spoken token -> option index (0-based). Letters, ordinals, numbers, Hinglish.
TOKENS = {}
for _i, _words in enumerate([
    ["a", "ay", "first", "pehla", "pahla", "ek", "one", "1", "पहला", "एक", "ए"],
    ["b", "bee", "be", "second", "dusra", "doosra", "do", "two", "2", "दूसरा", "दो", "बी"],
    ["c", "see", "sea", "third", "teesra", "tisra", "teen", "three", "3", "तीसरा", "तीन", "सी"],
    ["d", "dee", "fourth", "chautha", "chauthha", "char", "four", "4", "चौथा", "चार", "डी"],
]):
    for _w in _words:
        TOKENS[_w] = _i

SKIP = {"skip", "skip karo", "skip this", "skip question", "chhod do", "chod do", "chhodo",
        "chodo", "chhod dijiye", "aage", "aage badho", "i dont know", "i don t know",
        "dont know", "pass", "pata nahi", "nahi pata", "mujhe nahi pata", "मुझे नहीं पता",
        "पता नहीं", "छोड़ दो", "छोड़ो", "आगे"}


def parse_options(raw):
    return json.loads(raw) if raw else []


def spoken_options(options):
    return " ".join(f"Option {o['id']}: {o['text']}." for o in options)


def is_skip(norm_text):
    return norm_text in SKIP


CARDINAL = {"one", "two", "three", "four", "1", "2", "3", "4", "ek", "do", "teen", "char",
            "एक", "दो", "तीन", "चार"}
_STOP = {"a", "an", "the", "of", "and", "or", "to", "in", "is", "it", "for", "on", "with"}


def _words(text):
    s = "".join(" " if unicodedata.category(c).startswith("P") else c for c in (text or "").lower())
    return s.split()


def choose(norm_text, options):
    """Option id for a spoken utterance, or None if no option or conflicting options are named."""
    ids = [o["id"] for o in options]
    toks = _words(norm_text)
    have = set(toks)
    strong, card = set(), set()
    for n, t in enumerate(toks):
        if t in FILLER:
            continue
        i = TOKENS.get(t)
        if i is None and t.upper() in ids:
            i = ids.index(t.upper())
        if i is None or i >= len(ids):
            continue
        if t == "a" and 0 < n < len(toks) - 1:
            continue  # article in running speech, not the letter
        (card if t in CARDINAL else strong).add(ids[i])
    best, hit = 0, set()
    for o in options:
        w = [x for x in _words(o.get("text")) if x not in _STOP]
        if len(w) == 0 or (len(w) == 1 and len(w[0]) < 2) or " ".join(w) == o["id"].lower():
            continue
        if all(x in have for x in w):
            if len(w) > best:
                best, hit = len(w), set()
            if len(w) == best:
                hit.add(o["id"])
    strong |= hit
    picked = strong or card
    return next(iter(picked)) if len(picked) == 1 else None
