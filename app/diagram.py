"""Diagram from a spoken description: words -> spec -> SVG. Deterministic, no image model.

Supported: bar/line graph ("bar graph: Monday ten, Tuesday twenty"), triangle,
quadrilateral (rectangle/square) and circle with labelled vertices, sides and
angles ("triangle ABC, right angle at B, AB five, BC twelve"), and a simple
series circuit ("series circuit: battery six volt, switch closed, resistor, bulb").
The spec is read back for haan/nahi; the SVG is written only after "haan".
"""
import math
import os
import re
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import FileResponse
from sqlmodel import Session

from app.capture import Answer, authed, classify, engine, ensure_unlocked, own_answer
from app.mathparse import Unparseable, _number

HELP = ("I can draw a bar graph, line graph, triangle, quadrilateral, circle or "
        "series circuit. For example: bar graph, Monday ten, Tuesday twenty.")
TOKEN = re.compile(r"[A-Za-z]+|\d+(?:\.\d+)?")
GRAPH = {"graph", "chart", "plot", "aalekh"}
TRI = {"triangle", "trikon", "tribhuj"}
QUAD = {"quadrilateral", "chaturbhuj", "rectangle", "aayat", "square", "varg",
        "parallelogram", "trapezium", "rhombus"}
CIRCLE = {"circle", "vritt", "vrit", "vrutt"}
FILL = {"of", "is", "equals", "equal", "to", "hai", "and", "with", "the", "a", "an",
        "value", "values", "showing", "for", "then", "aur", "ka", "ki", "ke", "comma",
        "colon", "named", "called", "having", "has", "length", "measure", "side", "at",
        "on", "graph", "chart", "plot", "bar", "line", "aalekh"}
UNITS = {"cm": "cm", "centimetre": "cm", "centimetres": "cm", "centimeter": "cm",
         "centimeters": "cm", "mm": "mm", "m": "m", "metre": "m", "metres": "m",
         "meter": "m", "meters": "m", "units": "units", "unit": "units"}
DEG = {"degree", "degrees", "deg", "digri"}
W, H, M = 400, 300, 40


class DiagramError(Exception):
    """Unsupported or invalid description; str() is safe to speak and show."""


def _num(low, i):
    try:
        t, j = _number(low, i)
    except Unparseable:
        raise DiagramError("I could not understand a number. " + HELP)
    return t, j


def _skip(low, j, words=FILL):
    while j < len(low) and low[j] in words:
        j += 1
    return j


def parse_description(text):
    """Return a spec dict, or raise DiagramError with a speakable message."""
    orig = TOKEN.findall(text or "")
    low = [w.lower() for w in orig]
    if not low:
        raise DiagramError("I did not hear a description. " + HELP)
    s = set(low)
    if "circuit" in s:
        spec = _circuit(low)
    elif s & GRAPH or "bar" in s:
        spec = _graph(orig, low)
    elif s & TRI:
        spec = _polygon(low, 3)
    elif s & QUAD:
        spec = _polygon(low, 4)
    elif s & CIRCLE:
        spec = _circle(low)
    else:
        raise DiagramError("Sorry, I cannot draw that. " + HELP)
    layout(spec)  # validates geometry (e.g. impossible triangle) before read-back
    return spec


# ---------- graphs ----------

def _graph(orig, low):
    kind = "line" if "line" in low else "bar"
    start = max(i for i, w in enumerate(low) if w in GRAPH | {"bar", "line"}) + 1
    items, label, j = [], [], start
    while j < len(low):
        if low[j] in ("minus", "negative"):
            raise DiagramError("Negative values are not supported yet.")
        t, k = _num(low, j)
        if t is not None:
            if not label:
                raise DiagramError(f"I heard the value {t} without a label. Say the label first, "
                                   "for example Monday ten.")
            items.append({"label": " ".join(label), "value": float(t), "text": t})
            label, j = [], k
            continue
        if low[j] not in FILL or (low[j] == "a" and not label and _num(low, j + 1)[0] is not None):
            label.append(orig[j][:1].upper() + orig[j][1:])
        j += 1
    if label:
        raise DiagramError(f"I did not hear a value for {' '.join(label)}.")
    if not items:
        raise DiagramError("I did not hear any labelled values. Say for example: "
                           "bar graph, Monday ten, Tuesday twenty.")
    merged = {}  # a repeated label is a spoken correction: the last value wins, order is kept
    for it in items:
        old = merged.setdefault(it["label"].lower(), it)
        old["value"], old["text"] = it["value"], it["text"]
    items = list(merged.values())
    if len(items) > 12:
        raise DiagramError("Please give at most 12 values.")
    return {"type": kind, "items": items}


