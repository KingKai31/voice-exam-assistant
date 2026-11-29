"""Deterministic spoken-math parser (Hinglish/English -> notation + LaTeX).

Rules only, no model. Output is a derived field; the verbatim transcript is
never modified. Anything outside the grammar returns None instead of guessing.

Grammar (lowest to highest precedence):
  equation := sum ('=' sum)*
  sum      := term (('+'|'-') term)*
  term     := frac (('*' | implicit) frac)*
  frac     := power ('/' power)*
  power    := atom ('square' | 'cube' | '^' atom)*
  atom     := '-' atom | number | variable | chem | func [pow] power
            | sqrt power | cbrt power | '(' equation ')'
"""
import re

UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
    # Hinglish
    "shunya": 0, "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4,
    "paanch": 5, "panch": 5, "chhe": 6, "chhah": 6, "che": 6, "saat": 7,
    "aath": 8, "nau": 9, "das": 10,
}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
        "seventy": 70, "eighty": 80, "ninety": 90, "bees": 20}
SCALES = {"hundred": 100, "sau": 100, "thousand": 1000, "hazaar": 1000, "hazar": 1000}

# Multi-word phrases first (longest match wins).
PHRASES = {
    "SQRT": ["square root of", "square root", "under root", "root of", "root", "√"],
    "CBRT": ["cube root of", "cube root"],
    "/": ["divided by", "by", "upon", "over", "bata", "÷", "/"],
    "*": ["multiplied by", "into", "times", "guna", "×", "*"],
    "+": ["plus", "jama", "+"],
    "-": ["minus", "ghata", "ghatao", "-"],
    "=": ["is equal to", "equal to", "equals", "equal", "barabar hai", "barabar", "="],
    "^": ["raised to the power of", "raised to the power", "raised to",
          "to the power of", "to the power", "ki power", "power", "^"],
    "SQ": ["squared", "square"],
    "CUBE": ["cubed", "cube"],
    "(": ["open bracket", "bracket open", "("],
    ")": ["close bracket", "bracket close", ")"],
}
PHRASE_LIST = sorted(((tuple(p.split()), k) for k, ps in PHRASES.items() for p in ps),
                     key=lambda x: -len(x[0]))
FILLER = {"of", "the", "is", "hai", "ka", "ki", "ke"}
FUNCS = {"sin", "cos", "tan", "cot", "sec", "cosec", "log", "ln"}
GREEK = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "theta": "θ",
         "lambda": "λ", "mu": "μ", "pi": "π", "sigma": "σ", "phi": "φ", "omega": "ω"}
ELEMENTS = set("H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Mn Fe Cu Zn "
               "Br Ag I Ba Au Hg Pb".split())
FORMULA = re.compile(r"(?:[A-Z][a-z]?\d*)+")
TOKEN = re.compile(r"[A-Za-z]+|\d+(?:\.\d+)?|[+\-*/=^()×÷√]")


class Unparseable(Exception):
    pass


def _digit(word):
    """Single digit for decimals: '5' or 'five'/'paanch'."""
    if word.isdigit():
        return word
    v = UNITS.get(word)
    return str(v) if v is not None and v < 10 else None


def _number(low, i):
    """Read a number starting at i. Returns (text, next_index) or (None, i)."""
    n, cur, total, last, j = len(low), 0, 0, None, i
    if j < n and re.fullmatch(r"\d+(?:\.\d+)?", low[j]):
        text, j = low[j], j + 1
    else:
        while j < n:
            w = low[j]
            if w in UNITS and (last in (None, "scale") or (last == "tens" and UNITS[w] < 10)):
                cur, last = cur + UNITS[w], "unit"
            elif w in TENS and last in (None, "scale"):
                cur, last = cur + TENS[w], "tens"
            elif w in SCALES and last != "scale":
                cur, last = (cur or 1) * SCALES[w], "scale"
                if SCALES[w] >= 1000:
                    total, cur = total + cur, 0
            else:
                break
            j += 1
        if last is None:
            return None, i
        text = str(total + cur)
    if j + 1 < n and low[j] == "point" and "." not in text:
        k, dec = j + 1, ""
        while k < n and _digit(low[k]) is not None:
            dec += _digit(low[k]); k += 1
        if not dec:
            raise Unparseable
        text, j = f"{text}.{dec}", k
    return text, j


