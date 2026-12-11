"""Loot Browser: browse everything the device has saved under its loot
folder (Wi-Fi handshakes, packet captures, Sub-GHz recordings, saved NFC
tags, text logs) and inspect one file's details.

File navigation is entirely `FileBrowserScreen` (pixie); this module adds
only the loot root and a per-extension detail view. Parsing reuses the
existing format modules where they exist (tools/nfc/_nfcfile.py,
tools/nfc/_ndef.py, tools/rf/_subfile.py); .hccapx/.pcap/.cap have no
existing parser in this repo, so a minimal best-effort reader is written
here (see module docstring notes below each parser).
"""
from __future__ import annotations

import json
import struct
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from flint.core.tool import flint_tool
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, draw_alert, HEADER_H
from flint.ui.theme import Theme
from pixie.screens.file_browser_screen import FileBrowserScreen
from pixie.screens.output_screen import OutputScreen
from pixie.widgets.stat_card import StatCard
from pixie.widgets.stats_grid import StatsGrid
from tools.nfc._ndef import parse_message as _parse_ndef, NdefError
from tools.nfc._nfcfile import parse_path as _parse_nfc_path, NfcFileError
from tools.rf._subfile import load as _load_sub, SubFileError

if TYPE_CHECKING:
    from flint.core.context import FlintContext

# No HAL storage-path helper exists for a shared loot root (verified:
# flint/hal/ports.py's StoragePort is only a per-tool key/value store).
# Existing loot writers (tools/wifi/multissid_tracker.py, probe_scan.py) use
# this same Path.home()/"flint"/"loot" root; this browser roots there too.
_LOOT_DIR = Path.home() / "flint" / "loot"

_PCAP_MAGIC_LE = b"\xd4\xc3\xb2\xa1"
_PCAP_MAGIC_BE = b"\xa1\xb2\xc3\xd4"
_LINKTYPE_NAMES = {1: "Ethernet", 105: "IEEE 802.11", 119: "Prism", 127: "Radiotap"}


@flint_tool
class LootBrowserTool:
    id = "loot_browser"
    name = "Loot Browser"
    category = "System"
    icon = chr(0xF187)  # fa-archive
    help_text = """\
Browse everything saved to the device's loot folder: Wi-Fi handshakes,
packet captures, Sub-GHz recordings, saved NFC tags and text logs.

# Controls
▲▼      Navigate
OK      Open a file's details
ESC     Go up / exit
"""

    def __init__(self) -> None:
        self._ctx: "FlintContext | None" = None
        self._browser: FileBrowserScreen | None = None

    def init(self, ctx: "FlintContext") -> None:
        self._ctx = ctx
        _LOOT_DIR.mkdir(parents=True, exist_ok=True)
        self._browser = FileBrowserScreen(
            root=_LOOT_DIR,
            title="LOOT",
            bounded=True,
            on_select=self._open_detail,
        )

    def deinit(self, ctx: "FlintContext") -> None:
        self._browser = None

    def _open_detail(self, path: Path) -> None:
        if self._ctx is not None and self._ctx.nav is not None:
            self._ctx.nav.push(LootDetailScreen(path))

    def on_key(self, ctx: "FlintContext", key: str) -> str | None:
        assert self._browser is not None
        result = self._browser.on_key(key)
        if result == "BACK":
            return "BACK"
        return None

    def render(self, draw: Any, img: Any, theme: Theme | None = None) -> None:
        t = theme or Theme()
        assert self._browser is not None
        self._browser.render(draw, img, t)


def _format_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n // 1024} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def _iter_pcap_packets(data: bytes):
    """Minimal libpcap reader (no pcapng support) — no parser for this
    format exists elsewhere in the repo, so this is written from scratch.
    Yields (packet_bytes, linktype) pairs."""
    if len(data) < 24:
        return
    if data[:4] == _PCAP_MAGIC_LE:
        endian = "<"
    elif data[:4] == _PCAP_MAGIC_BE:
        endian = ">"
    else:
        return
    linktype = struct.unpack(endian + "I", data[20:24])[0]
    off = 24
    while off + 16 <= len(data):
        _, _, caplen, _ = struct.unpack(endian + "IIII", data[off:off + 16])
        off += 16
        if caplen < 0 or off + caplen > len(data):
            break
        yield data[off:off + caplen], linktype
        off += caplen


