# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 D-LAB-5
"""
sketches.py — a product drawn by hand with a pen (ADR-0032 in maker-5-shared).

The person draws on the Sketch tab with a pen tablet, a touch screen or a
mouse; the chat looks at the drawing and proposes the blocks, modules and
interfaces it sees, each confirmed as usual. A sketch never changes the
model by itself.

Each sketch is kept privately (0700, files 0600) in its product's folder:

    <data>/<env>/<product>/sketches/<id>/strokes.json   the source: numbers only
    <data>/<env>/<product>/sketches/<id>/sketch.svg     drawn here from the strokes
    <data>/<env>/<product>/sketches/<id>/sketch.png     the page's picture of it; what the chat sees
    <data>/<env>/<product>/sketches/<id>/meta.json      name, made, changed

The strokes are the source. A stroke is a colour from a fixed list and its
points [x, y, pressure] on a board of 1600 × 1000; the line is wider where
the pen pressed harder. The SVG is made here from those numbers, so nothing
in it comes from the page as text but the name, escaped. The PNG is checked
by its signature and size.

    listing(p)                       the product's sketches, newest first
    get(p, id)                       one, with its strokes
    save(p, id | "", name, strokes, png)   new or changed
    remove(p, id)
    svg_path(p, id), png_path(p, id)
"""

from __future__ import annotations

import base64
import json
import math
import os
import re
import secrets
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from .edge import knowledge as kn
from .products import NotFound as _NotFound

W, H = 1600, 1000
COLOURS = {"black": "#1b1f24", "red": "#d64545", "blue": "#2f7fd1", "green": "#2f9d6a"}
MAX_STROKES, MAX_POINTS, MAX_PNG = 2000, 200_000, 2 * 1024 * 1024
PNG = b"\x89PNG\r\n\x1a\n"
PRODUCT = re.compile(r"^[a-z][a-z0-9-]{0,39}$")
ID = re.compile(r"^sk-[a-z0-9]{8}$")
BASE = 3.0                                   # the line's width at half pressure, in board units


class SketchError(ValueError):
    """The sketch can't be saved as sent: the message says why."""


class NotFound(_NotFound):
    """No such product or sketch (the page answers 404)."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _root(p: str) -> Path:
    from .products import MODEL
    if not PRODUCT.match(p or "") or not (kn.scope_dir() / p / MODEL).is_file():
        raise NotFound(f"no product {p}")
    d = kn.scope_dir() / p / "sketches"
    d.mkdir(exist_ok=True, mode=0o700)
    return d


def _dir(p: str, sid: str) -> Path:
    if not ID.match(sid or ""):
        raise SketchError(f"not a sketch id: {sid}")
    d = _root(p) / sid
    if not d.is_dir():
        raise NotFound(f"no sketch {sid} in {p}")
    return d


def _write(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)


def _num(v: Any, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise SketchError("a point is three numbers: x, y and pressure")
    return round(min(hi, max(lo, float(v))), 1 if hi > 1 else 2)


def strokes_of(data: Any) -> List[Dict[str, Any]]:
    """The strokes, checked: a list of {c: colour, s: [[x, y, pressure], …]}."""
    if not isinstance(data, list):
        raise SketchError("strokes is a list")
    if len(data) > MAX_STROKES:
        raise SketchError(f"{len(data)} strokes; at most {MAX_STROKES}")
    out, total = [], 0
    for s in data:
        if not isinstance(s, dict) or s.get("c") not in COLOURS or not isinstance(s.get("s"), list) or not s["s"]:
            raise SketchError(f"a stroke is {{c: one of {', '.join(COLOURS)}, s: its points}}")
        total += len(s["s"])
        if total > MAX_POINTS:
            raise SketchError(f"more than {MAX_POINTS} points: start a new sketch")
        pts = []
        for pt in s["s"]:
            if not isinstance(pt, list) or len(pt) != 3:
                raise SketchError("a point is three numbers: x, y and pressure")
            pts.append([_num(pt[0], 0, W), _num(pt[1], 0, H), _num(pt[2], 0, 1)])
        out.append({"c": s["c"], "s": pts})
    return out


def png_of(png: Any) -> bytes:
    """The page's picture: a PNG, as bytes or a data: URL."""
    if isinstance(png, str):
        png = re.sub(r"^data:image/png;base64,", "", png)
        try:
            png = base64.b64decode(png, validate=True)
        except (ValueError, TypeError) as e:
            raise SketchError("the picture is not base64") from e
    if not isinstance(png, (bytes, bytearray)) or not bytes(png).startswith(PNG):
        raise SketchError("the picture is a PNG")
    if len(png) > MAX_PNG:
        raise SketchError(f"the picture is {len(png) // 1024} KB; at most {MAX_PNG // 1024}")
    return bytes(png)