# ---------- triangle / quadrilateral ----------

def _vertex(tok, names):
    """'B' -> 'B'; 'ABC' (angle name) -> middle letter 'B'; else None."""
    t = tok.upper()
    if len(t) == 1 and t in names:
        return t
    if len(t) == 3 and all(c in names for c in t):
        return t[1]
    return None


def _polygon(low, n):
    kw = TRI if n == 3 else QUAD
    k = next(i for i, w in enumerate(low) if w in kw)
    shape = "triangle" if n == 3 else {"rectangle": "rectangle", "aayat": "rectangle",
                                       "square": "square", "varg": "square"}.get(low[k], "quadrilateral")
    # Vertex names right after the shape word: "ABC" or "A B C".
    j = _skip(low, k + 1, {"with", "named", "called", "the"})
    names, used = [], set()
    if j < len(low) and len(low[j]) == n and len(set(low[j])) == n and low[j] not in FILL:
        names, used = list(low[j].upper()), {j}
    else:
        while j < len(low) and len(low[j]) == 1 and len(names) < n:
            names.append(low[j].upper()); used.add(j); j += 1
        if len(names) != n or len(set(names)) != n:
            names, used = list("ABCD"[:n]), set()
    edges = {frozenset((names[i], names[(i + 1) % n])) for i in range(n)}
    sides, angles, right, unit, all_side = {}, {}, [], None, None

    def side_key(a, b):
        if frozenset((a, b)) not in edges:
            raise DiagramError(f"{a}{b} is not a side of {''.join(names)}.")
        return a + b

    j = 0
    while j < len(low):
        w = low[j]
        if j in used or j == k:
            j += 1
        elif w in UNITS:
            unit, j = UNITS[w], j + 1
        elif w in DEG:
            j += 1
        elif w == "right" and j + 1 < len(low) and low[j + 1] in ("angle", "angled"):
            j = _skip(low, j + 2, {"at", "on", "is", "of", "triangle"})
            v = _vertex(low[j], names) if j < len(low) else None
            if v is None:  # "right angled triangle ABC" with no vertex named
                v = names[1]
            else:
                j += 1
            if v not in right:
                right.append(v)
        elif w in ("angle", "kon", "kone"):
            j = _skip(low, j + 1, {"at", "on"})
            v = _vertex(low[j], names) if j < len(low) else None
            if v is None:
                raise DiagramError(f"Which angle? Name a vertex of {''.join(names)}.")
            j = _skip(low, j + 1)
            if j < len(low) and low[j] == "right":
                right.append(v); j += 1; continue
            t, j2 = _num(low, j)
            if t is None:
                raise DiagramError(f"I did not hear the size of angle {v}.")
            angles[v], j = t, j2
        elif w == "side" and n in (3, 4):
            t, j2 = _num(low, _skip(low, j + 1))
            if t is None:
                j += 1; continue
            all_side, j = t, j2
        else:
            pair = None
            if len(w) == 2 and all(c.upper() in names for c in w):
                pair, j2 = (w[0].upper(), w[1].upper()), j + 1
            elif (len(w) == 1 and j + 1 < len(low) and len(low[j + 1]) == 1
                  and w.upper() in names and low[j + 1].upper() in names and low[j + 1] != w):
                pair, j2 = (w.upper(), low[j + 1].upper()), j + 2
            if pair:
                t, j3 = _num(low, _skip(low, j2))
                if t is not None:
                    sides[side_key(*pair)], j = t, j3
                    continue
            j += 1
    if all_side is not None:
        if shape == "square" or "equilateral" in low or "rhombus" in low:
            for i in range(n):
                sides.setdefault(names[i] + names[(i + 1) % n], all_side)
        else:
            raise DiagramError("Say which side, for example AB five.")
    if shape in ("rectangle", "square"):
        right = list(names)
    if "equilateral" in low:
        for v in names:
            angles.setdefault(v, "60")
    return {"type": "triangle" if n == 3 else "quadrilateral", "shape": shape,
            "vertices": names, "sides": sides, "angles": angles, "right_angles": right,
            "unit": unit}


