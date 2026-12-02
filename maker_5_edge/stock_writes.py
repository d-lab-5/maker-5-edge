# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 D-LAB-5
"""
stock_writes.py — what the edge's chat may write into the stock, each after
the person's Confirm (ADR-0033 in maker-5-shared).

    save_article(article)        a new article, or one corrected (with its id)
    set_datasheet(id, turtle)    its datasheet values (ADR-0026, ADR-0031)
    set_datasheet_text(id, md)   its datasheet as text for people (Markdown)
    usb_intake(port, place, …)   what is plugged in over USB into the stock:
                                 the article found, corrected or made, then
                                 one unit with the device's serial, in a place

The cloud takes the article and datasheet writes, and the check-in, only
while the person who linked this edge is an admin of the organisation with
two-step sign-in, as it does connectors and the intake's check-in.

usb_intake opens an intake item ("What is this?", ADR-0028) noted with what
the device says about itself, and checks it in at once with the article and
serial: the stock keeps the same history as for anything scanned at a shelf.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional

from . import usb
from .edge import cloud

ARTICLE = re.compile(r"^a-[23456789abcdefghjkmnpqrstuvwxyz]{10}$")
PLACE = re.compile(r"^x-[23456789abcdefghjkmnpqrstuvwxyz]{10}$")
FIELDS = ("name", "category", "manufacturer", "mpn", "unit", "tracking", "note", "distributor", "datasheet", "family")
MAX_MD, MAX_TTL = 60_000, 60_000


def _article_id(x: Any) -> str:
    x = str(x or "").strip()
    if not ARTICLE.match(x):
        raise ValueError(f"An article is named by its number, a-… (ten letters and digits): not {x!r}.")
    return x


def _fields(a: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: a[k] for k in FIELDS if k in a and a[k] is not None}
    bad = sorted(set(a) - set(FIELDS) - {"id"})
    if bad:
        raise ValueError(f"An article has no field {', '.join(bad)}; it has {', '.join(FIELDS)}.")
    return out


def save_article(article: Dict[str, Any], profile: Optional[str] = None) -> Dict[str, Any]:
    """A new article (no id), or the article with that id corrected: only the fields given change."""
    if not isinstance(article, dict):
        raise ValueError("article is {name, category, manufacturer, mpn, …}.")
    body = _fields(article)
    if article.get("id"):
        body["id"] = _article_id(article["id"])
    elif not str(body.get("name") or "").strip():
        raise ValueError("A new article needs a name.")
    return cloud.call("materials/article/save", {"article": body}, profile)


def set_datasheet(article_id: str, turtle: str, profile: Optional[str] = None) -> Dict[str, Any]:
    """Its datasheet values as Turtle; the cloud checks them as it does on the site."""
    turtle = str(turtle or "")
    if not turtle.strip() or len(turtle) > MAX_TTL:
        raise ValueError(f"The datasheet is Turtle, at most {MAX_TTL} characters.")
    return cloud.call("materials/article/sheet", {"articleId": _article_id(article_id), "ttl": turtle}, profile)


def set_datasheet_text(article_id: str, markdown: str, profile: Optional[str] = None) -> Dict[str, Any]:
    """Its datasheet as text for people, in Markdown; empty removes it."""
    md = str(markdown or "")
    if len(md) > MAX_MD:
        raise ValueError(f"The text is at most {MAX_MD} characters.")
    return cloud.call("materials/article/sheetMd", {"articleId": _article_id(article_id), "md": md}, profile)


def describe_device(d: Dict[str, Any]) -> str:
    """What the device says about itself, as the intake item's note."""
    parts = [" ".join(x for x in (d.get("manufacturer"), d.get("product")) if x) or "A USB device",
             f"USB id {d['usb_id']}"]
    if d.get("serial"):
        parts.append(f"serial {d['serial']}" + (" (its MAC address)" if d.get("serial_from") == "mac" else ""))
    if d.get("usb"):
        parts.append(f"USB {d['usb']}")
    return "Plugged in at the edge: " + ", ".join(parts) + "."


