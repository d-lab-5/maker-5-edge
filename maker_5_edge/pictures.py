# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 D-LAB-5
"""
pictures.py — a photo the person gave the edge (the chat's 📎) onto a part
in the cloud: an article (what it looks like) or one unit (its rating plate).

The chat only proposes it; the person's click runs add(). The photo goes to
the cloud's signed link, privately for the organisation, and leaves the
inbox. The agent never fetches a picture from the web: a shop's or a maker's
photo is theirs.

    add(file, owner_id)     the inbox photo onto article a-… or unit u-…
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional

from . import inbox as ib
from .edge import cloud
from .suppliers import _put

MAX_BYTES = 8 * 1024 * 1024
OWNER = re.compile(r"^[au]-[23456789abcdefghjkmnpqrstuvwxyz]{10}$")
TYPES = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"))


class PictureError(ValueError):
    """The picture can't go on as asked: say why."""


def image_type(data: bytes) -> Optional[str]:
    """JPEG, PNG or WebP, from its first bytes; None for anything else."""
    for magic, t in TYPES:
        if data.startswith(magic):
            return t
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def add(file: str, owner_id: str, forget: bool = True, profile: Optional[str] = None) -> Dict[str, Any]:
    """The inbox photo `file` onto the article or unit `owner_id`."""
    owner_id = str(owner_id or "").strip()
    if not OWNER.match(owner_id):
        raise PictureError("a picture goes onto an article (a-…) or a unit (u-…)")
    ib.meta(file)                                        # NotFound when it is not in the inbox
    data = (ib._dir(file) / "file").read_bytes()
    ctype = image_type(data)
    if not ctype:
        raise PictureError("that file is no JPEG, PNG or WebP photo")
    if len(data) > MAX_BYTES:
        raise PictureError("a picture is up to 8 MB: take it smaller, or attach it on the part's card")
    up = cloud.call("materials/picture/upload", {"ownerId": owner_id, "type": ctype, "size": len(data)}, profile)
    _put(up["url"], data, ctype)
    got = cloud.call("materials/picture/done", {"ownerId": owner_id, "pictureId": up["pictureId"], "type": ctype}, profile)
    if forget:
        ib.remove(file)
    return {"owner": owner_id, "picture": got.get("id"), "forgot": forget}
