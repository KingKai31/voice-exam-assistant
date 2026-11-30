"""Spoken English for the LaTeX subset that app.mathparse emits.

"x^{2} + 2x = 0" -> "x squared plus 2 x equals 0". The same string is the
aria-label of the rendered equation and the text of the spoken read-back.
Returns None for anything outside the subset, so callers fall back to words.
"""
import re

_TOK = re.compile(r"\\[A-Za-z]+|\\.|\d+(?:\.\d+)?|[A-Za-z]|[{}\[\]^_()+\-=/<>!,.]|\s+")
_FUNC = {"sin": "sine", "cos": "cosine", "tan": "tangent", "cot": "cotangent",
         "sec": "secant", "csc": "cosecant", "log": "log", "ln": "natural log"}
_OPS = {"+": "plus", "-": "minus", "=": "equals", "/": "divided by", "<": "is less than",
        ">": "is greater than", "!": "factorial", ",": "comma", ".": "point"}
_CMD = {"times": "times", "div": "divided by", "cdot": "times", "pm": "plus or minus",
        "leq": "is less than or equal to", "geq": "is greater than or equal to",
        "neq": "is not equal to"}
_GREEK = set("alpha beta gamma delta theta lambda mu pi sigma phi omega".split())
_POW = {"2": "squared", "3": "cubed"}


class _Bad(Exception):
    pass


def _lex(s):
    out, i = [], 0
    while i < len(s):
        m = _TOK.match(s, i)
        if not m:
            raise _Bad
        if not m.group().isspace():
            out.append(m.group())
        i = m.end()
    return out


class _P:
    def __init__(self, toks):
        self.t, self.i = toks, 0
        self.chem = 0  # inside \\mathrm: subscripts are formula counts, voiced as digits

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self, want=None):
        tok = self.peek()
        if tok is None or (want is not None and tok != want):
            raise _Bad
        self.i += 1
        return tok

    def group(self):
        self.take("{")
        words = self.seq("}")
        self.take("}")
        return words

    def seq(self, stop):
        words = []
        while self.peek() is not None and self.peek() != stop:
            words += self.atom()
        return words

    def script(self, kind, words):
        tok = self.peek()
        arg = self.group() if tok == "{" else [self.take()]
        if kind == "^":
            if len(arg) == 1 and arg[0] in _POW:
                return words + [_POW[arg[0]]]
            return words + ["to the power"] + arg + (["end power"] if len(arg) > 1 else [])
        return words + (arg if self.chem else ["sub"] + arg)

    def atom(self):
        tok = self.take()
        if tok == "{":
            self.i -= 1
            words = self.group()
        elif tok in _OPS:
            words = [_OPS[tok]]
        elif tok in "()":
            words = ["open bracket" if tok == "(" else "close bracket"]
        elif tok.startswith("\\"):
            words = self.command(tok[1:])
        elif tok in "}]^_":
            raise _Bad
        else:
            words = [tok]
        while self.peek() in ("^", "_"):
            kind = self.take()
            words = self.script(kind, words)
        return words

    def command(self, name):
        if name in _FUNC:
            return self.function(_FUNC[name])
        if name in _CMD:
            return [_CMD[name]]
        if name in ("mathrm", "text"):
            self.chem += 1
            try:
                return self.group()
            finally:
                self.chem -= 1
        if name == "frac":
            a, b = self.group(), self.group()
            if len(a) == 1 and len(b) == 1:
                return a + ["over"] + b
            return ["the fraction"] + a + ["over"] + b + ["end fraction"]
        if name == "sqrt":
            n = "square"
            if self.peek() == "[":
                self.take("[")
                deg = self.seq("]")
                self.take("]")
                n = {"3": "cube"}.get(" ".join(deg)) or " ".join(deg) + "th"
            a = self.group()
            last = self.peek() in (None, "}")
            return [n, "root of"] + a + ([] if len(a) == 1 and last else ["end root"])
        if name in ("left", "right"):
            p = self.take()
            return ["open bracket" if p == "(" else "close bracket"]
        if name in _GREEK:
            return [name]  # greek letter, e.g. \alpha -> "alpha"
        raise _Bad

    def function(self, spoken):
        if self.peek() == "\\left":
            self.take()
            self.take("(")
            inner = self.seq("\\right")
            self.take("\\right")
            self.take(")")
            if len(inner) == 1:
                return [spoken, "of"] + inner
            return [spoken, "of open bracket"] + inner + ["close bracket"]
        return [spoken]


def spoken_math(latex):
    """Natural spoken form of parsed LaTeX, or None if it cannot be voiced."""
    if not latex:
        return None
    try:
        p = _P(_lex(latex))
        words = p.seq(None)
        if p.peek() is not None:
            return None
    except (_Bad, IndexError, RecursionError):
        return None
    out = " ".join(w for w in words if w).strip()
    return out or None
