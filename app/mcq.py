"""MCQ helpers: spoken option mapping and skip detection (English + Hinglish)."""
import json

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


def choose(norm_text, options):
    """Return the option id for a normalized utterance, or None if unclear/ambiguous."""
    ids = [o["id"] for o in options]
    toks = [t for t in norm_text.split() if t not in FILLER]
    if not toks:
        return None
    picked = set()
    for t in toks:
        i = TOKENS.get(t)
        if i is None and t.upper() in ids:
            i = ids.index(t.upper())
        if i is None or i >= len(ids):
            return None
        picked.add(ids[i])
    return picked.pop() if len(picked) == 1 else None