def _lex(text):
    if any(ch not in " \t\n.,?!;:'\"" for ch in TOKEN.sub("", text)):  # "x²", Devanagari
        raise Unparseable
    orig = TOKEN.findall(text)
    low = [t.lower() for t in orig]
    out, i, n = [], 0, len(orig)
    while i < n:
        for words, kind in PHRASE_LIST:
            if tuple(low[i:i + len(words)]) == words:
                out.append((kind, None)); i += len(words)
                break
        else:
            t, w = orig[i], low[i]
            if w == "point" and i + 1 < n:  # "point five" -> 0.5
                num, j = _number(["0"] + low[i:], 0)
                out.append(("NUM", num)); i += j - 1
                continue
            if t in ELEMENTS:  # chemistry: capitalised symbols + number subscripts
                parts, j = [], i
                while j < n:
                    if orig[j] in ELEMENTS:
                        parts.append((orig[j], "")); j += 1
                    elif parts and not parts[-1][1]:
                        num, k = _number(low, j)
                        if num is None or not num.isdigit():
                            break
                        parts[-1] = (parts[-1][0], num); j = k
                    else:
                        break
                if len(parts) > 1 or parts[0][1]:
                    out.append(("CHEM", parts)); i = j
                    continue
            if FORMULA.fullmatch(t) and any(ch.isdigit() for ch in t):
                parts = re.findall(r"([A-Z][a-z]?)(\d*)", t)
                out.append(("CHEM", parts)); i += 1
                continue
            num, j = _number(low, i)
            if num is not None:
                out.append(("NUM", num)); i = j
            elif w in FILLER:
                i += 1
            elif w in FUNCS:
                out.append(("FUNC", w)); i += 1
            elif w in GREEK:
                out.append(("VAR", (GREEK[w], "\\" + w))); i += 1
            elif len(t) == 1 and t.isalpha():
                out.append(("VAR", (t, t))); i += 1
            else:
                raise Unparseable
    return out