def usb_intake(port: str, place: str, article_id: str = "", article: Optional[Dict[str, Any]] = None,
               serial: str = "", note: str = "", root=None, profile: Optional[str] = None) -> Dict[str, Any]:
    """The device on that USB port into the stock, in the place (box or shelf x-…).

    article_id: the article it is (found in the stock, or the number the person
    gave); article: its fields, to make it when there is no id, or to correct
    the article with that id. serial: the device's own when not given.
    Returns the item, the article and the unit."""
    dev = next((d for d in usb.devices(root) if d["port"] == str(port)), None)
    if not dev:
        raise ValueError(f"Nothing is plugged in at USB port {port!r} now: call usb_devices() again.")
    if not PLACE.match(str(place or "")):
        raise ValueError("place is the box or shelf it goes into, x-… (boxes() lists them).")
    article = dict(article or {})
    if article_id:
        aid = _article_id(article_id)
        if article:                                      # corrected before the unit arrives
            save_article({**article, "id": aid}, profile)
        suggestion: Dict[str, Any] = {"what": "device", "articleId": aid}
    else:
        if not str(article.get("name") or "").strip():
            raise ValueError("Give article_id (an article of the stock) or article with at least a name and category.")
        made = save_article({"tracking": "serial", **article}, profile)
        aid = made["id"]
        suggestion = {"what": "device", "articleId": aid}
    sn = str(serial or dev.get("serial") or "").strip()
    if sn:
        suggestion["serial"] = sn[:80]
    text = describe_device(dev) + (f" {note.strip()}" if note and note.strip() else "")
    item = cloud.call("materials/intake/ask", {"note": text[:500], "placeId": place}, profile)
    done = cloud.call("materials/intake/checkin", {"id": item["id"], "suggestion": suggestion, "placeId": place}, profile)
    return {"item": item["id"], "article": aid, "unit": done.get("id"), "serial": suggestion.get("serial", ""),
            "place": place, "device": dev["usb_id"]}


def template(category: str) -> list:
    """The datasheet fields an article of that category ("top/sub") is asked
    for (ADR-0031): every article's, then its top category's, then its own,
    each once, as the site's form shows them. Read from this edge's copy of
    the ontology."""
    from pathlib import Path

    from rdflib import RDF, Graph, Literal, Namespace
    from rdflib.collection import Collection
    from rdflib.namespace import SKOS

    from .edge import settings
    m5 = Namespace("https://maker-5.cloud/ontology#")
    g = Graph()
    d = Path(settings.ONTOLOGY) / "tbox"
    for name in ("maker-5-concepts.ttl", "maker-5-datasheets.ttl"):
        g.parse(d / name, format="turtle")
    cat = str(category or "").strip()
    concept = {str(n): c for c, n in g.subject_objects(SKOS.notation)
               if (c, SKOS.inScheme, m5.ArticleCategories) in g}
    if cat and cat not in concept:
        raise ValueError(f"No category {cat!r}: catalogue() lists them.")
    wanted = [None] + ([concept[cat.split("/")[0]]] if cat.split("/")[0] in concept else []) + \
             ([concept[cat]] if "/" in cat else [])
    label = lambda node: {l.language: str(l) for l in g.objects(node, SKOS.prefLabel) if isinstance(l, Literal)}
    out, seen = [], set()
    for c in wanted:
        for t in g.subjects(RDF.type, m5.SheetTemplate):
            if g.value(t, m5.forCategory) != c:
                continue
            for ch in Collection(g, g.value(t, m5.asks)):
                code = str(g.value(ch, SKOS.notation))
                if code in seen:
                    continue
                seen.add(code)
                f = {"code": code, "iri": str(ch), "label": label(ch), "kind": str(g.value(ch, m5.valueKind))}
                for k, p in (("unitCode", m5.unitCode), ("unitText", m5.unitText)):
                    if g.value(ch, p) is not None:
                        f[k] = str(g.value(ch, p))
                src = g.value(ch, m5.choicesFrom)
                if src is not None:
                    members = list(g.objects(src, SKOS.member)) or list(g.subjects(SKOS.inScheme, src)) \
                        or list(g.subjects(SKOS.broader, src))
                    f["choices"] = sorted({str(g.value(x, SKOS.notation)) for x in members if g.value(x, SKOS.notation)})
                out.append(f)
    return out
