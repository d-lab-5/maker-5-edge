# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 D-LAB-5
"""
usb.py — what is plugged into this computer over USB, to describe a part at
intake (ADR-0028 in maker-5-shared): a mouse, a keyboard, a pen tablet, a
Wi-Fi adapter, a stick.

    devices(root)       the plugged-in devices, read from sysfs

Read only, from /sys/bus/usb/devices: the ids, the names the device gives,
its serial, its USB version, the power it draws and its interface classes.
Hubs and the computer's own devices (its camera, fingerprint reader and
Bluetooth, on ports the firmware marks "fixed") are left out.

A storage device gives its size and model only. Nothing here mounts it or
lists its files: what is on a stick is its owner's. A network adapter often
has no USB serial; its MAC address is its serial then.

The category is a guess from the classes, for the person to confirm. A
phone or tablet is known by MTP or PTP (how it shares its files and photos)
or Android's debug bridge; a camera that speaks PTP is guessed a phone too.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path("/sys/bus/usb/devices")
DEVICE = re.compile(r"^\d+-\d+(\.\d+)*$")          # 3-1, 3-1.2; not usb3 (a root hub), not 3-1:1.0 (an interface)
HUB, AUDIO, HID, PRINTER, STORAGE, VIDEO, WIRELESS = "09", "01", "03", "07", "08", "0e", "e0"
NETWORK = ("02", "0a")                               # CDC: USB Ethernet and modems
HID_KEYBOARD, HID_MOUSE = "01", "02"
PEN_TABLET_VENDORS = {"056a"}                        # Wacom
STILL_IMAGE = "06"                                   # PTP and MTP: how a phone or tablet shares its photos and files


def _phone(ifaces: List[Dict[str, str]]) -> bool:
    """A phone or tablet: it offers MTP or PTP (its files, its photos) or Android's debug bridge."""
    return any(i["class"] == STILL_IMAGE or i.get("name", "").upper() in ("MTP", "PTP", "ADB INTERFACE")
               or (i["class"] == "ff" and i.get("subclass") == "42" and i["protocol"] == "01") for i in ifaces)
MAX_TEXT = 120


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace").strip()[:MAX_TEXT]
    except OSError:
        return ""


def _interfaces(d: Path) -> List[Dict[str, str]]:
    out = []
    for i in sorted(d.parent.glob(f"{d.name}:*")):
        out.append({"class": _read(i / "bInterfaceClass").lower(), "subclass": _read(i / "bInterfaceSubClass").lower(),
                    "protocol": _read(i / "bInterfaceProtocol").lower(), "name": _read(i / "interface"), "path": str(i)})
    return out


def _nets(ifaces: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    nets = []
    for i in ifaces:
        for n in sorted(Path(i["path"]).glob("net/*")):
            nets.append({"name": n.name, "mac": _read(n / "address"),
                         "wireless": (n / "wireless").exists() or (n / "phy80211").exists()})
    return nets


def _disks(ifaces: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    """Size and model of the device's disks: nothing about what is on them."""
    disks = []
    for i in ifaces:
        for b in sorted(Path(i["path"]).glob("host*/target*/*/block/*")):
            sectors = _read(b / "size")
            size = int(sectors) * 512 if sectors.isdigit() else 0
            if size:
                disks.append({"size_gb": round(size / 1e9, 1), "model": _read(b.parent.parent / "model"),
                              "vendor": _read(b.parent.parent / "vendor")})
    return disks


def guess(vendor: str, ifaces: List[Dict[str, str]], nets: List[Dict[str, Any]]) -> str:
    """An article category for the device, from its interface classes."""
    classes = {i["class"] for i in ifaces}
    hid = {i["protocol"] for i in ifaces if i["class"] == HID}
    if vendor in PEN_TABLET_VENDORS and HID in classes:
        return "peripherals/pen-tablets"
    if _phone(ifaces):                               # before nets: a phone that shares its connection is still a phone
        return "controllers/phones"
    if nets:
        return "communication/networking"
    if VIDEO in classes:
        return "peripherals/webcams"
    if STORAGE in classes:
        return "controllers/storage"
    if PRINTER in classes:
        return "peripherals/printers"
    if AUDIO in classes:
        return "peripherals/headsets"
    if HID_MOUSE in hid and HID_KEYBOARD not in hid:
        return "peripherals/mice"
    if HID_KEYBOARD in hid and HID_MOUSE not in hid:
        return "peripherals/keyboards"
    if HID in classes:
        return "peripherals"                         # a receiver for both, a game controller: the person says
    if classes & set(NETWORK) or WIRELESS in classes:
        return "communication/networking"
    return ""


def devices(root: Optional[Path] = None) -> List[Dict[str, Any]]:
    """The devices plugged in now, each: usb_id, manufacturer, product, serial,
    usb (version), power_ma, category (a guess), port, and nets or disks when
    it has them."""
    root = root or ROOT
    out = []
    if not root.is_dir():
        return out
    for d in sorted(root.iterdir(), key=lambda p: [int(x) for x in re.split(r"[-.]", p.name) if x.isdigit()]):
        if not DEVICE.match(d.name):
            continue
        if _read(d / "bDeviceClass").lower() == HUB or _read(d / "removable") == "fixed":
            continue
        vendor, product_id = _read(d / "idVendor").lower(), _read(d / "idProduct").lower()
        if not vendor:
            continue
        ifaces = _interfaces(d)
        if ifaces and all(i["class"] == HUB for i in ifaces):
            continue
        nets, disks = _nets(ifaces), _disks(ifaces)
        serial = _read(d / "serial")
        power = _read(d / "bMaxPower")
        dev: Dict[str, Any] = {
            "port": d.name,
            "usb_id": f"{vendor}:{product_id}",
            "manufacturer": _read(d / "manufacturer"),
            "product": _read(d / "product"),
            "serial": serial or next((n["mac"] for n in nets if n["mac"]), ""),
            "serial_from": "usb" if serial else ("mac" if nets else ""),
            "usb": _read(d / "version"),
            "power_ma": int(re.sub(r"\D", "", power) or 0),
            "category": guess(vendor, ifaces, nets),
        }
        if nets:
            dev["nets"] = nets
        if disks:
            dev["disks"] = disks
        out.append(dev)
    return out
