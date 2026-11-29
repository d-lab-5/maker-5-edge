# SPDX-License-Identifier: GPL-3.0-or-later
"""A photo from the chat's 📎 onto a part in the cloud (pictures.py). The cloud
is a fake; the photo is a few made-up bytes."""

from __future__ import annotations

import re

import pytest

from maker_5_edge import app as web
from maker_5_edge import inbox as ib
from maker_5_edge import pictures as pics
from maker_5_edge.edge import cloud, settings

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200


@pytest.fixture
def edge(tmp_path, monkeypatch):
    monkeypatch.setenv("MAKER5_EDGE_EDGE_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(settings, "SYNC_SCOPE", "shared")
    calls = []

    def call(path, body=None, profile=None):
        calls.append((path, body))
        if path.endswith("picture/upload"):
            return {"pictureId": "0123456789ab", "url": "https://storage.example.org/signed"}
        return {"id": body["pictureId"]}
    monkeypatch.setattr(cloud, "call", call)
    puts = []
    monkeypatch.setattr(pics, "_put", lambda url, data, ctype: puts.append((url, len(data), ctype)))
    return {"calls": calls, "puts": puts}


def test_a_photo_is_an_image_in_the_inbox(edge):
    fid = ib.add("plate.jpg", JPEG)["id"]
    assert ib.meta(fid)["kind"] == "image"


def test_a_photo_goes_onto_a_unit_and_leaves_the_inbox(edge):
    fid = ib.add("plate.jpg", JPEG)["id"]
    got = pics.add(fid, "u-23456789ab")
    assert got["picture"] == "0123456789ab"
    assert edge["puts"] == [("https://storage.example.org/signed", len(JPEG), "image/jpeg")]
    assert [p for p, _ in edge["calls"]] == ["materials/picture/upload", "materials/picture/done"]
    with pytest.raises(ib.NotFound):
        ib.meta(fid)


def test_only_a_photo_and_only_onto_a_part(edge):
    with pytest.raises(pics.PictureError):
        pics.add(ib.add("plate.jpg", JPEG)["id"], "b-23456789ab")
    with pytest.raises(pics.PictureError):
        pics.add(ib.add("notes.txt", b"just text")["id"], "a-23456789ab")
    assert not edge["calls"]


def test_the_chat_may_only_propose_it():
    assert any(m == "POST" and re.fullmatch(rx, "/api/pictures/add") for m, rx in settings.CHAT_ALLOWED)
    c = web.app.test_client()
    assert c.post("/api/pictures/add", json={"file": "nope", "ownerId": "u-23456789ab"}).status_code in (400, 404)
