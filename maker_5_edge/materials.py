# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 D-LAB-5
"""
materials.py — the organisation's stock, seen from this edge (ADR-0010 in
maker-5-shared).

The stock lives in the cloud (ADR-0008): articles with what is on hand,
reserved and free, units with their codes. This edge reads it through the
edge API and takes parts for a product, as the organisation's edge; it never
edits the catalogue (it only proposes articles), receives stock or prints codes (a person does that on
the site).

A product here is its workspace in the cloud: found by the id the sync keeps
for it (edge/sync.py), else by NAME (edge/cloud.py space_slug).

    stock(q)                 the catalogue, filtered
    bom(products, p)         what the model needs (m5:usesArticle × quantity)
                             against what the product took and what is free
    take(products, p, step, article, qty | unit)
                             reserve, release or return parts for the product
    propose(articles)        articles a BOM import needs, proposed for an admin
                             to accept (ADR-0014); the only catalogue write
    catalogue()              the categories (ADR-0019, two levels) with how
                             many articles each has and how many are free
    free_parts(category)     what a new design can use: articles with free
                             stock, and parts that passive workspaces hold
                             (ADR-0018), which a person may ask back
    boxes(q, workspace)      the organisation's boxes (ADR-0011), read only
    box(code_or_id)          what a box holds, where it is, its links and files
    intake(status)           what was scanned at the shelf (ADR-0022): open items
    intake_item(id)          one item, its photos fetched once into a cache here
    describe(id, suggestion) what an item is, as a suggestion (the agent may)
    check_in(id, suggestion) an item into the stock, as the person decided on
                             the page (never the agent)
    drop(id)                 an item not to be checked in
    connectors(q, group)     the connectors (ADR-0029), read from this edge's
                             copy of the ontology, searched in any language
    set_connectors(article, list, mode)
                             an article's connectors, added or replaced; the
                             cloud takes it only from an edge an admin linked

Boxes are checked in and out on a phone, at the shelf; this edge only reads
them, so the bench can ask where a part is and where its firmware is.
"""

from __future__ import annotations

import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from .edge import cloud
from .edge import knowledge as kn
from .edge import sync as edge_sync

STEPS = ("reserve", "release", "return")


class NoSpace(LookupError):
    """The linked organisation has no workspace of the product's name."""


def stock(q: str = "", category: str = "", connector: str = "", profile: Optional[str] = None) -> List[Dict[str, Any]]:
    """The catalogue by words, a category, and a connector (a code, or a group code for all of its own)."""
    return cloud.call("materials/list", {"q": q, "category": category, "connector": connector}, profile).get("articles", [])


# ---- connectors (ADR-0029): the vocabulary is the ontology's m5:Connectors

SIDES = ("plug", "socket")
MAX_CONNECTORS = 20
_CONNECTORS: Optional[List[Dict[str, Any]]] = None


def _connector_list() -> List[Dict[str, Any]]:
    """Every connector of the ontology's scheme, with its group (the top concept above it)."""
    global _CONNECTORS
    if _CONNECTORS is None:
        from rdflib import Graph, Namespace
        from rdflib.namespace import SKOS
        from .edge import settings
        g = Graph().parse(settings.ONTOLOGY / "tbox" / "maker-5-concepts.ttl", format="turtle")
        m5 = Namespace("https://maker-5.cloud/ontology#")
        out = []
        for c in g.subjects(SKOS.inScheme, m5.Connectors):
            top = g.value(c, SKOS.broader)
            if top is None:
                continue  # a group itself
            text = lambda p, lang: next((str(o) for o in g.objects(c, p) if getattr(o, "language", None) == lang), "")
            out.append({"code": str(g.value(c, SKOS.notation)), "group": str(g.value(top, SKOS.notation)),
                        "name": text(SKOS.prefLabel, "en"), "de": text(SKOS.prefLabel, "de"), "fr": text(SKOS.prefLabel, "fr"),
                        "words": " ".join(str(o) for o in g.objects(c, SKOS.altLabel)),
                        "tell": text(SKOS.definition, "en"),
                        # m5:fitsInto: the other sockets its plug goes into (a hybrid E/F mains plug)
                        "fits": sorted(str(g.value(o, SKOS.notation)) for o in g.objects(c, m5.fitsInto))})
        _CONNECTORS = sorted(out, key=lambda x: (x["group"], x["code"]))
    return _CONNECTORS


