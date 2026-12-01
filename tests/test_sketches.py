# SPDX-License-Identifier: GPL-3.0-or-later
"""The sketch pad (ADR-0032 in maker-5-shared): strokes checked, the SVG drawn
here from numbers only, the page's PNG kept for the chat."""

from __future__ import annotations

import base64
import stat
import xml.etree.ElementTree as ET

import pytest

from maker_5_edge import app as web
from maker_5_edge import products as pr
from maker_5_edge import sketches as sk

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
LINE = [{"c": "black", "s": [[100, 100, 0.2], [200, 120, 0.8], [300, 160, 0.5]]}, {"c": "red", "s": [[50, 50, 0.5]]}]


@pytest.fixture()
def product(tmp_path, monkeypatch):
    monkeypatch.setenv("MAKER5_EDGE_EDGE_DATA", str(tmp_path / "data"))
    return pr.Products().new_product("Gate bell")["product"]


def test_save_list_get_and_remove(product):
    got = sk.save(product, "", "  Gate  bell idea ", LINE, PNG)
    assert got["id"].startswith("sk-") and got["name"] == "Gate bell idea" and got["strokes"] == 2 and got["points"] == 4
    assert [m["id"] for m in sk.listing(product)] == [got["id"]]
    again = sk.get(product, got["id"])
    assert again["strokes"] == LINE
    d = sk.svg_path(product, got["id"]).parent
    assert stat.S_IMODE(d.stat().st_mode) == 0o700 and stat.S_IMODE((d / "strokes.json").stat().st_mode) == 0o600
    assert sk.png_path(product, got["id"]).read_bytes() == PNG
    changed = sk.save(product, got["id"], "Second try", LINE[:1], "data:image/png;base64," + base64.b64encode(PNG).decode())
    assert changed["id"] == got["id"] and changed["strokes"] == 1 and changed["made"] == got["made"]
    sk.remove(product, got["id"])
    assert sk.listing(product) == []
    with pytest.raises(sk.NotFound):
        sk.get(product, got["id"])


def test_the_svg_is_drawn_from_numbers_only(product):
    got = sk.save(product, "", 'A <b>"bold"</b> name', LINE, PNG)
    svg = sk.svg_path(product, got["id"]).read_text()
    root = ET.fromstring(svg)
    tags = {el.tag.rsplit("}", 1)[-1] for el in root.iter()}
    assert tags == {"svg", "title", "rect", "path"}
    assert root.find("{http://www.w3.org/2000/svg}title").text == 'A <b>"bold"</b> name'   # escaped, kept as text
    assert all(set(el.attrib) <= {"d", "fill", "stroke", "stroke-width", "stroke-linejoin", "x", "y", "width",
                                  "height", "viewBox"} for el in root.iter() if el.tag.endswith(("path", "rect")))


@pytest.mark.parametrize("strokes, why", [
    ("not a list", "a list"),
    ([{"c": "purple", "s": [[1, 1, 0.5]]}], "black"),
    ([{"c": "black", "s": []}], "black"),
    ([{"c": "black", "s": [[1, "2", 0.5]]}], "three numbers"),
    ([{"c": "black", "s": [[1, 2]]}], "three numbers"),
    ([{"c": "black", "s": [[1, float("nan"), 0.5]]}], "three numbers"),
    ([{"c": "black", "s": [[1, 1, 0.5]]}] * (sk.MAX_STROKES + 1), "at most"),
])
def test_bad_strokes_are_refused_with_the_reason(product, strokes, why):
    with pytest.raises(sk.SketchError, match=why):
        sk.save(product, "", "x", strokes, PNG)


def test_points_are_kept_on_the_board(product):
    got = sk.save(product, "", "x", [{"c": "blue", "s": [[-50, 5000, 3]]}], PNG)
    assert sk.get(product, got["id"])["strokes"][0]["s"] == [[0.0, sk.H, 1.0]]


@pytest.mark.parametrize("png", [b"GIF89a....", "data:image/png;base64,***", PNG + b"\x00" * sk.MAX_PNG])
def test_the_picture_must_be_a_small_png(product, png):
    with pytest.raises(sk.SketchError):
        sk.save(product, "", "x", LINE, png)


def test_no_product_no_sketch(product):
    with pytest.raises(sk.NotFound):
        sk.listing("no-such-product")
    with pytest.raises(sk.SketchError):
        sk.get(product, "../../etc")


def test_the_page_routes(product):
    c = web.app.test_client()
    r = c.post(f"/api/products/{product}/sketches",
               json={"name": "Wiring", "strokes": LINE, "png": base64.b64encode(PNG).decode()})
    assert r.status_code == 200, r.get_json()
    sid = r.get_json()["id"]
    assert [m["id"] for m in c.get(f"/api/products/{product}/sketches").get_json()] == [sid]
    svg = c.get(f"/api/products/{product}/sketches/{sid}/sketch.svg")
    assert svg.status_code == 200 and svg.mimetype == "image/svg+xml" and "default-src 'none'" in svg.headers["Content-Security-Policy"]
    assert c.get(f"/api/products/{product}/sketches/{sid}/sketch.png").data == PNG
    assert c.get(f"/api/products/{product}/sketches/{sid}/sketch.exe").status_code == 404
    assert c.post(f"/api/products/{product}/sketches", json={"strokes": [{"c": "pink", "s": [[1, 1, 1]]}],
                                                            "png": base64.b64encode(PNG).decode()}).status_code == 400
    assert c.get(f"/api/products/{product}/sketches/sk-00000000").status_code == 404
    assert c.delete(f"/api/products/{product}/sketches/{sid}").status_code == 200


def test_the_chat_sees_the_sketch(product, monkeypatch):
    from maker_5_edge import mcp_server
    got = sk.save(product, "", "Bell", LINE, PNG)
    monkeypatch.setattr(mcp_server, "_get", lambda path: sk.get(product, got["id"]) if path.endswith(got["id"]) else [])
    meta, image = mcp_server.sketch(product, got["id"])
    assert meta["name"] == "Bell" and "strokes" not in meta
    assert type(image).__name__ == "Image"