def _len(spec, a, b):
    t = spec["sides"].get(a + b) or spec["sides"].get(b + a)
    return float(t) if t is not None else None


def _tri_points(spec):
    """Return ({name: (x, y)}, to_scale) or raise DiagramError."""
    A, B, C = spec["vertices"]
    ang = {v: float(t) for v, t in spec["angles"].items()}
    for v in spec["right_angles"]:
        ang[v] = 90.0
    if len(spec["right_angles"]) > 1:
        raise DiagramError("A triangle can have only one right angle.")
    if (len(ang) < 3 and sum(ang.values()) >= 180) or (len(ang) == 3 and abs(sum(ang.values()) - 180) > 1e-6):
        raise DiagramError("The angles of a triangle must add up to 180 degrees.")
    if any(a <= 0 for a in ang.values()):
        raise DiagramError("Angles must be greater than zero.")
    a, b, c = _len(spec, B, C), _len(spec, A, C), _len(spec, A, B)
    if a and b and c:
        if a + b <= c or a + c <= b or b + c <= a:
            raise DiagramError(f"Sides {c:g}, {a:g} and {b:g} cannot make a triangle.")
        x = (b * b + c * c - a * a) / (2 * c)
        return {A: (0, 0), B: (c, 0), C: (x, math.sqrt(max(b * b - x * x, 0)))}, True
    if spec["right_angles"]:
        v = spec["right_angles"][0]
        i = spec["vertices"].index(v)
        p, q = spec["vertices"][i - 1], spec["vertices"][(i + 1) % 3]
        lp, lq, h = _len(spec, v, p), _len(spec, v, q), _len(spec, p, q)
        for leg in (lp, lq):
            if leg and h and h <= leg:
                raise DiagramError("The side opposite the right angle must be the longest.")
        if h and lp and not lq:
            lq = math.sqrt(h * h - lp * lp)
        if h and lq and not lp:
            lp = math.sqrt(h * h - lq * lq)
        if h and not lp and not lq:
            lp = lq = h / math.sqrt(2)
        exact = bool(lp and lq)
        lp, lq = lp or lq or 3.0, lq or lp or 4.0
        return {v: (0, 0), p: (0, lp), q: (lq, 0)}, exact
    known = [v for v in (A, B, C) if v in ang]
    if len(known) == 2:
        ang[({A, B, C} - set(known)).pop()] = 180 - sum(ang.values())
    if len(ang) == 3:
        base = c or 5.0
        a0, a1 = math.radians(ang[A]), math.radians(ang[B])
        d = base * math.sin(a1) / math.sin(a0 + a1)
        return {A: (0, 0), B: (base, 0), C: (d * math.cos(a0), d * math.sin(a0))}, True
    for v in (A, B, C):  # two sides and the angle between them
        o = [x for x in (A, B, C) if x != v]
        l1, l2 = _len(spec, v, o[0]), _len(spec, v, o[1])
        if v in ang and l1 and l2:
            t = math.radians(ang[v])
            return {v: (0, 0), o[0]: (l1, 0), o[1]: (l2 * math.cos(t), l2 * math.sin(t))}, True
    return {A: (0, 0), B: (5, 0), C: (1.8, 3.4)}, False


def _quad_points(spec):
    A, B, C, D = spec["vertices"]
    if spec["shape"] in ("rectangle", "square") or len(spec["right_angles"]) == 4:
        w = _len(spec, A, B) or _len(spec, C, D)
        h = _len(spec, B, C) or _len(spec, D, A)
        if spec["shape"] == "square":
            w = h = w or h
        exact = bool(w and h)
        w, h = w or 6.0, h or (w * 0.66 if w else 4.0)
        return {A: (0, 0), B: (w, 0), C: (w, h), D: (0, h)}, exact
    return {A: (0, 0), B: (6, 0), C: (5, 3.5), D: (0.8, 3)}, False


def layout(spec):
    if spec["type"] == "triangle":
        return _tri_points(spec)
    if spec["type"] == "quadrilateral":
        return _quad_points(spec)
    return None


# ---------- circle ----------