def connectors(q: str = "", group: str = "") -> List[Dict[str, Any]]:
    """The connectors, by group (usb, video, audio, ac, dc, pc, net, board, card, ikea, battery, lamp) and words in any language."""
    words = q.lower().split()
    found = []
    for c in _connector_list():
        hay = " ".join((c["code"], c["name"], c["de"], c["fr"], c["words"], c["tell"])).lower()
        if (not group or c["group"] == group) and all(w in hay for w in words):
            found.append({k: v for k, v in c.items() if k not in ("fr", "words") and v})
    return found


def set_connectors(article_id: str, given: List[Dict[str, Any]], mode: str = "add",
                   profile: Optional[str] = None) -> Dict[str, Any]:
    """An article's connectors: each {code, side: plug|socket, count}. add keeps what the article has
    (a connector given again on the same side is replaced); replace sets the whole list. The cloud
    takes it only while the person who linked this edge is an admin with two-step sign-in."""
    if not re.fullmatch(r"a-[a-z0-9]{10}", str(article_id or "")):
        raise ValueError("An article is named by its id, a-….")
    if mode not in ("add", "replace"):
        raise ValueError("mode is add or replace.")
    known = {c["code"] for c in _connector_list()}
    fresh = []
    for x in given or []:
        code, side, n = str(x.get("code", "")), x.get("side"), x.get("count", 1)
        if code not in known:
            raise ValueError(f"No connector {code!r}: look the codes up with connectors().")
        if side and side not in SIDES:
            raise ValueError("side is plug or socket.")
        if not isinstance(n, int) or not 1 <= n <= 99:
            raise ValueError("count is 1 to 99.")
        fresh.append({"c": code, **({"side": side} if side else {}), **({"n": n} if n > 1 else {})})
    had = [] if mode == "replace" else (article(article_id, profile).get("article") or {}).get("connectors") or []
    same = lambda a, b: a["c"] == b["c"] and a.get("side", "") == b.get("side", "")
    merged = [h for h in had if not any(same(h, f) for f in fresh)] + fresh
    if len(merged) > MAX_CONNECTORS:
        raise ValueError(f"At most {MAX_CONNECTORS} connectors on an article.")
    return cloud.call("materials/article/connectors", {"articleId": article_id, "connectors": merged}, profile)


def catalogue(profile: Optional[str] = None) -> List[Dict[str, Any]]:
    """The categories, top then sub, each with articles and free counts; empty ones left out."""
    cats = cloud.call("materials/categories", {}, profile).get("categories", [])
    return [c for c in cats if c.get("articles")]


def free_parts(category: str = "", profile: Optional[str] = None) -> Dict[str, Any]:
    """What a design can take before anything is bought: free stock in the
    category, and what passive workspaces hold (reserved, not used lately)."""
    free = [{k: a.get(k) for k in ("id", "name", "category", "free", "unit", "location") if a.get(k) is not None}
            for a in stock("", category, profile) if (a.get("free") or 0) > 0 and not a.get("proposed")]
    held = cloud.call("materials/idle", {"category": category}, profile).get("parts", [])
    return {"free": free, "held_by_passive_workspaces": held}


def article(article_id: str, profile: Optional[str] = None) -> Dict[str, Any]:
    return cloud.call("materials/get", {"id": article_id}, profile)


def unit(unit_id: str, profile: Optional[str] = None) -> Dict[str, Any]:
    return cloud.call("materials/unit", {"id": unit_id}, profile)


def resolve(code: str, profile: Optional[str] = None) -> Dict[str, Any]:
    """What a scanned or typed code points at: one of our labels, an EAN, a maker's QR."""
    return cloud.call("materials/resolve", {"code": code}, profile)


def propose(articles: List[Dict[str, Any]], profile: Optional[str] = None) -> List[Dict[str, Any]]:
    """Articles a BOM import needs and the stock lacks (ADR-0014): made in the
    cloud with no stock, marked proposed until an admin accepts them. A name
    the stock has already gives the existing article."""
    return cloud.call("materials/propose", {"articles": articles}, profile).get("articles", [])


