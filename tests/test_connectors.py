# SPDX-License-Identifier: GPL-3.0-or-later
"""Connectors (ADR-0029 in maker-5-shared): looked up in this edge's copy of
the ontology, filtered in the stock, set on an article through the cloud,
which takes it only from an edge an admin linked."""

from __future__ import annotations

import pytest

from maker_5_edge import materials as mt
from maker_5_edge.app import app

ART = "a-aaaaaaaaaa"


@pytest.fixture
def cloud(monkeypatch):
    calls = []

    def call(path, body, profile=None):
        calls.append((path, body))
        if path == "materials/get":
            return {"article": {"id": ART, "connectors": [{"c": "usb-a", "side": "plug"}, {"c": "usb-c", "side": "plug"}]}}
        return {"id": ART, "connectors": body.get("connectors"), "articles": []}
    monkeypatch.setattr(mt.cloud, "call", call)
    return calls


def test_the_list_comes_from_the_ontology_and_is_searched_in_any_language():
    every = mt.connectors()
    assert len(every) >= 90 and all(c["group"] for c in every), "groups are not connectors"
    assert any(c["code"] == "iec-c13" for c in mt.connectors("kaltgeräte"))
    assert {c["group"] for c in mt.connectors(group="usb")} == {"usb"}
    assert all("tell" in c for c in mt.connectors("barrel 5.5"))


def test_the_stock_filters_by_connector(cloud):
    app.test_client().get("/api/stock?connector=dc")
    assert cloud[-1] == ("materials/list", {"q": "", "category": "", "connector": "dc"})


def test_connectors_are_added_to_what_the_article_has(cloud):
    r = app.test_client().post(f"/api/stock/{ART}/connectors", json={"connectors": [
        {"code": "usb-c", "side": "plug", "count": 2}, {"code": "schuko", "side": "socket", "count": 3}]})
    assert r.status_code == 200
    path, sent = cloud[-1]
    assert path == "materials/article/connectors"
    assert sent["connectors"] == [{"c": "usb-a", "side": "plug"}, {"c": "usb-c", "side": "plug", "n": 2},
                                  {"c": "schuko", "side": "socket", "n": 3}]


def test_replace_sets_the_whole_list_without_reading_it(cloud):
    mt.set_connectors(ART, [{"code": "usb-c"}], "replace")
    assert cloud == [("materials/article/connectors", {"articleId": ART, "connectors": [{"c": "usb-c"}]})]


@pytest.mark.parametrize("given", [[{"code": "warp-drive"}], [{"code": "usb-c", "side": "both"}],
                                   [{"code": "usb-c", "count": 0}], [{"code": "usb"}]])
def test_nothing_unknown_reaches_the_cloud(cloud, given):
    r = app.test_client().post(f"/api/stock/{ART}/connectors", json={"connectors": given})
    assert r.status_code == 400 and not cloud


def test_an_article_is_named_by_its_id(cloud):
    with pytest.raises(ValueError):
        mt.set_connectors("../x", [{"code": "usb-c"}])


def test_mains_plugs_that_fit_both_german_and_french_sockets():
    from maker_5_edge import materials
    by = {c["code"]: c for c in materials.connectors(group="ac")}
    for code in ("cee-7-7", "cee-7-17", "euro"):
        assert by[code]["fits"] == ["french-e", "schuko"], code
    assert "fits" not in by["schuko"], "an old Schuko-only plug fits only its own"
    cards = {c["code"] for c in materials.connectors(group="card")}
    assert {"sd", "microsd", "memory-stick", "xd", "cf", "smart-card", "sim"} <= cards
