#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 D-LAB-5
"""
mcp_server.py — MCP access to maker-5-edge.

Exposes the tool over stdio, so an agent can work on the same data a person has
open in the browser. The pure engine calls run in-process; everything that
touches files goes through the web server (core.mcp_bridge), which is started
on demand, so browser and agent never disagree about what is on disk.

    maker-5-edge-mcp                               # talks to 127.0.0.1:8773
    maker-5-edge-mcp --port 9000
    maker-5-edge-mcp --no-autostart                # fail instead of starting one
    python3 -m maker_5_edge.mcp_server            # the same, from a checkout

Register it in .mcp.json (a checkout already has one), or install the Claude
Code plugin, which brings this server and the skill together.

Nothing may be written to stdout: that is the MCP transport. Log to stderr.
"""

from __future__ import annotations

import argparse
import urllib.parse
from typing import Any, Dict, List, Optional

from mcp.server.mcpserver import MCPServer

from .core import mcp_bridge as web

server = MCPServer(
    name="maker-5-edge",
    instructions=(
        "Maker-5 Edge keeps the products of a hardware-and-software maker on "
        "this workstation. Each product is one model graph (Maker-5 ontology): "
        "hardware blocks, software modules, the interfaces that connect them, "
        "and proposals for changes. Read with products(), model() and "
        "selection() (what the person has open). Change with new_product, "
        "add_block, add_module, add_interface, rename and remove; the person "
        "confirms each one. Record a larger idea as propose(): only the person "
        "approves or rejects a proposal, on the page. Every saved state is a "
        "revision: revisions(), diff(), tag_revision(), restore(). Files the "
        "person drops for you are in inbox(); read them with read_file(). "
        "Parts: stock(), resolve_code(), link_article(), bom(), "
        "reserve_parts(), release_parts(), return_parts(). Boxes (read "
        "only): boxes(), box(). A BOM in Markdown: import_bom(). Hardware "
        "wiring: canvas(), place(), set_pins(), wire(); remove a wire with remove(). "
        "Fritzing parts: fritzing_search(), fritzing_part(), fritzing_use(). "
        "A block's picture: image_skill() first, then wokwi_search(), image_use(), image_draw(). "
        "Code on GitHub: repo_status(), repo_files(), repo_read(), repo_write(), repo_push(), "
        "repo_incoming(), repo_take_incoming(). On boards: deploy_targets(), deploy(). "
        "Sketches the person drew with a pen: sketches(), sketch() (you see it). "
        "What is plugged in over USB, to describe a part: usb_devices(); into the stock: usb_intake(). "
        "Articles and datasheets (each confirmed): save_article(), datasheet_template(), set_datasheet(), "
        "set_datasheet_text()."
    ),)

web.add_core_tools(server)

from .edge.mcp_tools import act, add_edge_tools  # edge layer
add_edge_tools(server)


def _q(x: str) -> str:
    return urllib.parse.quote(x, safe="")


def _p(product: str) -> str:
    return f"/api/products/{_q(product)}"


def _get(path: str):
    web.ensure_server()
    return web.call("GET", path)


def _clean(**kw) -> dict:
    return {k: v for k, v in kw.items() if v is not None and v != ""}


# ------------------------------------------------------------- reading ----

@server.tool()
def selection() -> dict:
    """What the person has open on the page: a product, an item in it, and
    the file they last dropped for you (read it with read_file)."""
    return _get("/api/selection")


@server.tool()
def products() -> list:
    """Every product on this edge: its id, title, status, how many blocks and
    modules it has, and how many proposals wait for a decision."""
    return _get("/api/products")


@server.tool()
def model(product: str) -> dict:
    """One product's model: its blocks (with kind), software modules,
    interfaces (with the blocks and modules each connects) and proposals
    (state, who made them, who decided). Ids are what the change tools take."""
    return _get(_p(product))


@server.tool()
def inbox() -> list:
    """The files the person gave you: the open product's and the shared
    inbox's. Each has an id, a name, the kind found in its content (kicad,
    step, csv, xlsx, turtle, json, pdf, text) and a short note."""
    return _get("/api/inbox")