def width(pressure: float) -> float:
    return BASE * (0.35 + 1.3 * pressure)


def _x(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _outline(pts: List[List[float]]) -> str:
    """A stroke as one filled shape: its points pushed out to each side by half its width there."""
    if len(pts) == 1:
        x, y, p = pts[0]
        r = width(p) / 2
        return f"M{x - r:.1f} {y:.1f}a{r:.1f} {r:.1f} 0 1 0 {2 * r:.1f} 0a{r:.1f} {r:.1f} 0 1 0 {-2 * r:.1f} 0Z"
    left, right = [], []
    for i, (x, y, p) in enumerate(pts):
        a, b = pts[max(0, i - 1)], pts[min(len(pts) - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / n, dx / n
        r = width(p) / 2
        left.append((x + nx * r, y + ny * r))
        right.append((x - nx * r, y - ny * r))
    ring = left + right[::-1]
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in ring) + "Z"


def render_svg(strokes: List[Dict[str, Any]], name: str) -> str:
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
           f"<title>{_x(name)}</title>",
           f'<rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>']
    for s in strokes:
        out.append(f'<path d="{_outline(s["s"])}" fill="{COLOURS[s["c"]]}" stroke="{COLOURS[s["c"]]}" '
                   f'stroke-width="0.6" stroke-linejoin="round"/>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _meta(d: Path) -> Dict[str, Any]:
    m = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    return {"id": d.name, **m}


def listing(p: str) -> List[Dict[str, Any]]:
    root = _root(p)
    got = [_meta(d) for d in root.iterdir() if ID.match(d.name) and (d / "meta.json").is_file()]
    return sorted(got, key=lambda m: m.get("changed", ""), reverse=True)


def get(p: str, sid: str) -> Dict[str, Any]:
    d = _dir(p, sid)
    return {**_meta(d), "strokes": json.loads((d / "strokes.json").read_text(encoding="utf-8"))}


def save(p: str, sid: str, name: str, strokes: Any, png: Any) -> Dict[str, Any]:
    name = re.sub(r"\s+", " ", str(name or "")).strip()[:80] or "Sketch"
    data = strokes_of(strokes)
    pic = png_of(png)
    root = _root(p)
    if sid:
        d = _dir(p, sid)
        made = _meta(d).get("made") or _now()
    else:
        sid = "sk-" + "".join(secrets.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(8))
        d = root / sid
        d.mkdir(mode=0o700)
        made = _now()
    meta = {"name": name, "made": made, "changed": _now(), "strokes": len(data),
            "points": sum(len(s["s"]) for s in data)}
    _write(d / "strokes.json", json.dumps(data, separators=(",", ":")).encode())
    _write(d / "sketch.svg", render_svg(data, name).encode())
    _write(d / "sketch.png", pic)
    _write(d / "meta.json", json.dumps(meta, ensure_ascii=False).encode())
    return {"id": sid, **meta}


def remove(p: str, sid: str) -> Dict[str, Any]:
    d = _dir(p, sid)
    shutil.rmtree(d)
    return {"removed": sid}


def svg_path(p: str, sid: str) -> Path:
    return _dir(p, sid) / "sketch.svg"


def png_path(p: str, sid: str) -> Path:
    return _dir(p, sid) / "sketch.png"