class _Parser:
    # Each node is (plain, latex, kind); kind decides implicit-product spacing.
    def __init__(self, toks):
        self.t, self.i = toks, 0

    def peek(self):
        return self.t[self.i][0] if self.i < len(self.t) else None

    def take(self):
        tok = self.t[self.i]; self.i += 1
        return tok

    def equation(self):
        p, l, k = self.binary(self.sum, ("=",))
        return p, l, k

    def sum(self):
        return self.binary(self.term, ("+", "-"))

    def binary(self, sub, ops):
        p, l, k = sub()
        while self.peek() in ops:
            op = self.take()[0]
            p2, l2, _ = sub()
            p, l, k = f"{p} {op} {p2}", f"{l} {op} {l2}", "expr"
        return p, l, k

    def term(self):
        p, l, k = self.frac()
        while True:
            nxt = self.peek()
            if nxt == "*":
                self.take()
                p2, l2, _ = self.frac()
                p, l, k = f"{p} * {p2}", f"{l} \\times {l2}", "expr"
            elif nxt in ("VAR", "CHEM", "(", "FUNC", "SQRT", "CBRT"):
                p2, l2, k2 = self.frac()
                sep = "" if k2 in ("VAR", "CHEM", "(") else " "
                lsep = " " if l[-1].isalpha() and l2[0].isalpha() else ""
                p, l, k = f"{p}{sep}{p2}", f"{l}{lsep}{l2}", "prod"
            elif nxt == "NUM":  # "do teen": two bare numbers is ambiguous
                raise Unparseable
            else:
                return p, l, k

    def frac(self):
        p, l, k = self.power()
        while self.peek() == "/":
            self.take()
            p2, l2, _ = self.power()
            p, l, k = f"{p}/{p2}", f"\\frac{{{l}}}{{{l2}}}", "frac"
        return p, l, k

    def exponent(self):
        kind = self.peek()
        if kind == "SQ":
            self.take(); return "2", "2"
        if kind == "CUBE":
            self.take(); return "3", "3"
        if kind == "^":
            self.take()
            p, l, k = self.atom()
            return (p if k in ("NUM", "VAR", "(") else f"({p})"), l
        return None

    def power(self):
        p, l, k = self.atom()
        while (e := self.exponent()) is not None:
            base_l = l if k in ("NUM", "VAR", "(", "CHEM") else f"\\left({l}\\right)"
            base_p = p if k in ("NUM", "VAR", "(", "FUNC", "SQRT") else f"({p})"
            p, l, k = f"{base_p}^{e[0]}", f"{base_l}^{{{e[1]}}}", "pow"
        return p, l, k

    def atom(self):
        if self.i >= len(self.t):
            raise Unparseable
        kind, val = self.take()
        if kind == "-":
            p, l, _ = self.atom()
            return f"-{p}", f"-{l}", "neg"
        if kind == "NUM":
            return val, val, "NUM"
        if kind == "VAR":
            return val[0], val[1], "VAR"
        if kind == "CHEM":
            p = "".join(s + n for s, n in val)
            l = "".join(s + (f"_{{{n}}}" if n else "") for s, n in val)
            return p, f"\\mathrm{{{l}}}", "CHEM"
        if kind == "(":
            p, l, _ = self.equation()
            if self.peek() != ")":
                raise Unparseable
            self.take()
            return f"({p})", f"\\left({l}\\right)", "("
        if kind == "FUNC":
            e = self.exponent()
            p, l, k = self.power()
            arg_p = p if k == "(" else f"({p})"
            arg_l = l if k == "(" else f"\\left({l}\\right)"
            name_l = f"\\{val}" if val != "cosec" else "\\operatorname{cosec}"
            if e:
                return f"{val}^{e[0]}{arg_p}", f"{name_l}^{{{e[1]}}}{arg_l}", "FUNC"
            return f"{val}{arg_p}", f"{name_l}{arg_l}", "FUNC"
        if kind in ("SQRT", "CBRT"):
            p, l, k = self.power()
            inner = p[1:-1] if k == "(" else p
            if kind == "SQRT":
                return f"sqrt({inner})", f"\\sqrt{{{l}}}", "SQRT"
            return f"cbrt({inner})", f"\\sqrt[3]{{{l}}}", "SQRT"
        raise Unparseable


def parse_spoken(text):
    """Return {"notation": str, "latex": str} or None if outside the grammar."""
    try:
        toks = _lex(text or "")
        if not toks:
            return None
        ps = _Parser(toks)
        p, l, _ = ps.equation()
        if ps.i != len(toks):
            return None
        return {"notation": p, "latex": l}
    except (Unparseable, IndexError, RecursionError):
        return None


MAX_WORDS = 60  # span search is O(n^2) parses; long prose is skipped


def _has_math(span):
    """A span counts as math only if it has more than bare variables/numbers."""
    if "I" in span.split():  # pronoun in prose ("I do" would read as I2)
        return False
    try:
        return any(k not in ("VAR", "NUM") for k, _ in _lex(span))
    except Unparseable:
        return False


def extract_math(text):
    """Parse text, or else the longest math span inside a sentence.

    "answer x square plus two x hai" -> x^2 + 2x. A span must contain an
    operator, function, power or formula, so prose words like "a" or "do"
    alone are never taken as math. Returns None if nothing qualifies.
    """
    whole = parse_spoken(text)
    if whole or not text:
        return whole
    words = text.split()
    n = len(words)
    if n > MAX_WORDS:
        return None
    for size in range(n - 1, 0, -1):
        for i in range(n - size + 1):
            span = " ".join(words[i:i + size])
            r = parse_spoken(span)
            if r and _has_math(span):
                return r
    return None