@server.tool()
def read_file(file: str, offset: int = 0, limit: int = 20000) -> dict:
    """The text of a file from inbox(), in slices: `more` says whether to read on
    from offset + limit."""
    return _get(f"/api/inbox/{_q(file)}?offset={int(offset)}&limit={int(limit)}")


# ------------------------------------------------------------- changing ----

@server.tool()
def new_product(title: str) -> dict:
    """Start a product on an edge without a cloud of its own. On this edge
    workspaces are made in the cloud by an admin and appear here by
    themselves (refused here: say so, and point to the cloud's Settings)."""
    return act(f"New product “{title}”", "POST", "/api/products", {"title": title})


@server.tool()
def set_product(product: str, title: str = "", status: str = "") -> dict:
    """Set a product's status: active, done or archived. Its name is the
    cloud workspace's and changes there (a rename here is refused); its id
    and folder never change."""
    return act(f"Update product {product}", "POST", _p(product), _clean(title=title, status=status))


@server.tool()
def add_block(product: str, name: str, kind: str = "") -> dict:
    """A hardware block: a board, an enclosure, a sensor. kind is electronic
    or mechanical (leave it empty when it is not known)."""
    return act(f"Add block “{name}”", "POST", _p(product) + "/blocks", _clean(name=name, kind=kind))


@server.tool()
def add_module(product: str, name: str) -> dict:
    """A software module: firmware, a driver, an app."""
    return act(f"Add software module “{name}”", "POST", _p(product) + "/modules", {"name": name})


@server.tool()
def add_interface(product: str, name: str, connects: List[str]) -> dict:
    """An interface (a bus, a connector, an API) between at least two blocks
    or modules, given by their ids from model()."""
    return act(f"Add interface “{name}”", "POST", _p(product) + "/interfaces",
               {"name": name, "connects": list(connects)})


@server.tool()
def connect(product: str, interface: str, connects: List[str]) -> dict:
    """Set what an interface joins, replacing what it joined (at least two ids)."""
    return act(f"Reconnect {interface}", "POST", _p(product) + f"/interfaces/{_q(interface)}/connects",
               {"connects": list(connects)})


@server.tool()
def rename(product: str, item: str, name: str) -> dict:
    """Rename a block, module, interface or proposal."""
    return act(f"Rename {item} to “{name}”", "POST", _p(product) + f"/items/{_q(item)}/rename", {"name": name})


@server.tool()
def remove(product: str, item: str) -> dict:
    """Remove an item. A block or module that an interface still connects is
    refused: remove or reconnect the interface first."""
    return act(f"Remove {item}", "DELETE", _p(product) + f"/items/{_q(item)}", {})


@server.tool()
def propose(product: str, title: str, concerns: Optional[List[str]] = None) -> dict:
    """Record a proposal: a change you suggest, attributed to you, that waits
    for the person. It changes nothing else. Only the person approves or
    rejects it, on the page; there is no tool for that."""
    return act(f"Propose “{title}”", "POST", _p(product) + "/proposals",
               _clean(title=title, concerns=list(concerns or []) or None))


# --------------------------------------------------------------- parts ----
# The organisation's stock lives in the cloud (ADR-0008, ADR-0010 in maker-5-shared).

@server.tool()
def stock(query: str = "", category: str = "", connector: str = "") -> list:
    """The organisation's stock, shared by its workspaces: articles (id, name, category, maker, part
    number, place, connectors) with onHand, reserved and free. Search by words; a
    category is a code of catalogue(), a top one ("controllers") or a sub one
    ("controllers/sbc"); a top one holds its subs. connector is a code of
    connectors() ("usb-c", "barrel-55-25") or a group ("dc") for all of its own."""
    return _get("/api/stock?" + urllib.parse.urlencode(_clean(q=query, category=category, connector=connector)))


@server.tool()
def connectors(query: str = "", group: str = "") -> list:
    """The connectors the stock knows (ADR-0029), by group: usb, video, audio,
    ac (mains), dc, pc (inside a PC), net (network and radio), board. Each
    with its code, its name in en and de, and how to tell it from its
    look-alikes (tell). Search by words in any language ("hohlstecker 2.5",
    "kaltgeräte", "type-c"). The codes go into set_connectors() and stock()."""
    return _get("/api/connectors?" + urllib.parse.urlencode(_clean(q=query, group=group)))