def _circle(low):
    centre, radius, diameter, rlabel, unit = "O", None, None, None, None
    j = 0
    while j < len(low):
        w = low[j]
        if w in ("centre", "center", "kendra"):
            j = _skip(low, j + 1, {"at", "is", "point"})
            if j < len(low) and len(low[j]) == 1:
                centre, j = low[j].upper(), j + 1
        elif w in ("radius", "r", "trijya", "diameter", "vyas"):
            j = _skip(low, j + 1)
            if (j < len(low) and len(low[j]) == 2 and w in ("radius", "r", "trijya")
                    and _num(low, j)[0] is None):
                rlabel, j = low[j].upper(), _skip(low, j + 1)
            t, j2 = _num(low, j)
            if t is None:
                raise DiagramError(f"I did not hear the length of the {w}.")
            if w in ("diameter", "vyas"):
                diameter = t
            else:
                radius = t
            j = j2
        elif w in UNITS:
            unit, j = UNITS[w], j + 1
        else:
            j += 1
    return {"type": "circle", "centre": centre, "radius": radius, "diameter": diameter,
            "radius_label": rlabel, "unit": unit}


# ---------- circuit ----------

PARTS = {"battery": "battery", "cell": "battery", "resistor": "resistor",
         "resistance": "resistor", "bulb": "bulb", "lamp": "bulb", "switch": "switch",
         "key": "switch"}
PLURAL = {"resistors": "resistor", "bulbs": "bulb", "lamps": "bulb", "cells": "battery",
          "batteries": "battery", "switches": "switch"}
VALUE_UNIT = {"volt": "V", "volts": "V", "v": "V", "ohm": "Ω", "ohms": "Ω"}


def _circuit(low):
    if "parallel" in low:
        raise DiagramError("Only series circuits are supported.")
    parts, j = [], 0
    while j < len(low):
        t, k = _num(low, j)
        if t is not None and k < len(low) and low[k] in PLURAL:
            if not t.isdigit() or not 1 <= int(t) <= 6:
                raise DiagramError("Please name at most 6 parts.")
            parts += [{"kind": PLURAL[low[k]]} for _ in range(int(t))]
            j = k + 1
            continue
        kind = PARTS.get(low[j])
        if not kind:
            j += 1; continue
        p, j = {"kind": kind}, _skip(low, j + 1)
        if kind == "switch":
            p["state"] = "open"
            if j < len(low) and low[j] in ("closed", "close", "on", "band"):
                p["state"], j = "closed", j + 1
            elif j < len(low) and low[j] in ("open", "off", "khula"):
                j += 1
        else:
            t, j2 = _num(low, j)
            if t is not None and j2 < len(low) and low[j2] in VALUE_UNIT:
                p["value"], j = f"{t} {VALUE_UNIT[low[j2]]}", j2 + 1
        parts.append(p)
    if not any(p["kind"] == "battery" for p in parts):
        raise DiagramError("A circuit needs a battery or cell. Say for example: "
                           "series circuit, battery, switch, bulb.")
    if len(parts) > 6:
        raise DiagramError("Please name at most 6 parts.")
    return {"type": "circuit", "components": parts}


# ---------- read-back ----------

def _u(spec):
    return f" {spec['unit']}" if spec.get("unit") else ""


def describe(spec):
    t = spec["type"]
    if t in ("bar", "line"):
        vals = ", ".join(f"{i['label']} {i['text']}" for i in spec["items"])
        return f"{t.capitalize()} graph with {len(spec['items'])} values: {vals}."
    if t in ("triangle", "quadrilateral"):
        out = [f"{spec['shape'].capitalize()} {''.join(spec['vertices'])}."]
        if spec["right_angles"] and spec["shape"] not in ("rectangle", "square"):
            out.append("Right angle at " + ", ".join(spec["right_angles"]) + ".")
        for v, a in spec["angles"].items():
            out.append(f"Angle {v} {a} degrees.")
        for s, l in spec["sides"].items():
            out.append(f"{s} {l}{_u(spec)}.")
        return " ".join(out)
    if t == "circle":
        out = [f"Circle with centre {spec['centre']}."]
        if spec["radius"]:
            out.append(f"Radius {spec['radius_label'] or ''} {spec['radius']}{_u(spec)}.".replace("  ", " "))
        if spec["diameter"]:
            out.append(f"Diameter {spec['diameter']}{_u(spec)}.")
        return " ".join(out)
    names = []
    for p in spec["components"]:
        extra = f" {p['state']}" if p["kind"] == "switch" else f" {p['value']}" if "value" in p else ""
        names.append(p["kind"] + extra)
    text = "Series circuit: " + ", then ".join(names) + "."
    return text.replace(" V", " volt").replace(" Ω", " ohm")