def _pcap_summary(data: bytes) -> tuple[int, list[tuple[str, int]]]:
    count = 0
    proto_counts: dict[str, int] = {}
    for pkt, linktype in _iter_pcap_packets(data):
        count += 1
        if linktype == 1 and len(pkt) >= 14:
            ethertype = struct.unpack(">H", pkt[12:14])[0]
            name = {0x0800: "IPv4", 0x0806: "ARP", 0x86DD: "IPv6"}.get(ethertype, f"0x{ethertype:04X}")
        else:
            name = _LINKTYPE_NAMES.get(linktype, f"link {linktype}")
        proto_counts[name] = proto_counts.get(name, 0) + 1
    top = sorted(proto_counts.items(), key=lambda kv: -kv[1])[:3]
    return count, top


def _extract_beacon(data: bytes) -> tuple[str | None, str | None]:
    """First beacon/probe-response frame's SSID + BSSID from a pcap capture
    (radiotap or bare 802.11 link type). Best-effort, written from scratch —
    no 802.11 frame parser exists elsewhere in the repo for loot files."""
    for pkt, linktype in _iter_pcap_packets(data):
        frame = pkt
        if linktype == 127:  # radiotap
            if len(frame) < 4:
                continue
            rt_len = struct.unpack("<H", frame[2:4])[0]
            if rt_len > len(frame):
                continue
            frame = frame[rt_len:]
        elif linktype != 105:
            continue
        if len(frame) < 24:
            continue
        fc0 = frame[0]
        ftype = (fc0 >> 2) & 0x3
        subtype = (fc0 >> 4) & 0xF
        if ftype != 0 or subtype not in (5, 8):  # probe response / beacon
            continue
        bssid = frame[10:16]
        body = frame[24:]
        if subtype == 8 and len(body) >= 12:
            body = body[12:]  # fixed fields: timestamp(8) + interval(2) + capability(2)
        ssid = None
        i = 0
        while i + 2 <= len(body):
            tag_id, tag_len = body[i], body[i + 1]
            if i + 2 + tag_len > len(body):
                break
            if tag_id == 0:
                ssid = body[i + 2:i + 2 + tag_len].decode("utf-8", "replace")
                break
            i += 2 + tag_len
        return ssid, ":".join(f"{b:02x}" for b in bssid)
    return None, None


def _parse_hccapx(data: bytes) -> tuple[str, str]:
    """hashcat hccapx v4 fixed record: signature(4) version(4)
    message_pair(1) essid_len(1) essid(32) keyver(1) keymic(16) mac_ap(6)...
    No parser for this format exists elsewhere in the repo."""
    if len(data) < 65 or data[:4] != b"HCPX":
        raise ValueError("not a valid .hccapx file")
    essid_len = data[9]
    essid = data[10:10 + min(essid_len, 32)].decode("utf-8", "replace")
    bssid = ":".join(f"{b:02x}" for b in data[59:65])
    return essid, bssid