@server.tool()
def set_connectors(article: str, connectors: List[Dict[str, Any]], mode: str = "add") -> dict:
    """Say what an article plugs in with; waits for Confirm. connectors: each
    {code (from connectors()), side: plug | socket, count}. A cable lists
    both ends, a power supply its output plug and its mains inlet, a power
    strip its sockets with the count. mode add keeps what the article has;
    replace sets the whole list. Take them from the datasheet, the product
    page, the photos or the person: never guess a barrel's size (5.5 × 2.1
    and 5.5 × 2.5 look the same). The cloud takes it only while the person
    who linked this edge is an admin of the organisation."""
    names = ", ".join(f"{c.get('count', 1)}× {c.get('code')}" + (f" {c['side']}" if c.get("side") else "") for c in connectors or [])
    return act(f"Connectors of {article}: {names or 'none'}" + (" (replacing the list)" if mode == "replace" else ""),
               "POST", f"/api/stock/{_q(article)}/connectors", {"connectors": connectors or [], "mode": mode})


@server.tool()
def catalogue() -> list:
    """The stock's categories (two levels: code "top" or "top/sub", label in
    en, de, fr) with how many articles each has and how many are free. Look
    here first to see what the organisation has."""
    return _get("/api/catalogue")


@server.tool()
def free_parts(category: str = "") -> dict:
    """What a new design can use before anything is bought: articles with
    free stock in a category, and parts that passive workspaces hold
    (reserved, but no edge used that workspace in 14 days), which a person
    may release there and take here."""
    return _get("/api/catalogue/free?" + urllib.parse.urlencode(_clean(category=category)))


@server.tool()
def stock_article(article: str) -> dict:
    """One article of the stock: its units (serial, state, product, firmware),
    its codes, which products took it, and what happened to it."""
    return _get(f"/api/stock/{_q(article)}")


@server.tool()
def boxes(query: str = "", workspace: str = "") -> list:
    """The organisation's boxes (cartons, bags, drawers with a large label):
    name, kind, where it is (place, or the box it sits in), the workspace it
    is marked for, and how many links and files it keeps. Search by words;
    give a workspace (a product's title) for only its boxes."""
    return _get("/api/boxes?" + urllib.parse.urlencode(_clean(q=query, workspace=workspace)))


@server.tool()
def box(box: str) -> dict:
    """One box, by its id (x-…) or the code on its label: the boxes it sits
    in, what it holds (units with what is installed in them, counted parts,
    other boxes), its links (firmware, CAD, schematic, datasheet, docs, repo)
    and its files, and what happened to it. Read only: parts are checked in
    and out on a phone, at the box."""
    return _get(f"/api/boxes/{_q(box)}")


@server.tool()
def resolve_code(code: str) -> dict:
    """What a code points at: one of our labels (HTTPS://MAKER5.CLOUD/T/…),
    an EAN/GTIN, a GS1 DataMatrix (GTIN and serial), a manufacturer's QR
    text, a serial number, nfc:<uid>. Returns its status (article, unit, box,
    blank, unknown) and the id; a product's barcode names the article."""
    return _get("/api/codes/resolve?" + urllib.parse.urlencode({"code": code}))


@server.tool()
def link_article(product: str, item: str, article: str, quantity: int = 1) -> dict:
    """Say which article of the stock a block or module is built from, and
    how many one product needs. An empty article removes the link."""
    return act(f"Build {item} from {article or 'nothing'}" + (f" × {quantity}" if article and quantity != 1 else ""),
               "POST", _p(product) + f"/items/{_q(item)}/article", {"article": article, "quantity": int(quantity or 1)})