def readback(spec):
    return describe(spec) + " Is this correct? Say haan or nahi."


# ---------- SVG ----------

def _txt(x, y, s, size=14, anchor="middle"):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" '
            f'font-family="sans-serif">{escape(str(s))}</text>')


def _svg(spec, body):
    label = describe(spec)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
            f'viewBox="0 0 {W} {H}" role="img" aria-label={quoteattr(label)}>'
            f'<title>{escape(label)}</title><rect width="{W}" height="{H}" fill="white"/>'
            + "".join(body) + "</svg>")


def _graph_svg(spec):
    items = spec["items"]
    top = max(i["value"] for i in items) or 1
    x0, y0, x1, y1 = 50, H - 50, W - 20, 30
    step = (x1 - x0) / len(items)
    ys = lambda v: y0 - (v / top) * (y0 - y1)
    b = [f'<line x1="{x0}" y1="{y0}" x2="{x1}" y2="{y0}" stroke="black"/>',
         f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y1 - 10}" stroke="black"/>',
         _txt(x0 - 6, y0 + 4, "0", 12, "end"), _txt(x0 - 6, y1 + 4, f"{top:g}", 12, "end")]
    pts = []
    for n, it in enumerate(items):
        cx, y = x0 + step * (n + 0.5), ys(it["value"])
        if spec["type"] == "bar":
            bw = step * 0.6
            b.append(f'<rect x="{cx - bw / 2:.1f}" y="{y:.1f}" width="{bw:.1f}" '
                     f'height="{y0 - y:.1f}" fill="#4a7bd0" stroke="black"/>')
        else:
            pts.append(f"{cx:.1f},{y:.1f}")
            b.append(f'<circle cx="{cx:.1f}" cy="{y:.1f}" r="4" fill="black"/>')
        b += [_txt(cx, y - 6, it["text"], 12), _txt(cx, y0 + 18, it["label"], 12)]
    if pts:
        b.insert(4, f'<polyline points="{" ".join(pts)}" fill="none" stroke="#4a7bd0" stroke-width="2"/>')
    return _svg(spec, b)


def _fit(pts):
    xs, ys = [p[0] for p in pts.values()], [p[1] for p in pts.values()]
    dx, dy = (max(xs) - min(xs)) or 1, (max(ys) - min(ys)) or 1
    k = min((W - 2 * M) / dx, (H - 2 * M) / dy)
    ox = (W - dx * k) / 2 - min(xs) * k
    oy = (H + dy * k) / 2 + min(ys) * k
    return {n: (ox + x * k, oy - y * k) for n, (x, y) in pts.items()}


def _unit(ax, ay, bx, by):
    d = math.hypot(bx - ax, by - ay) or 1
    return (bx - ax) / d, (by - ay) / d


def _poly_svg(spec):
    raw, exact = layout(spec)
    p = _fit(raw)
    names = spec["vertices"]
    cx = sum(x for x, _ in p.values()) / len(p)
    cy = sum(y for _, y in p.values()) / len(p)
    b = ['<polygon points="' + " ".join(f"{p[v][0]:.1f},{p[v][1]:.1f}" for v in names)
         + '" fill="none" stroke="black" stroke-width="2"/>']
    for i, v in enumerate(names):
        x, y = p[v]
        ux, uy = _unit(cx, cy, x, y)
        b.append(_txt(x + ux * 18, y + uy * 18 + 5, v, 16))
        a, c = p[names[i - 1]], p[names[(i + 1) % len(names)]]
        u1, u2 = _unit(x, y, *a), _unit(x, y, *c)
        if v in spec["right_angles"]:
            s = 12
            b.append(f'<polyline points="{x + u1[0] * s:.1f},{y + u1[1] * s:.1f} '
                     f'{x + (u1[0] + u2[0]) * s:.1f},{y + (u1[1] + u2[1]) * s:.1f} '
                     f'{x + u2[0] * s:.1f},{y + u2[1] * s:.1f}" fill="none" stroke="black"/>')
        elif v in spec["angles"]:
            r = 22
            sweep = 1 if (u1[0] * u2[1] - u1[1] * u2[0]) > 0 else 0
            b.append(f'<path d="M{x + u1[0] * r:.1f},{y + u1[1] * r:.1f} A{r},{r} 0 0 {sweep} '
                     f'{x + u2[0] * r:.1f},{y + u2[1] * r:.1f}" fill="none" stroke="black"/>')
            bx, by = _unit(0, 0, u1[0] + u2[0], u1[1] + u2[1])
            b.append(_txt(x + bx * 38, y + by * 38 + 4, f"{spec['angles'][v]}°", 12))
    for s, l in spec["sides"].items():
        (x1, y1), (x2, y2) = p[s[0]], p[s[1]]
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        ux, uy = _unit(cx, cy, mx, my)
        b.append(_txt(mx + ux * 16, my + uy * 16 + 4, f"{l}{_u(spec)}", 13))
    if not exact:
        b.append(_txt(W - 8, H - 8, "Not to scale", 11, "end"))
    return _svg(spec, b)


