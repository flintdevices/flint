"""Shared airodump-ng CSV parsing, used by station_scan.py and device_finder.py.

Both tools run `airodump-ng --output-format csv` in monitor mode and read the
resulting CSV, which has two blank-line-separated sections: discovered APs
(from beacon frames) and discovered client stations (from data frames,
matched to their AP by BSSID). This is a passive capture — no probe requests
are sent, so hidden networks (empty ESSID in their beacons) are seen too,
just without a name.

Extracted 2026-12-11 from tools/wifi/station_scan.py so tools/wifi/device_finder.py
can reuse it without duplicating ~70 lines of parsing — see
docs/superpowers/specs/2026-12-11-device-finder-design.md.
"""
from __future__ import annotations
import re

OUI_TABLE: dict[str, str] = {
    "00:50:F2": "Microsoft",
    "00:0C:29": "VMware",
    "00:15:5D": "Hyper-V",
    "3C:5A:B4": "Google",
    "DC:A6:32": "RPi",
    "B8:27:EB": "RPi",
    "E4:5F:01": "RPi",
    "28:6C:07": "Xiaomi",
    "F8:A2:D6": "Samsung",
    "FC:F5:C4": "Apple",
    "F0:D4:F6": "Apple",
    "AC:BC:32": "Apple",
    "88:E9:FE": "Apple",
    "3C:22:FB": "Apple",
    "30:B4:9E": "TP-Link",
    "50:C7:BF": "TP-Link",
    "98:DA:C4": "TP-Link",
    "00:1E:58": "D-Link",
    "20:AA:4B": "Cisco",
    "00:1B:2F": "Netgear",
    "E0:46:9A": "Netgear",
    "00:24:D7": "Intel",
    "F8:34:41": "Intel",
    "7C:B0:C2": "Intel",
}

_MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")


def oui_lookup(mac: str) -> str:
    return OUI_TABLE.get(mac[:8].upper(), "")


def parse_airodump_csv(path: str) -> tuple[list[dict], dict[str, dict]]:
    """Parse an airodump-ng CSV file into (clients, aps) without importing pandas.

    aps: {bssid: {"essid", "channel", "encryption", "power"}} — "essid" is
    "<hidden>" when the AP broadcasts no name.
    clients: [{"mac", "bssid", "power", "packets", "probes", "vendor", "essid"}]
    """
    clients: list[dict] = []
    aps: dict[str, dict] = {}

    try:
        with open(path, errors="ignore") as fh:
            raw = fh.read()
    except OSError:
        return clients, aps

    sections = raw.split("\r\n\r\n")
    if len(sections) < 2:
        sections = raw.split("\n\n")

    if sections:
        for line in sections[0].strip().splitlines()[1:]:
            fields = [f.strip() for f in line.split(",")]
            if len(fields) < 14:
                continue
            bssid = fields[0]
            if not _MAC_RE.match(bssid):
                continue
            try:
                ch = int(fields[3]) if fields[3].lstrip("-").isdigit() else 0
            except (ValueError, IndexError):
                ch = 0
            try:
                power = int(fields[8]) if fields[8].lstrip("-").isdigit() else -100
            except (ValueError, IndexError):
                power = -100
            enc = fields[5] if len(fields) > 5 else ""
            essid = fields[13] if len(fields) > 13 else ""
            aps[bssid] = {
                "essid": essid or "<hidden>",
                "channel": ch,
                "encryption": enc,
                "power": power,
                "last_seen": fields[2],
            }

    if len(sections) >= 2:
        for line in sections[1].strip().splitlines()[1:]:
            fields = [f.strip() for f in line.split(",")]
            if len(fields) < 6:
                continue
            mac = fields[0]
            if not _MAC_RE.match(mac):
                continue
            try:
                power = int(fields[3]) if fields[3].lstrip("-").isdigit() else -100
            except (ValueError, IndexError):
                power = -100
            try:
                packets = int(fields[4]) if fields[4].isdigit() else 0
            except (ValueError, IndexError):
                packets = 0
            assoc = fields[5] if len(fields) > 5 else ""
            probes_raw = fields[6] if len(fields) > 6 else ""
            probes = [p.strip() for p in probes_raw.split(",") if p.strip()]
            clients.append({
                "mac": mac,
                "bssid": assoc,
                "power": power,
                "last_seen": fields[2],
                "packets": packets,
                "probes": probes,
                "vendor": oui_lookup(mac),
                "essid": aps.get(assoc, {}).get("essid", ""),
            })

    return clients, aps