@server.tool()
def import_bom(product: str, file: str = "", text: str = "") -> dict:
    """Import a bill of materials written as Markdown (## Hardware / ##
    Software, ### groups, a table in each) into a product: a file the person
    gave you (its inbox id) or the text. Shows what it would make, then asks
    the person to confirm: blocks with their supply (there, in hand, to buy),
    software modules with versions, and the articles the stock lacks, which
    are proposed in the cloud for an admin to accept."""
    web.ensure_server()
    pv = web.call("POST", _p(product) + "/import/bom", {"inbox": file} if file else {"text": text})
    if not isinstance(pv, dict) or "blocks" not in pv:
        return pv
    n = len(pv["blocks"]) + len(pv["modules"])
    new = sum(1 for b in pv["blocks"] + pv["tools"] if b.get("propose") and b.get("include_article", True))
    return act(f"Import the BOM: {len(pv['blocks'])} blocks, {len(pv['modules'])} modules"
               + (f", propose {new} articles" if new else "") + (f"; skip {len(pv['skipped'])} already there" if pv["skipped"] else ""),
               "POST", _p(product) + "/import/bom/apply", {"preview": pv}) if n or new else {"nothing": "every row is in the model already", **pv}


@server.tool()
def canvas(product: str) -> dict:
    """The hardware canvas: each block's place, notes and pins (ids
    <block>.<n>, names like GPIO17, roles, side left/right/bottom and place
    on it), and the wires between pins."""
    return _get(_p(product) + "/canvas")


@server.tool()
def repo_status(product: str) -> dict:
    """The workspace's GitHub repository: linked or not, its address and
    branch, the files changed since the last push, ahead and behind."""
    return _get(_p(product) + "/repo")


@server.tool()
def repo_incoming(product: str) -> dict:
    """What others changed in hardware/model.ttl on GitHub and the model does
    not have yet: the statements added and removed, and their commits."""
    return _get(_p(product) + "/repo/incoming")


@server.tool()
def repo_take_incoming(product: str) -> dict:
    """Propose bringing the GitHub changes into the model, in one revision."""
    return act("Bring the GitHub changes into the model", "POST", _p(product) + "/repo/incoming/take", {})


@server.tool()
def deploy_targets(product: str) -> list:
    """The boards the person set up to deploy to: id, block, host (or this
    computer), folder, restart and log commands, and the last deployment."""
    return _get(_p(product) + "/deploy")


@server.tool()
def deploy(product: str, target: str) -> dict:
    """Propose deploying software/ to a target: copied there, its restart
    command run, its log read back; the block records the commit."""
    return act(f"Deploy to {target}", "POST", _p(product) + f"/deploy/{_q(target)}", {})


@server.tool()
def repo_files(product: str) -> list:
    """The repository's files: path, size, tracked, and whether you may write
    it (only software/; hardware/ is written from the model)."""
    return _get(_p(product) + "/repo/files")


@server.tool()
def repo_read(product: str, path: str) -> dict:
    """One file of the repository, as text."""
    return _get(_p(product) + "/repo/file?" + urllib.parse.urlencode({"path": path}))


@server.tool()
def repo_write(product: str, path: str, text: str) -> dict:
    """Propose a file under software/, whole: it is written when the person
    confirms, and published with the next push. The repository is public."""
    return act(f"Write {path}", "POST", _p(product) + "/repo/file", {"path": path, "text": text})


@server.tool()
def repo_push(product: str, message: str) -> dict:
    """Propose a push: hardware/ is written again from the model, everything
    is checked for secrets and e-mail addresses, committed with this message
    and pushed with the person's GitHub login."""
    return act(f"Push to GitHub: {message[:80]}", "POST", _p(product) + "/repo/push", {"message": message})


# ---- the intake (ADR-0022): what was scanned at the shelf -------------------

@server.tool()
def intake_skill() -> str:
    """How to describe what was scanned at the shelf: read the photo and the
    note, reuse an article of the stock, and the rules of a suggestion. Read
    it before intake_describe."""
    from pathlib import Path
    return (Path(__file__).with_name("skill") / "intake.md").read_text(encoding="utf-8")


@server.tool()
def intake_list(status: str = "") -> list:
    """What was scanned at the shelf and waits: each item's id, its label
    (code and family: m5 for maker parts, dhc for smart-home devices), the
    shelf or box it went into, the note and count taken with it, how many
    photos, what the label pointed at already (known), and its status (new,
    described). status "all" for checked-in and dropped ones too."""
    return _get("/api/intake?" + urllib.parse.urlencode(_clean(status=status)))