def _circle_svg(spec):
    cx, cy, r = W / 2, H / 2, 110
    b = [f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="black" stroke-width="2"/>',
         f'<circle cx="{cx}" cy="{cy}" r="3" fill="black"/>', _txt(cx - 8, cy - 8, spec["centre"], 16)]
    if spec["diameter"]:
        b += [f'<line x1="{cx - r}" y1="{cy}" x2="{cx + r}" y2="{cy}" stroke="black"/>',
              _txt(cx + r / 2, cy + 18, f"d = {spec['diameter']}{_u(spec)}", 13)]
    if spec["radius"]:
        a = math.radians(-40)
        ex, ey = cx + r * math.cos(a), cy + r * math.sin(a)
        b.append(f'<line x1="{cx}" y1="{cy}" x2="{ex:.1f}" y2="{ey:.1f}" stroke="black"/>')
        if spec["radius_label"]:
            b.append(_txt(ex + 12, ey - 4, spec["radius_label"][1], 16))
        b.append(_txt((cx + ex) / 2 - 10, (cy + ey) / 2 - 8, f"r = {spec['radius']}{_u(spec)}", 13))
    return _svg(spec, b)


def _part(p, x, y, above):
    """Component symbol centred at (x, y) on a horizontal wire, 40px wide gap."""
    k, b = p["kind"], [f'<rect x="{x - 22}" y="{y - 3}" width="44" height="6" fill="white"/>']
    if k == "battery":
        b += [f'<line x1="{x - 22}" y1="{y}" x2="{x - 4}" y2="{y}" stroke="black"/>',
              f'<line x1="{x + 4}" y1="{y}" x2="{x + 22}" y2="{y}" stroke="black"/>',
              f'<line x1="{x - 4}" y1="{y - 14}" x2="{x - 4}" y2="{y + 14}" stroke="black" stroke-width="2"/>',
              f'<line x1="{x + 4}" y1="{y - 7}" x2="{x + 4}" y2="{y + 7}" stroke="black" stroke-width="4"/>']
    elif k == "resistor":
        b += [f'<line x1="{x - 22}" y1="{y}" x2="{x + 22}" y2="{y}" stroke="black"/>',
              f'<rect x="{x - 15}" y="{y - 7}" width="30" height="14" fill="white" stroke="black"/>']
    elif k == "bulb":
        b += [f'<line x1="{x - 22}" y1="{y}" x2="{x + 22}" y2="{y}" stroke="black"/>',
              f'<circle cx="{x}" cy="{y}" r="11" fill="white" stroke="black"/>',
              f'<line x1="{x - 8}" y1="{y - 8}" x2="{x + 8}" y2="{y + 8}" stroke="black"/>',
              f'<line x1="{x - 8}" y1="{y + 8}" x2="{x + 8}" y2="{y - 8}" stroke="black"/>']
    else:
        end = (x + 12, y) if p["state"] == "closed" else (x + 10, y - 14)
        b += [f'<line x1="{x - 22}" y1="{y}" x2="{x - 12}" y2="{y}" stroke="black"/>',
              f'<line x1="{x + 12}" y1="{y}" x2="{x + 22}" y2="{y}" stroke="black"/>',
              f'<circle cx="{x - 12}" cy="{y}" r="2.5" fill="black"/>',
              f'<circle cx="{x + 12}" cy="{y}" r="2.5" fill="black"/>',
              f'<line x1="{x - 12}" y1="{y}" x2="{end[0]}" y2="{end[1]}" stroke="black"/>']
    name = {"battery": "Battery", "resistor": "Resistor", "bulb": "Bulb", "switch": "Switch"}[k]
    extra = f" ({p['state']})" if k == "switch" else f" {p['value']}" if "value" in p else ""
    b.append(_txt(x, y - 22 if above else y + 32, name + extra, 12))
    return b


