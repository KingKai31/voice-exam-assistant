"""Point-wise dictation for theory answers.

"point one ..." / "pehla point ..." starts a point, "point two" / "agla point" /
"next point" starts the next, "end answer" / "jawaab khatam" finishes. Point
text is kept exactly as spoken (only surrounding whitespace is trimmed).
"""
import re

_NUM = (r"\d+|one|two|three|four|five|six|seven|eight|nine|ten|ek|do|teen|char|chaar|paanch|"
        r"chhe|saat|aath|nau|das")
_ORD = (r"pehla|pahla|doosra|dusra|teesra|tisra|chautha|chauthaa|paanchva|paanchwa|"
        r"pehle|first|second|third|fourth|fifth")
_CMD = re.compile(
    rf"(?P<end>\bend\s+(?:the\s+)?answer\b|\bjawa+b\s+khatm+\b|\bjawa+b\s+khatam\b|\bjawa+b\s+samapt\b)"
    rf"|(?P<next>\b(?:agla|next)\s+point\b)"
    rf"|(?P<start>\bpoint\s+(?:{_NUM})\b|\b(?:{_ORD})\s+point\b)",
    re.IGNORECASE)


def starts_dictation(text):
    """True if the utterance opens with a point-start command."""
    m = _CMD.search(text or "")
    return bool(m and m.group("start") and not text[:m.start()].strip(" \t\n.,;:!?-"))


def apply(points, text):
    """Fold one utterance into the ordered points list.

    Returns (points, ended). Words before the first command continue the current
    point; each command starts a new point; 'end answer' stops processing.
    """
    points = list(points)
    cur = points.pop() if points else None
    pos = 0
    ended = False
    for m in _CMD.finditer(text):
        seg = text[pos:m.start()].strip()
        if seg:
            cur = f"{cur} {seg}" if cur else seg
        pos = m.end()
        if m.group("end"):
            ended = True
            break
        if cur is not None:
            points.append(cur)
        cur = ""
    else:
        seg = text[pos:].strip()
        if seg:
            cur = f"{cur} {seg}" if cur else seg
    if ended:
        if cur:
            points.append(cur)
    elif cur is not None:
        points.append(cur)
    return points, ended


def clean(points):
    return [p for p in points if p]


_WORDS = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]


def spoken(points):
    """'Point one: ... Point two: ...' read-back."""
    return " ".join(f"Point {_WORDS[i] if i < len(_WORDS) else i + 1}: {p}."
                    for i, p in enumerate(points))