@server.tool()
def intake_item(item: str) -> list:
    """One item of the intake with its photos, which you see: the item, the
    article it names already (if any), then each photo."""
    from mcp.server.mcpserver.utilities.types import Image
    got = _get(f"/api/intake/{_q(item)}")
    from . import materials as mt
    out: list = [got]
    for p in got.get("photos") or []:
        out.append(Image(path=str(mt.photo(item, p["id"]))))
    return out


@server.tool()
def intake_describe(item: str, suggestion: Dict[str, Any]) -> dict:
    """Say what an item is; it stays a suggestion until the person checks it
    in on the page. suggestion: {what: device | box | bulk, articleId (an
    existing article, from stock()) or article {name, category ("top/sub"
    from catalogue()), manufacturer, mpn, unit, note, datasheet}, serial,
    qty, boxName, boxKind (box, bag, folder, drawer), sure {field: high |
    medium | low}, note, orderLineId (the expected order line it arrived
    for, from orders_open(): its article and quantity fill in what you
    leave out)}. Read intake_skill() first."""
    return web.call("POST", f"/api/intake/{_q(item)}/describe", {"suggestion": suggestion})


@server.tool()
def sketches(product: str) -> list:
    """The product's sketches, newest first: id, name, when made and
    changed, how many strokes. The person draws them on the Sketch tab with
    a pen; look at one with sketch()."""
    return _get(f"{_p(product)}/sketches")


@server.tool()
def sketch(product: str, sketch: str) -> list:
    """One sketch, which you see: its name and stroke count, then the
    drawing. Say what you see (blocks, wires, labels, arrows) and ask what
    you can't read. A sketch changes nothing by itself: add what it shows
    with add_block(), add_module() and add_interface(), one by one, each
    waiting for the person's Confirm, or record a larger idea with propose()."""
    from mcp.server.mcpserver.utilities.types import Image
    from . import sketches as sk
    meta = _get(f"{_p(product)}/sketches/{_q(sketch)}")
    meta.pop("strokes", None)
    return [meta, Image(path=str(sk.png_path(product, sketch)))]


@server.tool()
def usb_devices() -> list:
    """What is plugged into this computer over USB now, to describe a thing
    the person holds: each device's usb_id (vendor:product), manufacturer
    and product as the device names itself, serial (its own, or a network
    adapter's MAC: serial_from says which), USB version, power drawn, and a
    category guess from its classes. A stick gives its size and model only,
    never its files. Hubs and the computer's own devices are left out."""
    return _get("/api/usb")


@server.tool()
def save_article(article: Dict[str, Any]) -> dict:
    """Make an article, or correct one: {id (a-…, to correct; leave out to
    make one), name, category ("top/sub" from catalogue()), manufacturer,
    mpn, tracking (serial or bulk), unit, note}. Only the fields given
    change. Look in stock() first: never make a second article for a thing
    the stock has. Waits for Confirm; the cloud takes it only from an edge
    an admin linked."""
    a = dict(article or {})
    what = f"Correct article {a['id']}" if a.get("id") else f"New article “{a.get('name', '')}”"
    return act(what, "POST", "/api/stock/articles", {"article": a})


@server.tool()
def set_datasheet(article: str, turtle: str) -> dict:
    """An article's datasheet values as Turtle (ADR-0026): the fields of
    datasheet_template(its category), each value a schema:PropertyValue
    with schema:propertyID (the field's iri) and its unit. Only what the device, its
    label, its box or the maker's page says; never a guess. Waits for Confirm."""
    return act(f"Datasheet of {article}", "POST", f"/api/stock/{_q(article)}/sheet", {"turtle": turtle})


@server.tool()
def set_datasheet_text(article: str, markdown: str) -> dict:
    """An article's datasheet as text for people, in Markdown: what was read
    from the device first, then the maker's published figures, saying which
    is which. Empty removes it. Waits for Confirm."""
    return act(f"Datasheet text of {article} ({len(markdown)} characters)", "POST",
               f"/api/stock/{_q(article)}/sheet-text", {"markdown": markdown})