def boxes(q: str = "", workspace: str = "", profile: Optional[str] = None) -> List[Dict[str, Any]]:
    """The boxes, found by words; with a workspace (a product's title), only the ones marked for it."""
    space_id = space_of(workspace, profile)["id"] if workspace else ""
    return cloud.call("materials/boxes", {"q": q, "spaceId": space_id}, profile).get("boxes", [])


def box(code_or_id: str, profile: Optional[str] = None) -> Dict[str, Any]:
    """One box, by its id (x-…) or any code on its label."""
    ref = (code_or_id or "").strip()
    if not ref:
        raise ValueError("name a box: its id or the code on its label")
    if not ref.startswith("x-"):
        got = resolve(ref, profile)
        if got.get("status") != "box":
            raise ValueError(f"“{ref}” is not a box's code (it is {got.get('status', 'unknown')})")
        ref = got["id"]
    return cloud.call("materials/box", {"id": ref}, profile)


def space_of(title: str, profile: Optional[str] = None) -> Dict[str, Any]:
    space = cloud.space_by_slug(cloud.space_slug(title), profile)
    if space is None:
        raise NoSpace(f"the linked organisation has no workspace named “{title}”: create it there, "
                      "or give this one the same name")
    return space


def product_space(products: Any, p: str, profile: Optional[str] = None) -> Dict[str, Any]:
    """The cloud workspace a product here is: by the id the sync keeps, else by its title."""
    try:
        space, _ = edge_sync.space_of(products.kb, p, profile)
        if space:
            return space
    except (cloud.CloudError, AttributeError):
        pass
    return space_of(products.model(p)["product"]["title"], profile)


def bom(products: Any, p: str, profile: Optional[str] = None) -> Dict[str, Any]:
    """The product's parts list: each article its blocks and modules are built
    from, how many the model needs, what the product took, and what is free."""
    m = products.model(p)
    need: Dict[str, Dict[str, Any]] = {}
    for item in m["blocks"] + m["modules"]:
        if item.get("article"):
            line = need.setdefault(item["article"], {"article": item["article"], "need": 0, "for": []})
            line["need"] += item["quantity"]
            line["for"].append({"id": item["id"], "name": item["name"], "quantity": item["quantity"]})
    out: Dict[str, Any] = {"product": p, "lines": [], "space": None, "linked": True, "error": ""}
    if not need:
        return out
    try:
        space = product_space(products, p, profile)
        out["space"] = {"id": space["id"], "name": space.get("name")}
        catalogue = {a["id"]: a for a in stock(profile=profile)}
        took = {x["articleId"]: x for x in cloud.call("materials/product", {"spaceId": space["id"]}, profile).get("lines", [])}
    except (cloud.CloudError, NoSpace) as exc:
        catalogue, took = {}, {}
        out["linked"] = not isinstance(exc, cloud.NotLinked)
        out["error"] = ("This edge is not linked to a cloud yet: link it under Connections to see the stock."
                        if isinstance(exc, cloud.NotLinked) else str(exc))
    for aid, line in sorted(need.items(), key=lambda kv: kv[0]):
        a = catalogue.get(aid)
        t = took.get(aid, {})
        have = int(t.get("reserved", 0)) + int(t.get("consumed", 0))
        out["lines"].append({
            **line,
            "name": a["name"] if a else "", "tracking": a["tracking"] if a else "", "unit": a["unit"] if a else "",
            "free": int(a["free"]) if a else None, "reserved": int(t.get("reserved", 0)), "used": int(t.get("consumed", 0)),
            "missing": max(0, line["need"] - have), "known": bool(a),
            "units": [{"id": u["id"], "serial": u.get("serial"), "state": u["state"]} for u in t.get("units", [])],
        })
    return out