class LootDetailScreen:
    """Picks a renderer by file extension and shows the result as a
    StatsGrid (or, for text files, an OutputScreen)."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._error: str | None = None
        self._cards: list[StatCard] = []
        self._output: OutputScreen | None = None
        self._load()

    @property
    def module_name(self) -> str:
        return self._path.name

    def _load(self) -> None:
        ext = self._path.suffix.lower()
        try:
            if ext in (".hccapx", ".cap"):
                self._cards = self._load_handshake(ext)
            elif ext == ".pcap":
                self._cards = self._load_pcap()
            elif ext == ".sub":
                self._cards = self._load_sub()
            elif ext == ".nfc":
                self._cards = self._load_nfc()
            elif ext == ".json":
                self._cards = self._load_json()
            elif ext in (".txt", ".log"):
                self._load_text()
            else:
                self._cards = self._load_generic()
        except (OSError, ValueError, NfcFileError, NdefError, SubFileError, json.JSONDecodeError) as exc:
            self._error = str(exc)

    def _load_handshake(self, ext: str) -> list[StatCard]:
        data = self._path.read_bytes()
        if ext == ".hccapx":
            ssid, bssid = _parse_hccapx(data)
        else:
            ssid, bssid = _extract_beacon(data)
        ts = time.strftime("%Y-%m-%d %H:%M", time.localtime(self._path.stat().st_mtime))
        return [
            StatCard("SSID", ssid or "Unknown"),
            StatCard("BSSID", bssid or "Unknown"),
            StatCard("TIMESTAMP", ts),
        ]

    def _load_pcap(self) -> list[StatCard]:
        data = self._path.read_bytes()
        count, top = _pcap_summary(data)
        top_str = ", ".join(f"{name}:{n}" for name, n in top) or "—"
        return [
            StatCard("PACKETS", str(count)),
            StatCard("SIZE", _format_size(self._path.stat().st_size)),
            StatCard("TOP PROTO", top_str[:20]),
        ]

    def _load_sub(self) -> list[StatCard]:
        sub = _load_sub(self._path)
        info = f"{len(sub.raw)} samples" if sub.is_raw else f"key={sub.key:X} bits={sub.bits}"
        return [
            StatCard("PROTOCOL", sub.protocol),
            StatCard("FREQUENCY", f"{sub.freq_mhz:.3f} MHz"),
            StatCard("INFO", info),
        ]

    def _load_nfc(self) -> list[StatCard]:
        nfc_file = _parse_nfc_path(self._path)
        uid = " ".join(f"{b:02X}" for b in nfc_file.uid) or "—"
        ndef_summary = "—"
        pages = nfc_file.get_prefixed("Page ")
        if pages:
            try:
                raw = b"".join(bytes.fromhex(v.replace(" ", "")) for _, v in pages)
            except ValueError:
                raw = b""
            idx = raw.find(b"\x03")
            if idx != -1 and idx + 1 < len(raw):
                length = raw[idx + 1]
                payload = raw[idx + 2:idx + 2 + length]
                try:
                    records = _parse_ndef(payload)
                    if records:
                        ndef_summary = records[0].summary or records[0].type or "—"
                except NdefError:
                    ndef_summary = "unreadable"
        return [
            StatCard("UID", uid),
            StatCard("TAG TYPE", nfc_file.device_type or nfc_file.filetype),
            StatCard("NDEF", ndef_summary[:20]),
        ]

    def _load_json(self) -> list[StatCard]:
        obj = json.loads(self._path.read_text())
        data = obj if isinstance(obj, dict) else {}
        uid = str(data.get("uid") or data.get("pan") or "—")
        tag_type = str(data.get("device_type") or data.get("type") or "—")
        ndef = str(data.get("ndef") or data.get("ssid") or "—")
        return [
            StatCard("UID", uid[:20]),
            StatCard("TAG TYPE", tag_type[:20]),
            StatCard("NDEF", ndef[:20]),
        ]

    def _load_text(self) -> None:
        self._output = OutputScreen(self._path.name)
        try:
            text = self._path.read_text(errors="replace")
        except OSError as exc:
            self._error = str(exc)
            return
        for line in text.splitlines()[:2000]:
            self._output.push_line(line)
        self._output.finish(0)

    def _load_generic(self) -> list[StatCard]:
        stat = self._path.stat()
        mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(stat.st_mtime))
        try:
            head = self._path.read_bytes()[:64]
            hex_dump = " ".join(f"{b:02X}" for b in head)
        except OSError:
            hex_dump = "—"
        if len(hex_dump) > 57:
            hex_dump = hex_dump[:57] + "…"
        return [
            StatCard("SIZE", _format_size(stat.st_size)),
            StatCard("MODIFIED", mtime),
            StatCard("FIRST 64B", hex_dump),
        ]

    def on_key(self, key: str) -> str | None:
        if self._output is not None:
            self._output.on_key(key)
            if key == "BACK":
                return "BACK"
            return None
        if key == "BACK":
            return "BACK"
        return None

    def render(self, draw: Any, img: Any, theme: Theme | None = None) -> None:
        t = theme or Theme()
        if self._output is not None:
            self._output.render(draw, img, t)
            return
        draw_tool_header(draw, img, self._path.name[:26])
        w, h = img.width, img.height
        top = HEADER_H + 4
        if self._error:
            draw_alert(img, (0, top, w, top + 16), self._error, draw=draw, variant="error")
        else:
            StatsGrid(cards=self._cards).render(draw, img, rect=(4, top, w - 8, h - top - HINT_H - 4))
        render_key_hints(draw, img, hints=[("ESC", "Back")], text_color=t.muted)