@server.tool()
def usb_intake(port: str, place: str, article_id: str = "", article: Optional[Dict[str, Any]] = None,
               serial: str = "", note: str = "") -> dict:
    """Take the device plugged in at that USB port (from usb_devices()) into
    the stock, as one unit in place (a box or shelf, x-…, from boxes(); ask
    the person where it goes). article_id: the article it is, found with
    stock() (its maker and model, or its USB id in the note) or the number
    the person gave; with article as well, that article is corrected first.
    No article_id: article {name, category, manufacturer, mpn} makes a new
    one. serial: the device's own unless the person gives another. Show the
    person a table of what will happen first. Waits for Confirm; then
    set_datasheet_text() and set_datasheet() for a new article."""
    payload = {"port": port, "place": place, "article_id": article_id, "article": article or {}, "serial": serial, "note": note}
    what = f"existing {article_id}" if article_id else f"new “{(article or {}).get('name', '')}”"
    return act(f"Into the stock from USB {port}: {what}, in {place}", "POST", "/api/usb/intake", payload)


@server.tool()
def datasheet_template(category: str) -> list:
    """The datasheet fields an article of that category ("top/sub") is asked
    for, in the site form's order: code, iri (the value's schema:propertyID),
    labels, kind (number, range, text, choice, yesno), its unit (unitCode, or
    unitText where UN/CEFACT has none) and, for a choice, the choice codes."""
    from . import stock_writes as sw
    return sw.template(category)


@server.tool()
def supplier_read(file: str) -> dict:
    """A supplier's document from inbox() (an e-mail, a PDF) read for the
    stock (ADR-0024): the shop, its kind (order, shipment, invoice, service,
    other), number (ref) and date, its attachments, and each line with the
    stock's article it surely is (match), up to three that look alike
    (candidates, with a score), a line expected already (known), and a
    proposed action: expect, link or skip. A shop without a reader gives no
    lines but its text: read it and write the lines yourself. Writes nothing.
    Read intake_skill() first, section "Supplier documents"."""
    return web.call("POST", "/api/suppliers/preview", {"file": file})


@server.tool()
def supplier_apply(preview: Dict[str, Any]) -> dict:
    """Do what a supplier_read() preview says, as the person reviewed it: its
    supplier, ref, date and file, and lines each with action expect (a new
    order line; articleId when it is a known article), link (the stock's
    articleId: the part is ours already) or skip. Every attachment is
    uploaded once and put onto the linked articles and the expected lines.
    In the chat this is a PROPOSAL the person confirms with a click."""
    lines = [x for x in (preview.get("lines") or []) if isinstance(x, dict)]
    n = {a: sum(1 for x in lines if x.get("action") == a) for a in ("expect", "link")}
    what = ", ".join(f"{a} {n[a]}: " + "; ".join(str(x.get("title") or "")[:50] for x in lines if x.get("action") == a)
                     for a in ("expect", "link") if n[a])
    head = " ".join(str(preview.get(k) or "") for k in ("supplier", "ref")).strip() or "supplier document"
    return act(f"{head}: {what}" + (", with its documents" if preview.get("file") else ""),
               "POST", "/api/suppliers/apply", {"preview": preview})


@server.tool()
def picture_add(file: str, owner_id: str, what: str = "") -> dict:
    """Put a photo the person attached (an inbox file of kind image) onto a
    part in the cloud: an article a-… (what it looks like) or one unit u-…
    (its rating plate, its state). Find the part with stock(words) first;
    `what` names it for the person ("Thymio II, unit 2"). Only a photo the
    person gave: never one fetched from the web. In the chat this is a
    PROPOSAL the person confirms with a click."""
    return act(f"picture onto {what or owner_id}", "POST", "/api/pictures/add", {"file": file, "ownerId": owner_id})


