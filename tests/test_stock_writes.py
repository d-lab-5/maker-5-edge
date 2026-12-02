# SPDX-License-Identifier: GPL-3.0-or-later
"""The stock written from the chat (ADR-0033 in maker-5-shared): articles,
datasheets, and what is plugged in over USB taken in. The cloud is faked;
ids, names and serials are invented."""

from __future__ import annotations

import pytest

from maker_5_edge import stock_writes as sw
from maker_5_edge.edge import settings

from test_usb import dev

ART = "a-abcdefghjk"
PLACE = "x-abcdefghjk"


@pytest.fixture()
def cloud(monkeypatch):
    calls = []

    def call(route, body, profile=None):
        calls.append((route, body))
        if route == "materials/article/save":
            return {"id": body["article"].get("id") or "a-newnewnewn", **body["article"]}
        if route == "materials/intake/ask":
            return {"id": "i-abcdefghjk", "ask": True}
        if route == "materials/intake/checkin":
            return {"kind": "unit", "id": "u-abcdefghjk", "articleId": body["suggestion"]["articleId"]}
        return {"ok": True}

    monkeypatch.setattr(sw.cloud, "call", call)
    return calls


@pytest.fixture()
def plugged(tmp_path):
    dev(tmp_path, "1-1", maker="Example", title="Phone X", serial="PH-0001", ifaces=[("ff", "00")], names=["MTP"])
    return tmp_path


def test_a_known_article_gets_one_unit_with_the_devices_serial(cloud, plugged):
    got = sw.usb_intake("1-1", PLACE, article_id=ART, root=plugged)
    assert got == {"item": "i-abcdefghjk", "article": ART, "unit": "u-abcdefghjk", "serial": "PH-0001",
                   "place": PLACE, "device": "1234:abcd"}
    routes = [r for r, _ in cloud]
    assert routes == ["materials/intake/ask", "materials/intake/checkin"]          # nothing made, nothing changed
    ask, checkin = cloud[0][1], cloud[1][1]
    assert "Example Phone X" in ask["note"] and "USB id 1234:abcd" in ask["note"] and ask["placeId"] == PLACE
    assert checkin["suggestion"] == {"what": "device", "articleId": ART, "serial": "PH-0001"}


def test_an_article_given_with_fields_is_corrected_first(cloud, plugged):
    sw.usb_intake("1-1", PLACE, article_id=ART, article={"mpn": "PX-1", "category": "controllers/phones"}, root=plugged)
    assert cloud[0] == ("materials/article/save", {"article": {"mpn": "PX-1", "category": "controllers/phones", "id": ART}})


def test_no_article_makes_one_tracked_by_serial(cloud, plugged):
    got = sw.usb_intake("1-1", PLACE, article={"name": "Phone X", "category": "controllers/phones"}, serial="OWN-9", root=plugged)
    assert cloud[0] == ("materials/article/save", {"article": {"name": "Phone X", "category": "controllers/phones", "tracking": "serial"}})
    assert got["article"] == "a-newnewnewn" and got["serial"] == "OWN-9"


@pytest.mark.parametrize("kw, why", [
    ({"port": "9-9"}, "Nothing is plugged in"),
    ({"place": "shelf 3"}, "x-"),
    ({"article_id": "K3V9J6"}, "a-"),
    ({"article_id": ""}, "at least a name"),
])
def test_refused_with_the_reason(cloud, plugged, kw, why):
    args = {"port": "1-1", "place": PLACE, "article_id": ART, **kw}
    with pytest.raises(ValueError, match=why):
        sw.usb_intake(args["port"], args["place"], article_id=args["article_id"], root=plugged)
    assert cloud == []


def test_articles_and_datasheets(cloud):
    sw.save_article({"id": ART, "note": "Checked"})
    sw.set_datasheet_text(ART, "# Phone X\n")
    sw.set_datasheet(ART, "@prefix schema: <https://schema.org/> .")
    assert [r for r, _ in cloud] == ["materials/article/save", "materials/article/sheetMd", "materials/article/sheet"]
    with pytest.raises(ValueError, match="no field"):
        sw.save_article({"name": "X", "onHand": 5})
    with pytest.raises(ValueError, match="needs a name"):
        sw.save_article({"category": "other"})
    with pytest.raises(ValueError):
        sw.set_datasheet(ART, "  ")


def test_the_template_of_a_subcategory_has_its_top_and_its_own_fields():
    codes = [f["code"] for f in sw.template("peripherals/mice")]
    assert codes[:5] == ["length", "width", "height", "weight", "operating-temperature"]
    assert codes.index("connection") < codes.index("dpi")
    holder = next(f for f in sw.template("peripherals") if f["code"] == "battery-holder")
    assert "aa" in holder["choices"]
    with pytest.raises(ValueError):
        sw.template("no/such")


def test_the_chat_may_propose_these_and_only_these():
    from maker_5_edge.edge import chat
    for path in ("/api/stock/articles", f"/api/stock/{ART}/sheet", f"/api/stock/{ART}/sheet-text", "/api/usb/intake"):
        assert chat.allowed("POST", path), path
    assert not chat.allowed("POST", "/api/intake/i-abcdefghjk/checkin")
    assert settings.CHAT_ALLOWED
