# SPDX-License-Identifier: GPL-3.0-or-later
"""usb.py on a made-up sysfs tree: invented ids, names and serials only."""

from pathlib import Path

from maker_5_edge import usb


def dev(root: Path, name: str, *, vendor="1234", product="abcd", cls="00", removable="removable",
        maker="", title="", serial="", ifaces=(), names=()):
    d = root / name
    d.mkdir(parents=True)
    for k, v in {"idVendor": vendor, "idProduct": product, "bDeviceClass": cls, "removable": removable,
                 "manufacturer": maker, "product": title, "serial": serial, "version": " 2.00",
                 "bMaxPower": "100mA"}.items():
        if v:
            (d / k).write_text(v + "\n")
    for n, (icls, proto) in enumerate(ifaces):
        i = root / f"{name}:1.{n}"
        i.mkdir()
        (i / "bInterfaceClass").write_text(icls + "\n")
        (i / "bInterfaceProtocol").write_text(proto + "\n")
        if n < len(names) and names[n]:
            (i / "interface").write_text(names[n] + "\n")
    return d


def test_plugged_in_devices_with_a_guess(tmp_path):
    dev(tmp_path, "usb3", cls="09")                                              # a root hub
    dev(tmp_path, "3-1", vendor="056a", maker="Example Co.", title="Pen Tablet M", ifaces=[("03", "02"), ("03", "00")])
    dev(tmp_path, "3-2", title="Example Mouse", ifaces=[("03", "02")])
    dev(tmp_path, "3-3", title="Example Keyboard", serial="EX-0001", ifaces=[("03", "01")])
    dev(tmp_path, "3-4", cls="09", title="Example Hub")
    dev(tmp_path, "3-5", title="Built-in Camera", removable="fixed", ifaces=[("0e", "00")])
    dev(tmp_path, "3-6", title="Example Webcam", ifaces=[("0e", "00"), ("01", "00")])
    got = {d["product"]: d for d in usb.devices(tmp_path)}
    assert set(got) == {"Pen Tablet M", "Example Mouse", "Example Keyboard", "Example Webcam"}
    assert got["Pen Tablet M"]["category"] == "peripherals/pen-tablets"
    assert got["Pen Tablet M"]["usb_id"] == "056a:abcd" and got["Pen Tablet M"]["usb"] == "2.00"
    assert got["Example Mouse"]["category"] == "peripherals/mice"
    assert got["Example Keyboard"]["category"] == "peripherals/keyboards"
    assert got["Example Keyboard"]["serial"] == "EX-0001" and got["Example Keyboard"]["serial_from"] == "usb"
    assert got["Example Webcam"]["category"] == "peripherals/webcams"
    assert got["Example Mouse"]["power_ma"] == 100


def test_a_wifi_adapter_has_its_mac_as_serial(tmp_path):
    dev(tmp_path, "1-2", title="Example WLAN", ifaces=[("ff", "ff")])
    n = tmp_path / "1-2:1.0" / "net" / "wlx0"
    n.mkdir(parents=True)
    (n / "address").write_text("02:00:00:00:00:01\n")
    (n / "wireless").mkdir()
    [d] = usb.devices(tmp_path)
    assert d["serial"] == "02:00:00:00:00:01" and d["serial_from"] == "mac"
    assert d["category"] == "communication/networking"


def test_a_stick_gives_its_size_and_model_never_its_files(tmp_path):
    dev(tmp_path, "2-1", title="Example Stick", ifaces=[("08", "50")])
    s = tmp_path / "2-1:1.0" / "host9" / "target9:0:0" / "9:0:0:0"
    (s / "block" / "sdz").mkdir(parents=True)
    (s / "block" / "sdz" / "size").write_text("15633408\n")                    # 8 GB in 512-byte sectors
    (s / "model").write_text("Example Disk\n")
    (s / "vendor").write_text("Example\n")
    [d] = usb.devices(tmp_path)
    assert d["category"] == "controllers/storage"
    assert d["disks"] == [{"size_gb": 8.0, "model": "Example Disk", "vendor": "Example"}]
    assert "files" not in str(d) and "mount" not in str(d)


def test_no_sysfs_no_devices(tmp_path):
    assert usb.devices(tmp_path / "missing") == []


def test_a_phone_is_known_by_mtp_ptp_or_adb_even_when_it_shares_its_connection(tmp_path):
    dev(tmp_path, "1-1", title="Example Phone A", serial="PH-0001", ifaces=[("ff", "00")], names=["MTP"])
    dev(tmp_path, "1-2", title="Example Phone B", ifaces=[("06", "01")])
    dev(tmp_path, "1-3", title="Example Phone C", ifaces=[("e0", "03"), ("ff", "01")])
    (tmp_path / "1-3:1.1" / "bInterfaceSubClass").write_text("42\n")
    n = tmp_path / "1-3:1.0" / "net" / "usb0"
    n.mkdir(parents=True)
    (n / "address").write_text("02:00:00:00:00:02\n")
    got = {d["product"]: d for d in usb.devices(tmp_path)}
    assert {k: d["category"] for k, d in got.items()} == {
        "Example Phone A": "controllers/phones", "Example Phone B": "controllers/phones", "Example Phone C": "controllers/phones"}
    assert got["Example Phone A"]["serial"] == "PH-0001"