@server.tool()
def orders_open() -> list:
    """What was ordered and is expected (ADR-0023): each line's id, title,
    the shop's article number (sku), quantity and how many arrived, what it
    is (device or bulk), the stock's article it is (articleId, articleName)
    or the new article it describes, and when it was ordered. An item of the
    intake that matches a line gets its id as orderLineId. Importing an order
    e-mail is the person's, on the Intake tab."""
    return _get("/api/orders")


@server.tool()
def image_skill() -> str:
    """How to give a block its picture: the libraries first, then a drawing
    from evidence, with the rules image_draw checks. Read it before image_use
    or image_draw."""
    from pathlib import Path
    return (Path(__file__).with_name("skill") / "part-image.md").read_text(encoding="utf-8")


@server.tool()
def wokwi_search(q: str) -> list:
    """Breadboard pictures of common boards and parts (the Wokwi elements,
    MIT): [{name, title, pins}], best matches first."""
    return _get("/api/wokwi/search?" + urllib.parse.urlencode({"q": q}))


@server.tool()
def wokwi_part(name: str) -> dict:
    """One Wokwi element: its title, licence and pins [{n, name, role, x, y}]
    (x and y as fractions of the picture)."""
    return _get("/api/wokwi/part?" + urllib.parse.urlencode({"name": name}))


@server.tool()
def image_use(product: str, block: str, kind: str, ref: str = "") -> dict:
    """Propose a block's picture: kind fritzing (ref: the part's path), wokwi
    (ref: the element's name), drawn (from its pins) or none. A library part
    brings its pins; the board's ports stay."""
    return act(f"Give {block} a picture ({kind}{' ' + ref if ref else ''})", "POST", _p(product) + "/canvas/image",
               {"block": block, "kind": kind, "ref": ref})


@server.tool()
def image_draw(product: str, block: str, svg: str) -> dict:
    """Propose your SVG drawing of a block. It must follow image_skill()'s
    rules: shapes and text only, a viewBox, each of the block's pins marked
    once with data-pin="<n>". A refusal says what to fix."""
    from . import drawing
    pins = next((b["pins"] for b in _get(_p(product) + "/canvas")["blocks"] if b["id"] == block), None)
    if pins is None:
        return {"errors": [f"no block {block}"]}
    try:
        drawing.clean(svg, pins)                                  # refused here, before it is proposed
    except drawing.DrawingError as e:
        return {"errors": [str(e)]}
    return act(f"Draw {block} ({len(svg)} characters of SVG)", "POST", _p(product) + "/canvas/image",
               {"block": block, "kind": "agent", "svg": svg})


@server.tool()
def fritzing_search(q: str) -> list:
    """Parts of the Fritzing parts library whose name has every word: [{path,
    name, folder}], core parts first. The library is fetched from GitHub."""
    return _get("/api/fritzing/search?" + urllib.parse.urlencode({"q": q}))


@server.tool()
def fritzing_part(path: str) -> dict:
    """One Fritzing part: its title, authors, licence and pins [{n, name, role}]."""
    return _get("/api/fritzing/part?" + urllib.parse.urlencode({"path": path}))


@server.tool()
def fritzing_use(product: str, block: str, path: str) -> dict:
    """Propose that a block takes a Fritzing part: its pins replace the
    block's (a wired pin must stay) and the canvas shows its picture."""
    return act(f"Give {block} the Fritzing part {path}", "POST", _p(product) + "/canvas/fritzing",
               {"block": block, "path": path})


@server.tool()
def place(product: str, block: str, x: int, y: int) -> dict:
    """Propose where a block sits on the hardware canvas (x right, y down).
    Placed for the first time, it gets the pins of its part from the parts
    library. The person confirms it."""
    return act(f"Place {block} at {int(x)}, {int(y)}", "POST", _p(product) + "/canvas/place",
               {"block": block, "x": int(x), "y": int(y)})


@server.tool()
def wire(product: str, pin_from: str, pin_to: str, color: str = "", interface: str = "") -> dict:
    """Propose a wire between two pins (ids from canvas()), in a colour,
    optionally as part of an interface. The person confirms it."""
    return act(f"Wire {pin_from} → {pin_to}" + (f" ({color})" if color else ""), "POST", _p(product) + "/wires",
               {"from": pin_from, "to": pin_to, "color": color, "interface": interface})