def _circuit_svg(spec):
    x0, x1, yt, yb = 40, W - 40, 80, 230
    b = [f'<rect x="{x0}" y="{yt}" width="{x1 - x0}" height="{yb - yt}" fill="none" stroke="black"/>']
    parts = spec["components"]
    half = (len(parts) + 1) // 2
    top, bottom = parts[:half], parts[half:][::-1]  # bottom row continues the loop right-to-left
    for row, y, above in ((top, yt, True), (bottom, yb, False)):
        step = (x1 - x0) / (len(row) + 1) if row else 0
        for n, p in enumerate(row):
            b += _part(p, x0 + step * (n + 1), y, above)
    return _svg(spec, b)


def render_svg(spec):
    t = spec["type"]
    if t in ("bar", "line"):
        return _graph_svg(spec)
    if t in ("triangle", "quadrilateral"):
        return _poly_svg(spec)
    if t == "circle":
        return _circle_svg(spec)
    return _circuit_svg(spec)


# ---------- API ----------

def diagram_dir() -> Path:
    d = Path(os.getenv("DIAGRAM_DIR", "diagrams"))
    d.mkdir(parents=True, exist_ok=True)
    return d


router = APIRouter()


def _answer(db, request, answer_id):
    a = own_answer(db, authed(db, request), answer_id)
    ensure_unlocked(db, a.question_id)
    return a


def _spec_or_422(a):
    try:
        return parse_description(a.verbatim_text)
    except DiagramError as e:
        raise HTTPException(422, str(e))


def save_diagram(a):
    """Render the answer's spec to DIAGRAM_DIR and return the path (used by the voice flow)."""
    path = diagram_dir() / f"answer_{a.id}.svg"
    path.write_text(render_svg(parse_description(a.verbatim_text)), encoding="utf-8")
    return str(path)


@router.get("/answer/{answer_id}/diagram/preview.svg")
def diagram_rough_preview(answer_id: int):
    """Rough preview of the current spoken description (nothing is saved)."""
    from fastapi.responses import Response
    with Session(engine()) as db:
        a = db.get(Answer, answer_id)
        if a is None:
            raise HTTPException(404, "Answer not found.")
        return Response(render_svg(_spec_or_422(a)), media_type="image/svg+xml")


@router.post("/answer/{answer_id}/diagram")
def diagram_preview(answer_id: int, request: Request):
    """Parse the answer's verbatim words into a spec and return the read-back."""
    with Session(engine()) as db:
        spec = _spec_or_422(_answer(db, request, answer_id))
        return {"answer_id": answer_id, "spec": spec, "speak": readback(spec)}


@router.post("/answer/{answer_id}/diagram/confirm")
def diagram_confirm(answer_id: int, request: Request, reply: str = Form(...)):
    """haan -> render SVG to DIAGRAM_DIR and store its path; nahi -> describe again."""
    with Session(engine()) as db:
        a = _answer(db, request, answer_id)
        kind = classify(reply)
        if kind != "yes":
            speak = ("Okay, please describe the diagram again." if kind == "no"
                     else "Please say haan or nahi.")
            return {"answer_id": answer_id, "confirmed": False, "redo": kind == "no",
                    "understood": kind is not None, "svg_path": None, "speak": speak}
        spec = _spec_or_422(a)  # deterministic: same words give the same spec
        path = diagram_dir() / f"answer_{answer_id}.svg"
        path.write_text(render_svg(spec), encoding="utf-8")
        a.diagram_svg_path = str(path)
        db.add(a); db.commit()
        return {"answer_id": answer_id, "confirmed": True, "redo": False, "understood": True,
                "svg_path": str(path), "speak": "Diagram saved."}


@router.get("/answer/{answer_id}/diagram.svg")
def diagram_file(answer_id: int, request: Request):
    with Session(engine()) as db:
        a = own_answer(db, authed(db, request), answer_id)
        if not a.diagram_svg_path or not Path(a.diagram_svg_path).is_file():
            raise HTTPException(404, "No diagram for this answer.")
        return FileResponse(a.diagram_svg_path, media_type="image/svg+xml")