def take(products: Any, p: str, step: str, article_id: str, qty: Optional[int] = None,
         unit_id: Optional[str] = None, note: str = "", profile: Optional[str] = None) -> Dict[str, Any]:
    """Reserve, release or return parts for a product (the cloud refuses what
    is not free, or not taken)."""
    if step not in STEPS:
        raise ValueError(f"a step is one of {', '.join(STEPS)}")
    space = product_space(products, p, profile)
    body: Dict[str, Any] = {"spaceId": space["id"], "articleId": article_id, "note": note}
    if unit_id:
        body["unitId"] = unit_id
    else:
        body["qty"] = int(qty or 1)
    return cloud.call(f"materials/{step}", body, profile)


# ---- the intake (ADR-0022 in maker-5-shared) ---------------------------------

ITEM = re.compile(r"^i-[23456789abcdefghjkmnpqrstuvwxyz]{10}$")
PHOTO = re.compile(r"^[0-9a-f]{12}$")
MAX_PHOTO = 8 * 1024 * 1024


def _item_id(item_id: str) -> str:
    if not ITEM.match(item_id or ""):
        raise ValueError(f"no intake item {item_id!r}")
    return item_id


def intake(status: str = "", profile: Optional[str] = None) -> List[Dict[str, Any]]:
    """What was scanned at the shelf: open items (new, described), newest first; status "all" for every one."""
    return cloud.call("materials/intake/list", {"status": status}, profile).get("items", [])


def _cache(item_id: str) -> Path:
    d = kn.scope_dir() / "intake" / _item_id(item_id)
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def _fetch(url: str) -> bytes:
    """A photo from the organisation's storage, by its signed link (https, S3 only)."""
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or not (u.hostname or "").endswith(".amazonaws.com"):
        raise ValueError("a photo comes from the organisation's storage only")
    with urllib.request.urlopen(url, timeout=30) as res:  # noqa: S310 - checked above
        data = res.read(MAX_PHOTO + 1)
    if len(data) > MAX_PHOTO:
        raise ValueError("that photo is too large")
    return data


def intake_item(item_id: str, profile: Optional[str] = None) -> Dict[str, Any]:
    """One item with its photos, which are fetched once and kept here (local paths, not links)."""
    got = cloud.call("materials/intake/get", {"id": _item_id(item_id)}, profile)
    d = _cache(item_id)
    photos = []
    for p in got.get("photos") or []:
        if not PHOTO.match(str(p.get("id") or "")):
            continue
        f = d / f"{p['id']}.jpg"
        if not f.exists():
            f.write_bytes(_fetch(str(p.get("url") or "")))
        photos.append({"id": p["id"], "type": p.get("type") or "image/jpeg", "size": f.stat().st_size})
    return {"item": got.get("item") or {}, "photos": photos, "article": got.get("article")}


def photo(item_id: str, photo_id: str) -> Path:
    """A photo already fetched by intake_item(), for the page."""
    if not PHOTO.match(photo_id or ""):
        raise ValueError("no such photo")
    f = _cache(item_id) / f"{photo_id}.jpg"
    if not f.exists():
        intake_item(item_id)
    if not f.exists():
        raise ValueError("no such photo")
    return f


def describe(item_id: str, suggestion: Dict[str, Any], profile: Optional[str] = None) -> Dict[str, Any]:
    """What an item is: {what: device|box|bulk, articleId (an existing article) or article
    {name, category, manufacturer, mpn, unit, note, datasheet}, serial, qty, boxName,
    boxKind, sure {field: high|medium|low}, note}. Only a suggestion until it is checked in."""
    return cloud.call("materials/intake/describe", {"id": _item_id(item_id), "suggestion": suggestion or {}}, profile)


def check_in(item_id: str, suggestion: Optional[Dict[str, Any]] = None, place_id: Optional[str] = None,
             profile: Optional[str] = None) -> Dict[str, Any]:
    """The item into the stock, as described (or with the person's changes), in one step in the cloud.
    A "What is this?" item (ADR-0028) has no place yet: place_id says where it goes."""
    body: Dict[str, Any] = {"id": _item_id(item_id)}
    if suggestion:
        body["suggestion"] = suggestion
    if place_id:
        body["placeId"] = str(place_id)
    return cloud.call("materials/intake/checkin", body, profile)


def drop(item_id: str, profile: Optional[str] = None) -> Dict[str, Any]:
    return cloud.call("materials/intake/drop", {"id": _item_id(item_id)}, profile)