@server.tool()
def set_pins(product: str, block: str, pins: List[Dict]) -> dict:
    """Propose a block's pins: [{n, name, role, side}] with role power, ground,
    signal, audio, video or data, and side left, right or bottom (on a side
    the pins follow their numbers; without one a long header has its odd pins
    left and even right). A wired pin cannot be dropped."""
    return act(f"Set {len(pins)} pins on {block}", "POST", _p(product) + "/canvas/pins", {"block": block, "pins": pins})


@server.tool()
def set_notes(product: str, block: str, notes: str) -> dict:
    """Propose a block's notes (what it is for, how it is wired, what to
    check), at most 1000 characters; empty removes them. canvas() gives them."""
    return act(f"Notes on {block}", "POST", _p(product) + "/canvas/notes", {"block": block, "notes": notes})


@server.tool()
def bom(product: str) -> dict:
    """The product's parts list: per article, what the model needs, what the
    product reserved and used, how many are free, and what is missing."""
    return _get(_p(product) + "/bom")


def _parts(step: str, product: str, article: str, qty: int, unit: str, note: str) -> dict:
    what = f"unit {unit}" if unit else f"{int(qty or 1)} × {article}"
    return act(f"{step.capitalize()} {what} for {product}", "POST", _p(product) + f"/parts/{step}",
               _clean(article=article, qty=None if unit else int(qty or 1), unit=unit, note=note))


@server.tool()
def reserve_parts(product: str, article: str, qty: int = 1, unit: str = "", note: str = "") -> dict:
    """Put parts aside for the product: a quantity of a bulk article, or one
    unit of a serialised article. The cloud refuses what is not free."""
    return _parts("reserve", product, article, qty, unit, note)


@server.tool()
def release_parts(product: str, article: str, qty: int = 1, unit: str = "", note: str = "") -> dict:
    """Give a reservation back to the stock."""
    return _parts("release", product, article, qty, unit, note)


@server.tool()
def return_parts(product: str, article: str, qty: int = 1, unit: str = "", note: str = "") -> dict:
    """Give back parts the product used (taken out of a prototype)."""
    return _parts("return", product, article, qty, unit, note)


# ------------------------------------------------------------- history ----

@server.tool()
def revisions(product: str) -> list:
    """Every saved state of the model, newest first: number, when, who,
    through what (page, chat, mcp), a one-line summary, and its tags. A
    frozen tag is a baseline (e.g. "Prototype A")."""
    return _get(_p(product) + "/revisions")


@server.tool()
def diff(product: str, from_revision: str, to_revision: str = "latest") -> dict:
    """What changed between two revisions (numbers or tag names): nodes
    added, removed, and changed with each property's values before and after."""
    return _get(_p(product) + "/diff?" + urllib.parse.urlencode({"from": from_revision, "to": to_revision}))


@server.tool()
def tag_revision(product: str, revision: int, name: str, frozen: bool = False) -> dict:
    """Name a revision. frozen=True makes it a baseline that never moves:
    only for a state the person calls a prototype or a release."""
    return act(f"Tag revision {revision} of {product} \"{name}\"" + (" (baseline)" if frozen else ""), "POST",
               _p(product) + f"/revisions/{int(revision)}/tag", {"name": name, "frozen": bool(frozen)})


@server.tool()
def restore(product: str, revision: int) -> dict:
    """Make the model what it was at a revision. History is kept: this adds
    a new revision with that content."""
    return act(f"Restore {product} to revision {revision}", "POST",
               _p(product) + f"/revisions/{int(revision)}/restore", {})


def main() -> int:
    ap = argparse.ArgumentParser(prog="maker-5-edge-mcp",
                                 description=__doc__.strip().splitlines()[0])
    ap.add_argument("--url", help="web server base URL (overrides --port)")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--no-autostart", action="store_true",
                    help="fail rather than start a web server that is not running")
    args = ap.parse_args()
    web.configure(port=args.port, url=args.url, autostart=not args.no_autostart)
    web.log(f"serving MCP over stdio, web server at {web.BASE}")
    web.start_heartbeat()
    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
