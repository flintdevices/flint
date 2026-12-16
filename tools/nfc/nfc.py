"""NFC (subproject A): Home -> Read / Saved / Write, backed by the Flipper
.nfc file format (tools/nfc/_nfcfile.py) and the Saved library
(tools/nfc/_library.py). Replaces nfc_scan.py and nfc_ndef_writer.py.
"""
from __future__ import annotations

import threading
import time
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any, Callable

from flint.core.i18n import N_, tr
from flint.core.prefs import PrefsStore
from flint.core.tool import flint_tool
from flint.ui.key_hints import ACTION_BAR_H, render_action_bar, render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.display.theme import SUCCESS
from flint.ui.theme import Theme
from pixie.keys import KEY1, KEY2, KEY3, KEY4, KEY5
from pixie.widgets.modal import Modal
from pixie.screens.detail_screen import DetailField, DetailScreen  # noqa: F401 (kept for parity/future use)
from pixie.screens.file_browser_screen import FileBrowserScreen
from pixie.screens.list_menu_screen import ListItem, ListMenuScreen
from pixie.screens.param_screen import ParamDef
from pixie.widgets import (
    ProgressBar, ScrollableTable, StringEditor, ROW_H,
)
from flint.hal import _mifare_classic
from pixie.screens.form_screen_base import FormRow, FormScreenBase
from tools.nfc._classic import run_dictionary_attack
from tools.nfc._keys import all_keys
from tools.nfc._library import Library
from tools.nfc._ndef import (
    NdefBuildError, NdefError, build_text_record, build_uri_record, build_vcard_record,
    build_wifi_record, parse_message,
)
from tools.nfc._nfcfile import (
    build_iso14443_3a, build_iso14443_4a, build_mifare_classic, build_ntag_ultralight,
)
from tools.nfc._visuals import draw_card_status, draw_error

_HOME_ROWS = (
    (N_("Read"), N_("Scan any tag")),
    (N_("Saved"), N_("Your saved tags")),
    (N_("Write"), N_("Write a new tag")),
)
_PAD_X = 4
_PAD_Y = 4

_POLL_TIMEOUT_S = 0.5
_POLL_PAUSE_S = 0.3
_JOIN_TIMEOUT_S = 1.0
# UI frame rate while emulating (ctx.ui_fps_cap). A reader gives the emulation
# thread only a few milliseconds to answer, and one UI frame holds the GIL for
# ~40 ms on this CPU, so any frame that overlaps a reader session can make a
# reply late -- a Flipper Zero abandons a 135-page read at the first late reply
# (it falls back to PWD_AUTH), which a rate of a few FPS made near-certain. At
# 0.2 FPS about nine sessions in ten see no frame at all, and the main loop
# polls keys independently of the frame rate, so BACK still stops emulation at
# once. The cost: the radar animation and the live counters refresh every 5 s.
# Round 31, see docs/superpowers/specs/2026-12-01-nfc-card-emulation-design.md.
_EMULATE_UI_FPS = 0.2

# ISO 14443-3 SAK -> tag family. A hint only: clones and re-programmed cards
# can report a SAK that does not match their real silicon. (Ported
# unchanged from the former tools/nfc/nfc_scan.py.)
_SAK_FAMILY = {
    0x00: "Type 2 (Ultralight/NTAG)",
    0x08: "MIFARE Classic 1K",
    0x09: "MIFARE Classic Mini",
    0x18: "MIFARE Classic 4K",
    0x20: "ISO-DEP (14443-4)",
    0x28: "MIFARE Classic 1K",
    0x38: "MIFARE Classic 4K",
}

# flint.hal._mifare_classic.SAK_BLOCK_COUNTS is the single source of truth
# (RealNfcHAL's MIFARE Classic auth needs the exact same SAK -> block count
# fact to size a sector); kept as an alias here since every call site below
# predates issue #224 and already reads "_MIFARE_CLASSIC_BLOCKS".
_MIFARE_CLASSIC_BLOCKS = _mifare_classic.SAK_BLOCK_COUNTS

# GET_VERSION (product type, subtype, storage size) -> chip, from the NXP
# NTAG21x / MIFARE Ultralight EV1 datasheets. (Ported unchanged from the
# former tools/nfc/nfc_scan.py.)
_CHIP_NAMES = {
    (0x04, 0x01, 0x0B): "NTAG210",
    (0x04, 0x01, 0x0E): "NTAG212",
    (0x04, 0x02, 0x0F): "NTAG213",
    (0x04, 0x02, 0x11): "NTAG215",
    (0x04, 0x02, 0x13): "NTAG216",
    (0x03, 0x01, 0x0B): "Ultralight EV1 (MF0UL11)",
    (0x03, 0x01, 0x0E): "Ultralight EV1 (MF0UL21)",
}


# Inverse of _CHIP_NAMES: the 8-byte GET_VERSION reply
# (header 0x00, vendor 0x04 NXP, product type, subtype, major 0x01, minor 0x00,
# storage size, protocol 0x03). A saved NTAG `.nfc` keeps the chip name but not
# the raw reply, and a Mimic that stays silent on GET_VERSION makes readers
# guess (Proxmark: "Unknown"; Flipper: NTAG203 / MIFARE Classic, since 0x60 is
# also the Classic AUTH-A command). Verified against a real NTAG215, which
# answers 00 04 04 02 01 00 11 03.
_VERSION_FOR_CHIP = {
    name: bytes([0x00, 0x04, ptype, subtype, 0x01, 0x00, storage, 0x03])
    for (ptype, subtype, storage), name in _CHIP_NAMES.items()
}


def _family_for_sak(sak: "int | None") -> "str | None":
    if sak is None:
        return None
    family = _SAK_FAMILY.get(sak)
    if family is not None:
        return family
    return "ISO-DEP (14443-4)" if (sak & 0x20) else None


# Short form of _family_for_sak(), kept for a tidy TYPE row on Read's detail
# table -- the full family string ("MIFARE Classic 1K", "Type 2
# (Ultralight/NTAG)") is needlessly long for a single table cell.
_SHORT_FAMILY = {
    0x00: "Type 2",
    0x08: "Classic 1K",
    0x09: "Classic Mini",
    0x18: "Classic 4K",
    0x20: "ISO-DEP",
    0x28: "Classic 1K",
    0x38: "Classic 4K",
}


def _short_family(sak: "int | None") -> "str | None":
    if sak is None:
        return None
    short = _SHORT_FAMILY.get(sak)
    if short is not None:
        return short
    return "ISO-DEP" if (sak & 0x20) else None


def _chip_name(version: "bytes | None") -> "str | None":
    if not version or len(version) != 8:
        return None
    nxp = version[1] == 0x04
    known = _CHIP_NAMES.get((version[2], version[3], version[6])) if nxp else None
    return known or (("NXP " if nxp else "") + version.hex(" ").upper())


def _ndef_summary(tag: dict) -> str:
    ndef = tag.get("ndef")
    if not ndef:
        return "-"
    message = ndef.get("message")
    if not message:
        return tr("empty") if ndef.get("readable") else tr("locked")
    try:
        records = parse_message(message)
    except NdefError:
        return f"{len(message)}B"
    first = next((r for r in records if r.summary), None)
    return (first.summary if first else f"{len(message)}B")[:40]


def _uid_bytes(tag: dict) -> bytes:
    return bytes(int(b, 16) for b in tag["uid"].split(":"))


def _atqa_bytes(tag: dict) -> bytes:
    raw = (tag.get("atqa") or "00 00").replace(":", "").replace(" ", "")
    return bytes.fromhex(raw) if raw else b"\x00\x00"


def _classic_type_name(block_count: int) -> str:
    return "4K" if block_count == 256 else ("Mini" if block_count == 20 else "1K")


def _nfc_file_for_tag(tag: dict):
    """Builds the right .nfc device type for a scanned tag, per the design
    spec's Write rules table: Type 2 gets a full dump when scan() provided
    one, Classic gets '??' blocks sized from its SAK, everything else
    (plain ISO14443-3A, ISO-DEP/DESFire) gets its header fields only."""
    uid = _uid_bytes(tag)
    atqa = _atqa_bytes(tag)
    sak = tag.get("sak") or 0
    family = _family_for_sak(sak)
    if sak == 0x00:
        pages = tag.get("pages") or []
        chip = _chip_name(tag.get("version"))
        return build_ntag_ultralight(uid, atqa, sak, chip, pages, bool(tag.get("pages_complete")))
    if family and "MIFARE Classic" in family:
        block_count = _MIFARE_CLASSIC_BLOCKS.get(sak, 64)
        return build_mifare_classic(uid, atqa, sak, _classic_type_name(block_count), block_count)
    if tag.get("ats"):
        return build_iso14443_4a(uid, atqa, sak, tag["ats"])
    return build_iso14443_3a(uid, atqa, sak)


def _saved_write_blocked_reason(nfc_file) -> "str | None":
    """None when the Saved file view's Write button applies; otherwise the
    plain-language reason shown in its place, per the design spec's rule
    that an unsupported action is replaced, not hidden silently."""
    if nfc_file.device_type == "NTAG/Ultralight":
        return None
    if nfc_file.device_type == "Mifare Classic":
        return tr("Can't write Classic cards yet (no keys)")
    if nfc_file.device_type == "Mifare DESFire":
        return tr("Can't write DESFire cards yet")
    return tr("Can't write this tag type yet")


def _tag_file_name(tag: dict) -> str:
    """Default file name for a freshly scanned tag: tag_<UID>.nfc."""
    return f"tag_{tag['uid'].replace(':', '')}"


def _tag_from_nfc_file(nfc_file) -> dict:
    """Builds a scan()-shaped tag dict ({"uid","atqa","sak",["pages"],
    ["classic_blocks"]}) from any readable .nfc file, for nfc_emulate() --
    every device type carries UID/ATQA/SAK; NTAG/Ultralight also carries
    page memory, and MIFARE Classic carries whatever blocks a dictionary
    attack already cracked (issue #225 -- the original card-emulation
    design never populated this, since it predates Classic emulation
    needing block data and keys at all; see _nfcfile.build_mifare_classic()
    for why a block that was never read stays absent ('??') rather than
    invented)."""
    atqa_hex = (nfc_file.get("ATQA") or "").replace(" ", "")
    tag: dict = {
        "uid": nfc_file.uid.hex(":").upper(),
        "atqa": ":".join(atqa_hex[i:i + 2] for i in range(0, len(atqa_hex), 2)).upper() if atqa_hex else "00:00",
        "sak": int(nfc_file.get("SAK") or "00", 16),
    }
    if nfc_file.device_type == "NTAG/Ultralight":
        page_entries = sorted(nfc_file.get_prefixed("Page "), key=lambda kv: int(kv[0].split()[1]))
        pages = [bytes.fromhex(v.replace(" ", "")) for _, v in page_entries]
        if pages:
            tag["pages"] = pages
        version = _VERSION_FOR_CHIP.get(nfc_file.get("NTAG/Ultralight type") or "")
        if version:
            tag["version"] = version
    elif nfc_file.device_type == "Mifare Classic":
        blocks: dict[int, bytes] = {}
        for key, value in nfc_file.get_prefixed("Block "):
            hex_value = value.replace(" ", "")
            if hex_value == "??" or len(hex_value) != 32:
                continue
            blocks[int(key.split()[1])] = bytes.fromhex(hex_value)
        if blocks:
            tag["classic_blocks"] = blocks
    return tag


def _ndef_message_from_nfc_file(nfc_file) -> bytes:
    """Extracts the raw NDEF message from a saved NTAG/Ultralight file's page
    dump (pages 4+, past UID/Internal/Lock/CC), parsing the TLV the same way
    a real Type 2 tag's memory is laid out. b"" if there is no Message TLV
    (0x03) -- an unformatted or empty tag."""
    page_entries = sorted(nfc_file.get_prefixed("Page "), key=lambda kv: int(kv[0].split()[1]))
    memory = b"".join(bytes.fromhex(v.replace(" ", "")) for _, v in page_entries[4:])
    offset = 0
    while offset + 2 <= len(memory):
        tlv_type, length = memory[offset], memory[offset + 1]
        if tlv_type == 0x03:
            return memory[offset + 2:offset + 2 + length]
        if tlv_type == 0x00:
            offset += 1
            continue
        offset += 2 + length
    return b""


def _saved_ndef_summary(nfc_file) -> str:
    """Same plain-language summary `_ndef_summary()` shows for a freshly
    scanned tag, derived from a saved file's own page dump instead of a
    scan()-shaped tag dict's "ndef" key -- a Saved file detail view has no
    such dict, only the pages it was saved with (found 2026-12-02: the data
    was already on disk, the Saved view just never showed it)."""
    message = _ndef_message_from_nfc_file(nfc_file)
    if not message:
        return tr("empty")
    try:
        records = parse_message(message)
    except NdefError:
        return f"{len(message)}B"
    first = next((r for r in records if r.summary), None)
    return (first.summary if first else f"{len(message)}B")[:40]


# Editable rows per Write kind, in display order, after the always-present
# KIND enum row.
_WRITE_KINDS = ["URL", "TEXT", "WIFI", "VCARD"]
_WRITE_FIELD_ROWS = {
    "URL": ["url"],
    "TEXT": ["text"],
    "WIFI": ["ssid", "password"],
    "VCARD": ["name", "phone"],
}
_WRITE_FIELD_LABELS = {
    "url": N_("URL"), "text": N_("TEXT"), "ssid": N_("SSID"),
    "password": N_("PASSWORD"), "name": N_("NAME"), "phone": N_("PHONE"),
}


class _WriteForm(FormScreenBase):
    """The Write tab's Build form: a KIND enum row plus that kind's text
    fields. Shares the tool's ``values`` dict, so every field keeps its
    value across kind switches; the rows are rebuilt when KIND changes.
    Key 4 ("Write") submits from any row (ADR-0022)."""

    def __init__(self, values: dict, has_keyboard: bool) -> None:
        super().__init__(tr("NFC - WRITE"), self._rows_for(values["kind"]),
                         button_label="WRITE", has_keyboard=has_keyboard)
        self._values = values

    @staticmethod
    def _rows_for(kind: str) -> "list[FormRow]":
        rows = [FormRow("kind", tr("KIND"), "enum", kind, choices=list(_WRITE_KINDS))]
        rows += [
            FormRow(k, tr(_WRITE_FIELD_LABELS[k]), "string", "")
            for k in _WRITE_FIELD_ROWS[kind]
        ]
        return rows

    def on_key(self, key: str) -> "str | tuple | None":
        before = self._values["kind"]
        result = super().on_key(key)
        if self._values["kind"] != before:
            self._rows = self._rows_for(self._values["kind"])
        return result


def _has_keyboard(ctx: Any) -> bool:
    try:
        return bool(ctx.capabilities.has_keyboard)
    except Exception:
        return True


def _build_ndef_message(values: dict) -> bytes:
    """Pure builder shared by the Write screen and the CLI's write action."""
    kind = values.get("kind", "URL")
    if kind == "URL":
        return build_uri_record(values.get("url", ""))
    if kind == "TEXT":
        return build_text_record(values.get("text", ""))
    if kind == "WIFI":
        return build_wifi_record(values.get("ssid", ""), values.get("password", ""),
                                  values.get("auth", "WPA2-Personal"))
    return build_vcard_record(values.get("name", ""), values.get("phone", ""))


def _follow_table_selection(table: "ScrollableTable", selected: int, count: int, available_h: int) -> None:
    """Keeps `selected` inside the table's visible window -- without this,
    moving the selection past the first screenful never scrolls and the
    highlighted row simply disappears off-screen (caught by reading the
    code against RV6/K3 in a ui-review pass, not by any test: every test
    so far only ever had a handful of rows, never enough to overflow one
    screen)."""
    max_rows = max(1, (available_h - ROW_H) // ROW_H)
    offset = table.scroll_offset
    if selected < offset:
        offset = selected
    elif selected >= offset + max_rows:
        offset = selected - max_rows + 1
    table.scroll_offset = max(0, min(offset, max(0, count - max_rows)))


def _tag_export(tag: dict) -> dict:
    """JSON-serialisable snapshot of a scanned tag, for the CLI's read
    action (tags carry raw bytes that json.dumps cannot encode directly)."""
    sak = tag.get("sak")
    ndef = tag.get("ndef")
    version = tag.get("version")
    exported_ndef = None
    if ndef:
        message = ndef.get("message")
        records = None
        parse_error = None
        if message:
            try:
                records = [
                    {"kind": r.kind, "type": r.type, "fields": [[label, value] for label, value in r.fields]}
                    for r in parse_message(message)
                ]
            except NdefError as exc:
                parse_error = str(exc)
        exported_ndef = {
            "capacity": ndef.get("capacity"),
            "readable": ndef.get("readable"),
            "message_hex": message.hex() if message else None,
            "records": records,
            "parse_error": parse_error,
        }
    pages = tag.get("pages")
    return {
        "uid": tag["uid"],
        "type": tag["type"],
        "atqa": tag.get("atqa"),
        "sak": sak,
        "family": _family_for_sak(sak),
        "chip": _chip_name(version) if version else None,
        "version_hex": version.hex() if version else None,
        "ats_hex": tag["ats"].hex() if tag.get("ats") else None,
        "ndef": exported_ndef,
        "pages_count": len(pages) if pages else None,
        "pages_complete": tag.get("pages_complete"),
    }


_SLOT_KEYS = (KEY1, KEY2, KEY3, KEY4, KEY5)   # number keys 4–8 (ADR-0022)

@flint_tool
class NfcTool:
    id       = "nfc"
    name     = N_("Tags")
    category = N_("NFC")
    icon     = None
    help_text = N_("""\
# Tags
Read, save and write NFC-A tags (ISO 14443-A), in the same .nfc file
format as a Flipper Zero.

# Controls
OK      Open the selected item / primary action
UP DOWN Move
4       Write form: write the tag / Saved: delete (asks first) /
        after writing: save the written tag / MIFARE Classic tag detail:
        try the key dictionary against every sector
LEFT RIGHT  Write form: change the KIND
ESC     Exit
h       This help
""")

    cli_params: list[ParamDef] = [
        ParamDef(key="action", label=N_("Action"), type="enum", default="read", choices=["read", "write"]),
        ParamDef(key="save", label=N_("Save read result"), type="bool", default=False),
        ParamDef(key="kind", label=N_("Write kind"), type="enum", default="URL", choices=["URL", "TEXT", "WIFI", "VCARD"]),
        ParamDef(key="url", label=N_("URL"), type="string", default="https://"),
        ParamDef(key="text", label=N_("Text"), type="string", default=""),
        ParamDef(key="ssid", label=N_("SSID"), type="string", default=""),
        ParamDef(key="password", label=N_("Password"), type="string", default=""),
        ParamDef(key="auth", label=N_("Auth"), type="enum", default="WPA2-Personal",
                 choices=["Open", "WPA-Personal", "WPA2-Personal"]),
        ParamDef(key="name", label=N_("Name"), type="string", default=""),
        ParamDef(key="phone", label=N_("Phone"), type="string", default=""),
    ]

    def __init__(self, library: "Library | None" = None) -> None:
        self._beep_enabled: bool = True
        self._lib = library or Library()
        self._modal: Modal | None = None
        self._ctx: Any = None
        self._screen = "home"
        self._home_sel = 0
        self._home_menu = ListMenuScreen(
            items=[ListItem(label=tr(label), sublabel=tr(sub)) for label, sub in _HOME_ROWS],
            on_select=self._home_select, module_name=tr("Tags"))

        # Read: scans once, then acts on the first tag found immediately
        # (no multi-tag list to browse -- see docs/superpowers/specs/
        # 2026-12-01-nfc-read-auto-attack-flow.md for why).
        self._read_found_tag: "dict | None" = None
        self._read_detail_uid: "str | None" = None
        self._read_save_msg: "tuple[str, str] | None" = None
        self._read_saving = False
        self._read_stop = threading.Event()
        self._read_thread: "threading.Thread | None" = None
        self._read_error: "str | None" = None
        # Set the instant nfc_scan()'s on_detected fires (anticollision/
        # SELECT done, before the slower page-by-page dump that follows --
        # an NTAG215's full 135 pages take a noticeable moment) so the Read
        # screen can say "don't move" instead of a generic "place a tag"
        # prompt right up to the point the whole scan() call returns
        # (feedback 2026-12-02).
        self._read_detected = False

        # Read -> Key Attack (MIFARE Classic dictionary attack, issue #224):
        # auto-starts the instant a Classic tag is found, no manual step.
        self._classic_attack_tag: "dict | None" = None
        self._classic_attack_result: "Any" = None
        self._classic_attack_running = False
        self._classic_attack_error: "str | None" = None
        self._classic_attack_progress: "tuple[int, int]" = (0, 0)
        self._classic_attack_stop = threading.Event()
        self._classic_attack_thread: "threading.Thread | None" = None
        self._classic_attack_save_msg: "tuple[str, str] | None" = None
        self._classic_sector_sel = 0
        self._classic_sector_table = ScrollableTable(
            columns=[tr("Sec"), tr("Key A"), tr("Key B")], col_widths=[28, 90, 90])
        self._classic_sector_detail = 0
        self._classic_block_table = ScrollableTable(
            columns=[tr("Blk"), tr("Data"), ""], col_widths=[28, 224, 40])
        # Field:value info tables (Read detail, Saved file view) -- plain
        # rows like the Mifare tables above, not StatsGrid cards: a long
        # UID/ATQA hex string overflowed StatCard's fixed-width box (no
        # wrapping/clipping in that widget), confirmed on real hardware
        # 2026-12-01.
        self._read_detail_table = ScrollableTable(
            columns=[tr("Field"), tr("Value")], col_widths=[64, 248])
        self._saved_file_table = ScrollableTable(
            columns=[tr("Field"), tr("Value")], col_widths=[64, 248])

        # Saved -- browsed via FileBrowserScreen (pixie), same as RF/IR's
        # Saved screens (port of that pattern onto .nfc files).
        self._browse_screen = FileBrowserScreen(
            root=self._lib.user_root, on_select=self._open_saved_file, mode="file",
            filter=".nfc", title=tr("Saved tags"), bounded=True)
        self._saved_open: "str | None" = None
        self._saved_msg: "tuple[str, str] | None" = None
        # (label, action) pairs for the saved-file view, left to right on keys
        # 4–8 (ADR-0022); OK runs the first one.
        self._saved_actions: list[tuple[str, str]] = []
        self._saved_blocked_reason: "str | None" = None
        self._saved_emulate_blocked = False
        self._saved_rename_editor: "StringEditor | None" = None

        # Emulate (Listener, #225)
        self._emulate_tag: "dict | None" = None
        self._emulate_return_screen = "read_detail"
        self._emulate_running = False
        self._emulate_selected = False
        self._emulate_error: "str | None" = None
        self._emulate_counts: dict = {"read": 0, "write": 0}
        self._emulate_stop = threading.Event()
        self._emulate_thread: "threading.Thread | None" = None

        # Write
        self._write_values: dict = {"kind": "URL", "url": "https://", "text": "", "ssid": "",
                                     "password": "", "name": "", "phone": ""}
        self._write_form = _WriteForm(self._write_values, has_keyboard=True)
        self._write_step = 0   # 0=Build (form), 1=Place, 2=Result
        self._writing = False
        self._write_outcome: "tuple[str, str] | None" = None
        self._write_progress: "tuple[int, int]" = (0, 0)
        self._write_started = 0.0
        self._write_stop = threading.Event()
        self._write_thread: "threading.Thread | None" = None
        self._write_offer_save = False
        self._write_preset_message: "bytes | None" = None
        self._write_last_message: "bytes | None" = None

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._beep_enabled = PrefsStore.beep_enabled()
        self._screen = "home"
        self._home_sel = 0
        self._write_form = _WriteForm(self._write_values, has_keyboard=_has_keyboard(ctx))
        # Rebuilt here, not just __init__ -- self._lib.user_root can be
        # swapped after construction (e.g. tests pointing at tmp_path), and
        # FileBrowserScreen captures its root at construction time.
        self._browse_screen = FileBrowserScreen(
            root=self._lib.user_root, on_select=self._open_saved_file, mode="file",
            filter=".nfc", title=tr("Saved tags"), bounded=True)

    def deinit(self, ctx: Any) -> None:
        self._stop_read()
        self._stop_classic_attack()
        self._stop_emulate()
        self._stop_write()
        ctx.ui_fps_cap = None  # in case the worker outlived its join timeout

    # ------------------------------------------------------------------ #
    # Render / key dispatch                                               #
    # ------------------------------------------------------------------ #

    def render(self, c: Any, img: Any, theme: Any = None) -> None:
        if self._screen == "home":
            self._render_home(c, img, theme)
        elif self._screen == "read":
            self._render_read(c, img, theme)
        elif self._screen == "read_detail":
            self._render_read_detail(c, img, theme)
        elif self._screen == "read_classic_attack":
            self._render_read_classic_attack(c, img, theme)
        elif self._screen == "read_classic_sector":
            self._render_read_classic_sector(c, img, theme)
        elif self._screen == "saved":
            self._render_saved(c, img, theme)
        elif self._screen == "saved_file":
            self._render_saved_file(c, img, theme)
        elif self._screen == "saved_rename":
            self._render_saved_rename(c, img, theme)
        elif self._screen == "write":
            self._render_write(c, img, theme)
        elif self._screen == "emulate":
            self._render_emulate(c, img, theme)
        else:
            self._render_home(c, img, theme)
        if self._modal is not None and self._modal.active:
            self._modal.render(c, img)

    def is_text_editing(self, ctx: Any) -> bool:
        """True while a text field has focus, so the input filter leaves
        f/x/z/c, 4–8 and h as typed characters (ADR-0022)."""
        return (
            (self._screen == "saved_rename" and self._saved_rename_editor is not None)
            or (self._screen == "write" and self._write_step == 0 and self._write_form.is_text_editing())
        )

    def on_key(self, ctx: Any, key: str) -> "str | tuple | None":
        if self._modal is not None and self._modal.active:
            self._modal.on_key(key)
            return None
        if self._screen == "home":
            return self._on_key_home(key)
        if self._screen == "read":
            return self._on_key_read(key)
        if self._screen == "read_detail":
            return self._on_key_read_detail(key)
        if self._screen == "read_classic_attack":
            return self._on_key_read_classic_attack(key)
        if self._screen == "read_classic_sector":
            return self._on_key_read_classic_sector(key)
        if self._screen == "saved":
            return self._on_key_saved(key)
        if self._screen == "saved_file":
            return self._on_key_saved_file(key)
        if self._screen == "saved_rename":
            return self._on_key_saved_rename(key)
        if self._screen == "write":
            return self._on_key_write(key)
        if self._screen == "emulate":
            return self._on_key_emulate(key)
        if key == "BACK":
            self._screen = "home"
            return None
        return None

    # ------------------------------------------------------------------ #
    # Home                                                                #
    # ------------------------------------------------------------------ #

    def _render_home(self, c: Any, img: Any, theme: Any) -> None:
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        self._home_menu.select(self._home_sel)
        # same vertical rhythm as every other screen in this tool: reserve
        # HEADER_H (not ListMenuScreen's own default status_bar_h) below the
        # (dead, painted-over-by-the-shell) header this tool used to draw here.
        self._home_menu.render(c, img, replace(t, status_bar_h=HEADER_H))

    def _home_select(self, i: int) -> None:
        self._home_sel = i
        self._screen = ("read", "saved", "write")[i]
        if self._screen == "read":
            self._start_read()
        elif self._screen == "saved":
            self._enter_saved()

    def _on_key_home(self, key: str) -> "str | None":
        self._home_menu.select(self._home_sel)
        result = self._home_menu.on_key(key)
        if self._screen == "home":           # OK may have left Home; _home_sel is
            self._home_sel = self._home_menu.index  # the new screen's own selection
        return result

    # ------------------------------------------------------------------ #
    # Read                                                                #
    # ------------------------------------------------------------------ #

    def _start_read(self) -> None:
        self._read_found_tag = None
        self._read_error = None
        self._read_detected = False
        self._read_stop.clear()
        self._read_thread = threading.Thread(target=self._read_worker, daemon=True)
        self._read_thread.start()

    def _on_read_detected(self, tag: dict) -> None:
        self._read_detected = True

    def _stop_read(self) -> None:
        self._read_stop.set()
        thread = self._read_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=_JOIN_TIMEOUT_S)

    def _read_worker(self) -> None:
        """Scans until exactly one tag answers, then hands it straight to
        `_handle_found_tag` and stops -- Read acts on the first tag it sees
        instead of building a browsable list (issue #224 follow-up,
        2026-12-01: see docs/superpowers/specs/2026-12-01-nfc-read-auto-
        attack-flow.md). `_handle_found_tag` runs on this worker thread,
        same as every other field this tool already mutates from a worker
        (e.g. `_write_outcome`) -- the main thread only reads `_screen` in
        `render()`/`on_key()`."""
        try:
            caps = self._ctx.hal.nfc_capabilities()
            if not caps.get("has_nfc"):
                self._read_error = str(caps.get("error") or tr("No NFC hardware detected"))
                return
            while not self._read_stop.is_set():
                tags = self._ctx.hal.nfc_scan(timeout_s=_POLL_TIMEOUT_S, on_detected=self._on_read_detected)
                if self._read_stop.is_set():
                    break
                if tags:
                    self._handle_found_tag(tags[0])
                    return
        except Exception as exc:
            self._read_error = str(exc) or type(exc).__name__

    def _handle_found_tag(self, tag: dict) -> None:
        if self._beep_enabled:
            self._ctx.hal.sound_notify()
        self._read_found_tag = tag
        if tag.get("sak") in _MIFARE_CLASSIC_BLOCKS:
            self._start_classic_attack(tag)
        else:
            self._read_detail_uid = tag["uid"]
            self._read_save_msg = None
            self._screen = "read_detail"

    def _render_read(self, c: Any, img: Any, theme: Any) -> None:
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, tr("NFC - READ"), title_color=t.accent, bg_color=t.status_bg)
        content_top = HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y
        body = (_PAD_X, content_top, w - 2 * _PAD_X, content_bottom - content_top)

        if self._read_error:
            draw_error(c, img, t, body, self._read_error)
        elif self._read_detected:
            # Same wording and look as the Classic-attack screen's own
            # "don't move" state (_render_read_classic_attack) -- shared
            # vocabulary across every NFC screen that has a brief slow read
            # right after detection (feedback 2026-12-02).
            draw_card_status(c, img, t, body, tr("Don't move"), [tr("Reading the tag...")], found=True)
        else:
            draw_card_status(c, img, t, body, tr("Waiting"),
                             [tr("Place a tag on the"), tr("reader, flat and centered.")])
        render_key_hints(c, img, hints=[("ESC", tr("Back"))], text_color=t.muted)

    def _on_key_read(self, key: str) -> "str | None":
        if key == "BACK":
            self._stop_read()
            self._screen = "home"
            return None
        return None

    def _current_read_tag(self) -> "dict | None":
        tag = self._read_found_tag
        return tag if tag is not None and tag["uid"] == self._read_detail_uid else None

    def _render_read_detail(self, c: Any, img: Any, theme: Any) -> None:
        t = theme or Theme()
        tag = self._current_read_tag()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, tr("TAG DETAILS"), title_color=t.accent, bg_color=t.status_bg)
        content_top = HEADER_H + _PAD_Y
        if tag is None:
            render_key_hints(c, img, hints=[("ESC", tr("Back"))], text_color=t.muted)
            return

        pages = tag.get("pages")
        page_stat = f"{len(pages)}/{len(pages)}" if pages and tag.get("pages_complete") else \
            (f"{len(pages)} (partial)" if pages else "-")
        rows = [
            ["UID", tag["uid"]],
            [tr("TYPE"), _short_family(tag.get("sak")) or tag["type"]],
        ]
        # The exact chip (e.g. "NTAG215") beats the generic Type 2/Ultralight
        # family whenever GET_VERSION identified it -- scan() already carries
        # this (it's what lets Saved -> Mimic answer GET_VERSION correctly),
        # it was just never shown here (found 2026-12-02).
        chip = _chip_name(tag.get("version"))
        if chip:
            rows.append([tr("CHIP"), chip])
        rows += [
            [tr("NDEF"), _ndef_summary(tag)],
            [tr("PAGES"), page_stat],
        ]
        self._read_detail_table.rows = rows
        # Bounded to the actual space above the action bar and scrollable
        # (ScrollableTable already supports UP/DOWN + a scrollbar; this
        # table just never gave it a rect smaller than "every row" before)
        # -- CHIP/NDEF/PAGES above grew this past 4 rows (TYPE/UID/ATQA/SAK)
        # for the first time, and an unbounded table_h drew straight over
        # the action bar underneath it (found 2026-12-02).
        reserve = 20 if self._read_save_msg else 0
        table_h = min(ROW_H * (len(rows) + 1), h - ACTION_BAR_H - _PAD_Y - content_top - reserve)
        self._read_detail_table.render(c, img, (0, content_top, w, table_h))

        if self._read_save_msg:
            from flint.display.config import _default_font
            label, value = self._read_save_msg
            msg = tr("Saved: {value}").format(value=value) if label == "SAVED" else value
            c.text((_PAD_X, content_top + table_h + _PAD_Y), msg[:40],
                    font=_default_font(t.font_size_xs), fill=t.muted)

        # MIFARE Classic tags never reach this screen -- _handle_found_tag()
        # routes them straight into the Key Attack flow instead. Save stays
        # the primary action (OK, mirrored on slot 1 per ADR-0022); Emulate
        # (#225) is the second slot.
        render_action_bar(c, img, [tr("Save"), tr("Emule")],
                           base_centers=self._ctx.capabilities.action_slot_centers,
                           key_labels=self._ctx.capabilities.action_slot_key_labels)

    def _on_key_read_detail(self, key: str) -> "str | None":
        if key in ("UP", "DOWN"):
            self._read_detail_table.on_key(key)
            return None
        if key in ("OK", KEY1):
            tag = self._current_read_tag()
            if tag is not None:
                self._read_saving = True
                try:
                    nfc_file = _nfc_file_for_tag(tag)
                    name = _tag_file_name(tag)
                    path = self._lib.save(name, nfc_file)
                    self._read_save_msg = ("SAVED", path.name)
                except Exception as exc:
                    self._read_save_msg = ("SAVE", f"ERR: {exc}"[:48])
                finally:
                    self._read_saving = False
            return None
        if key == KEY2:
            tag = self._current_read_tag()
            if tag is not None:
                self._start_emulate(tag, "read_detail")
            return None
        if key == "BACK":
            self._start_read()
            self._screen = "read"
            return None
        return None

    # ------------------------------------------------------------------ #
    # Read detail -> Key Attack (MIFARE Classic dictionary attack, #224)  #
    # ------------------------------------------------------------------ #

    def _start_classic_attack(self, tag: dict) -> None:
        """Auto-starts the instant Read finds a MIFARE Classic tag -- no
        manual step (issue #224 follow-up, 2026-12-01). `_classic_attack_tag`
        (not the Read-list lookup `_current_read_tag()` used) is what Save
        and Retry key off, since a Classic tag never populates
        `_read_detail_uid`/`read_detail` in this flow. `_classic_attack_running`
        is set here, synchronously on the caller's thread, before the worker
        even starts -- not inside the worker's first line -- so there is no
        render() in between where the screen is "read_classic_attack" but
        both `_classic_attack_running` and `_classic_attack_result` are still
        falsy; that window used to render as a blank screen indistinguishable
        from a real error."""
        self._classic_attack_tag = tag
        self._classic_attack_result = None
        self._classic_attack_error = None
        self._classic_attack_progress = (0, 0)
        self._classic_attack_save_msg = None
        self._classic_sector_sel = 0
        self._classic_attack_stop.clear()
        self._classic_attack_running = True
        self._screen = "read_classic_attack"
        block_count = _MIFARE_CLASSIC_BLOCKS.get(tag.get("sak") or 0, 64)
        self._classic_attack_thread = threading.Thread(
            target=self._classic_attack_worker, args=(block_count,), daemon=True)
        self._classic_attack_thread.start()

    def _stop_classic_attack(self) -> None:
        self._classic_attack_stop.set()
        thread = self._classic_attack_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=_JOIN_TIMEOUT_S)

    def _classic_attack_worker(self, block_count: int) -> None:
        try:
            self._classic_attack_result = run_dictionary_attack(
                self._ctx.hal, block_count, all_keys(),
                on_progress=lambda done, total: setattr(self, "_classic_attack_progress", (done, total)),
                stop=self._classic_attack_stop.is_set,
            )
        except Exception as exc:
            # A real device has hit uncaught HAL exceptions mid-attack
            # (transient SPI/field hiccups -- see docs/superpowers/specs/
            # 2026-11-30-mifare-classic-hw-findings.md); tools/nfc/_classic.py
            # now absorbs the ones it can anticipate per key/block, but this
            # is the backstop so a surprise one reports an error screen
            # instead of leaving _classic_attack_result permanently None,
            # which rendered as a blank screen with only "ESC Back" --
            # confirmed on device, 2026-12-01.
            self._classic_attack_error = str(exc) or type(exc).__name__
        finally:
            self._classic_attack_running = False

    def _render_read_classic_attack(self, c: Any, img: Any, theme: Any) -> None:
        from flint.display.config import _default_font
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, tr("KEY ATTACK"), title_color=t.accent, bg_color=t.status_bg)
        top = HEADER_H + _PAD_Y
        small = _default_font(t.font_size_xs)

        if self._classic_attack_running:
            done, total = self._classic_attack_progress
            body = (_PAD_X, top, w - 2 * _PAD_X, h - HINT_H - _PAD_Y - top)
            tx, ty, tw = draw_card_status(
                c, img, t, body, tr("Don't move"),
                [tr("Trying keys against"), tr("each sector...")], found=True)
            if total:
                ProgressBar(fraction=done / total, color=t.accent).render(c, img, (tx, ty, tw, 8))
                c.text((tx, ty + 10), tr("Sector {done}/{total}").format(done=done, total=total),
                       font=small, fill=t.muted)
            render_key_hints(c, img, hints=[("ESC", tr("Cancel"))], text_color=t.muted)
            return

        if self._classic_attack_error:
            body = (_PAD_X, top, w - 2 * _PAD_X, h - HINT_H - _PAD_Y - top)
            draw_error(c, img, t, body, self._classic_attack_error)
            render_action_bar(c, img, [tr("Retry")],
                               base_centers=self._ctx.capabilities.action_slot_centers,
                               key_labels=self._ctx.capabilities.action_slot_key_labels)
            return

        result = self._classic_attack_result
        if result is None:
            # Only reachable if this screen is shown with no attack ever
            # started -- defensive, not a state the tool itself creates.
            render_key_hints(c, img, hints=[("ESC", tr("Back"))], text_color=t.muted)
            return

        tag = self._classic_attack_tag or {}
        uid = tag.get("uid", "-")
        family = _short_family(tag.get("sak")) or tr("Classic")
        c.text((_PAD_X, top), f"{uid}   {family}", font=small, fill=t.fg)
        all_cracked = result.sectors_found == result.sectors_total
        if result.truncated:
            status = tr("{found}/{total} sectors cracked — stopped early").format(
                found=result.sectors_found, total=result.sectors_total)
        else:
            status = tr("{found}/{total} sectors cracked").format(
                found=result.sectors_found, total=result.sectors_total)
        c.text((_PAD_X, top + 14), status, font=small, fill=SUCCESS if all_cracked else t.muted)
        list_top = top + 28
        # ADR-0029: the ST25R3916 has no custom-parity support in listener
        # mode, so MIFARE Classic emulation (Mimic) is blocked on this
        # hardware -- confirmed end to end on real hardware, no workaround
        # exists. This screen only ever shows Classic tags (_handle_found_tag
        # routes them here before Mimic could even be offered), so the note
        # is shown unconditionally instead of silently omitting a button the
        # user might otherwise expect, mirroring the existing
        # `_saved_write_blocked_reason` convention for "unsupported for this
        # tag type" (see Saved -> file view's Write action).
        c.text((_PAD_X, list_top), tr("Mimic: not supported on this hardware"),
               font=small, fill=t.muted)
        list_top += 14
        if self._classic_attack_save_msg:
            label, value = self._classic_attack_save_msg
            msg = tr("Saved: {value}").format(value=value) if label == "SAVED" else value
            c.text((_PAD_X, list_top), msg[:40], font=small, fill=t.muted)
            list_top += 14

        content_bottom = h - (ACTION_BAR_H + 1 if result.sectors_found else HINT_H + _PAD_Y)
        rows: list[list[str]] = []
        for sector in range(result.sectors_total):
            sr = result.sectors.get(sector)
            key_hex = sr.key.hex().upper() if sr and sr.key else "-"
            key_a = key_hex if sr and sr.key_type == "A" else "-"
            key_b = key_hex if sr and sr.key_type == "B" else "-"
            rows.append([f"{sector:02d}", key_a, key_b])
        self._classic_sector_table.rows = rows
        self._classic_sector_table.selected_index = self._classic_sector_sel
        _follow_table_selection(self._classic_sector_table, self._classic_sector_sel,
                                 result.sectors_total, content_bottom - list_top)
        self._classic_sector_table.render(c, img, (0, list_top, w, content_bottom - list_top))

        # No "Emule" slot here -- MIFARE Classic emulation is hardware-
        # blocked (ADR-0029), see the note drawn above. Save stays gated on
        # at least one cracked sector.
        actions = ["Save"] if result.sectors_found else []
        if actions:
            render_action_bar(c, img, actions,
                               base_centers=self._ctx.capabilities.action_slot_centers,
                               key_labels=self._ctx.capabilities.action_slot_key_labels)
        else:
            render_key_hints(c, img, hints=[("▲▼", tr("Scroll")), ("ESC", tr("Back"))],
                             text_color=t.muted)

    def _render_read_classic_sector(self, c: Any, img: Any, theme: Any) -> None:
        from flint.display.config import _default_font
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(
            c, img, tr("SECTOR {sector:02d}").format(sector=self._classic_sector_detail),
                          title_color=t.accent, bg_color=t.status_bg)
        top = HEADER_H + _PAD_Y
        small = _default_font(t.font_size_xs)
        result = self._classic_attack_result
        sr = result.sectors.get(self._classic_sector_detail) if result else None
        if result is None or sr is None:
            render_key_hints(c, img, hints=[("ESC", tr("Back"))], text_color=t.muted)
            return

        key_line = tr("Key {type}  {key}").format(
            type=sr.key_type, key=sr.key.hex().upper()) if sr.key else tr("Key not found")
        c.text((_PAD_X, top), key_line, font=small, fill=t.muted)
        list_top = top + 14
        content_bottom = h - (HINT_H + _PAD_Y)
        trailer = _mifare_classic.sector_trailer_block(sr.sector, result.block_count)
        rows = []
        for block in sorted(sr.blocks):
            note = tr("Mfg") if (sr.sector == 0 and block == 0) else (
                tr("Trail") if block == trailer else "")
            rows.append([f"{block:02d}", sr.blocks[block].hex().upper(), note])
        self._classic_block_table.rows = rows
        self._classic_block_table.render(c, img, (0, list_top, w, content_bottom - list_top))
        render_key_hints(c, img, hints=[("▲▼", tr("Scroll")), ("ESC", tr("Back"))],
                         text_color=t.muted)

    def _enter_classic_sector(self, sr) -> None:
        self._classic_sector_detail = sr.sector
        self._classic_block_table.scroll_offset = 0
        self._screen = "read_classic_sector"

    def _on_key_read_classic_attack(self, key: str) -> "str | None":
        if self._classic_attack_running:
            if key == "BACK":
                self._classic_attack_stop.set()
            return None
        if self._classic_attack_error:
            if key == KEY1:
                tag = self._classic_attack_tag
                if tag is not None:
                    self._start_classic_attack(tag)
                return None
            if key == "BACK":
                self._start_read()
                self._screen = "read"
                return None
            return None
        result = self._classic_attack_result
        if result is not None:
            if key in ("UP", "DOWN"):
                step = -1 if key == "UP" else 1
                self._classic_sector_sel = max(
                    0, min(self._classic_sector_sel + step, result.sectors_total - 1))
                return None
            if key == "OK":
                sr = result.sectors.get(self._classic_sector_sel)
                if sr is not None and sr.blocks:
                    self._enter_classic_sector(sr)
                return None
        if result is not None and result.sectors_found and key == KEY1:
            self._save_classic_attack_result(result)
            return None
        if key == "BACK":
            self._start_read()
            self._screen = "read"
            return None
        return None

    def _on_key_read_classic_sector(self, key: str) -> "str | None":
        if key in ("UP", "DOWN"):
            self._classic_block_table.on_key(key)
            return None
        if key == "BACK":
            self._screen = "read_classic_attack"
            return None
        return None

    def _save_classic_attack_result(self, result) -> None:
        tag = self._classic_attack_tag
        if tag is None:
            return
        blocks: dict[int, bytes] = {}
        for sector in result.sectors.values():
            blocks.update(sector.blocks)
        try:
            nfc_file = build_mifare_classic(
                _uid_bytes(tag), _atqa_bytes(tag), tag.get("sak") or 0,
                _classic_type_name(result.block_count), result.block_count, blocks=blocks,
            )
            name = _tag_file_name(tag)
            path = self._lib.save(name, nfc_file)
            self._classic_attack_save_msg = ("SAVED", path.name)
        except Exception as exc:
            self._classic_attack_save_msg = ("SAVE", f"ERR: {exc}"[:48])

    # ------------------------------------------------------------------ #
    # Saved                                                               #
    # ------------------------------------------------------------------ #

    def _enter_saved(self) -> None:
        self._browse_screen.open_path(self._lib.user_root)

    def _render_saved(self, c: Any, img: Any, theme: Any) -> None:
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        labels = [label for label, _ in self._saved_root_actions()]
        self._browse_screen.render(c, img, replace(t, status_bar_h=HEADER_H),
                                   hints=[("OK", tr("Open")), ("ESC", tr("Back"))],
                                   actions=labels or None)

    def _saved_root_actions(self) -> "list[tuple[str, Callable[[], None]]]":
        entry = self._browse_screen.focused_entry
        if entry is not None and not entry.is_dir:
            return [(tr("Delete"), self._browse_delete)]
        return []

    def _browse_delete(self) -> None:
        entry = self._browse_screen.focused_entry
        if entry is None or entry.is_dir:
            return
        # A single bare key (4) now deletes, so ask first (ADR-0022).
        self._modal = Modal(tr("Delete tag?"), entry.name[:24],
                            on_result=partial(self._do_delete_saved, path=entry.path))

    def _do_delete_saved(self, confirmed: bool, *, path: Path) -> None:
        if confirmed:
            self._lib.delete(path)
            self._browse_screen.refresh()

    def _on_saved_file_delete(self, confirmed: bool, *, name: str) -> None:
        if confirmed:
            path = self._lib.resolve(name)
            if path is not None:
                self._lib.delete(path)
            self._browse_screen.refresh()
            self._screen = "saved"

    def _on_key_saved(self, key: str) -> "str | None":
        # Action slots (number keys 4-8) are handled here; everything else --
        # navigation, OK, BACK -- goes to FileBrowserScreen (ADR-0022).
        if key in _SLOT_KEYS:
            actions = self._saved_root_actions()
            slot = _SLOT_KEYS.index(key)
            if slot < len(actions):
                actions[slot][1]()
            return None
        result = self._browse_screen.on_key(key)
        if result == "BACK":
            self._screen = "home"
        return None

    def _open_saved_file(self, path: Path) -> None:
        self._enter_saved_file(path.name)
        self._screen = "saved_file"

    def _enter_saved_file(self, filename: str) -> None:
        self._saved_open = filename
        self._saved_msg = None
        readable = True
        try:
            nfc_file = self._lib.open(filename)
            blocked = _saved_write_blocked_reason(nfc_file)
        except Exception:
            blocked = "unreadable"
            readable = False
        actions: list[tuple[str, str]] = []
        if blocked is None:
            actions.append((tr("Write"), "write"))
        actions += [(tr("Rename"), "rename"), (tr("Delete"), "delete")]
        emulate_blocked = False
        if readable:
            if nfc_file.device_type == "Mifare Classic":
                # ADR-0029: the ST25R3916 has no custom-parity support in
                # listener mode -- MIFARE Classic emulation is blocked on
                # this hardware with no known workaround, confirmed on real
                # hardware. Never offer Mimic for it; the alert below
                # explains why, same convention as the Write-blocked reason.
                emulate_blocked = True
            else:
                # Emulate (#225) needs UID/ATQA/SAK, which every other
                # readable .nfc device type has -- unlike Write, it is never
                # blocked by type.
                actions.append((tr("Emule"), "emulate"))
        self._saved_actions = actions
        self._saved_blocked_reason = blocked
        self._saved_emulate_blocked = emulate_blocked

    def _render_saved_file(self, c: Any, img: Any, theme: Any) -> None:
        from flint.ui.primitives import draw_alert
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, self._saved_open or tr("FILE"),
                         title_color=t.accent, bg_color=t.status_bg)
        content_top = HEADER_H + _PAD_Y
        unreadable_reason = None
        try:
            nfc_file = self._lib.open(self._saved_open or "")
            rows = [
                [tr("TYPE"), nfc_file.device_type],
                ["UID", nfc_file.uid.hex(":")],
                ["ATQA", nfc_file.get("ATQA") or "-"],
                ["SAK", nfc_file.get("SAK") or "-"],
            ]
            # The specific chip, page count and stored NDEF payload were
            # already on disk but never shown here (found 2026-12-02) --
            # every NTAG/Ultralight file carries them (_nfcfile.py's
            # build_ntag_ultralight always sets "NTAG/Ultralight type",
            # "Pages total" and "Pages read" when the chip/page dump is
            # known from a real scan).
            if nfc_file.device_type == "NTAG/Ultralight":
                chip = nfc_file.get("NTAG/Ultralight type")
                if chip:
                    rows.append([tr("CHIP"), chip])
                total, read = nfc_file.get("Pages total"), nfc_file.get("Pages read")
                if total:
                    rows.append([tr("PAGES"), f"{read}/{total}" if read else total])
                rows.append([tr("NDEF"), _saved_ndef_summary(nfc_file)])
        except Exception as exc:
            # The exception message can be arbitrarily long (it can quote
            # the malformed line) -- the full reason goes in the same
            # full-width alert the blocked-write reason already uses below,
            # not in this table.
            unreadable_reason = str(exc)[:40]
            rows = [[tr("TYPE"), tr("Unreadable")]]
        self._saved_file_table.rows = rows
        # Bounded and scrollable, same reasoning and fix as
        # _render_read_detail's table just above (found 2026-12-02): CHIP/
        # PAGES/NDEF grew this past 4 rows for the first time, and an
        # unbounded table_h drew straight over the action bar underneath.
        # 22px reserved for a possible one-line alert right below it
        # (unreadable/blocked-write), whether or not one actually shows.
        table_h = min(ROW_H * (len(rows) + 1), h - ACTION_BAR_H - _PAD_Y - content_top - 22)
        self._saved_file_table.render(c, img, (0, content_top, w, table_h))

        pad_top = content_top + table_h + _PAD_Y
        if unreadable_reason:
            draw_alert(img, (_PAD_X, pad_top, w - _PAD_X, pad_top + 16), unreadable_reason, draw=c)
            pad_top += 20
        else:
            blocked_reasons = []
            if self._saved_blocked_reason and "write" not in [a for _, a in self._saved_actions]:
                blocked_reasons.append(self._saved_blocked_reason)
            if self._saved_emulate_blocked:
                # ADR-0029: no custom-parity support in listener mode on
                # this hardware -- Mimic is never offered for a MIFARE
                # Classic file (see _enter_saved_file()), this explains why
                # instead of leaving the missing action unexplained.
                blocked_reasons.append(tr("Mimic: not supported on this hardware"))
            if blocked_reasons:
                reason = (
                    tr("{write_reason} / {emulate_reason}").format(
                        write_reason=blocked_reasons[0],
                        emulate_reason=blocked_reasons[1],
                    )
                    if len(blocked_reasons) == 2
                    else blocked_reasons[0]
                )
                draw_alert(img, (_PAD_X, pad_top, w - _PAD_X, pad_top + 16),
                           reason, draw=c)
                pad_top += 20

        if self._saved_msg:
            from flint.display.config import _default_font
            c.text((_PAD_X, h - ACTION_BAR_H - 12), self._saved_msg[1][:40],
                    font=_default_font(t.font_size_xs), fill=t.muted)
        render_action_bar(c, img, [label for label, _ in self._saved_actions], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)

    def _on_key_saved_file(self, key: str) -> "str | None":
        if key in ("UP", "DOWN"):
            self._saved_file_table.on_key(key)
            return None
        action: str | None = None
        if key == "OK" and self._saved_actions:          # OK = first slot
            action = self._saved_actions[0][1]
        elif key in _SLOT_KEYS:
            slot = _SLOT_KEYS.index(key)
            if slot < len(self._saved_actions):
                action = self._saved_actions[slot][1]
        if action is not None:
            if action == "delete" and self._saved_open:
                # A single bare key fires this, so ask first (ADR-0022).
                name = self._saved_open
                self._modal = Modal(tr("Delete tag?"), name[:24],
                                    on_result=partial(self._on_saved_file_delete, name=name))
            elif action == "rename":
                current = (self._saved_open or "").removesuffix(".nfc")
                self._saved_rename_editor = StringEditor(current)
                self._screen = "saved_rename"
            elif action == "write":
                nfc_file = self._lib.open(self._saved_open or "")
                self._start_write_from_saved(nfc_file)
                self._screen = "write"
            elif action == "emulate":
                nfc_file = self._lib.open(self._saved_open or "")
                self._start_emulate(_tag_from_nfc_file(nfc_file), "saved_file")
            return None
        if key == "BACK":
            self._browse_screen.refresh()
            self._screen = "saved"
            return None
        return None

    def _render_saved_rename(self, c: Any, img: Any, theme: Any) -> None:
        from flint.display.config import _default_font
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, tr("RENAME"), title_color=t.accent, bg_color=t.status_bg)
        editor = self._saved_rename_editor
        if editor is not None:
            c.text((_PAD_X, HEADER_H + 10), editor.display,
                    font=_default_font(t.font_size_md), fill=t.fg)
        render_key_hints(c, img, hints=[("OK", tr("Confirm")), ("ESC", tr("Cancel"))],
                         text_color=t.muted)

    def _on_key_saved_rename(self, key: str) -> "str | None":
        editor = self._saved_rename_editor
        if editor is None:
            self._screen = "saved_file"
            return None
        done = editor.on_key(key)
        if done is True:
            path = self._lib.resolve(self._saved_open or "")
            if path is not None:
                try:
                    new_path = self._lib.rename(path, editor.value)
                    self._saved_open = new_path.name
                    self._browse_screen.refresh()
                except Exception as exc:
                    self._saved_msg = ("ERR", str(exc)[:48])
            self._screen = "saved_file"
            self._enter_saved_file(self._saved_open or "")
        elif done is False:
            self._screen = "saved_file"
        return None

    # ------------------------------------------------------------------ #
    # Write                                                               #
    # ------------------------------------------------------------------ #

    def _build_write_message(self) -> bytes:
        return _build_ndef_message(self._write_values)

    def _render_write(self, c: Any, img: Any, theme: Any) -> None:
        if self._write_step == 0:
            self._write_form.render(c, img, theme)
            return

        from flint.display.config import _default_font
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, tr("NFC - WRITE"), title_color=t.accent, bg_color=t.status_bg)
        top = HEADER_H + _PAD_Y
        body = (_PAD_X, top, w - 2 * _PAD_X, h - HINT_H - _PAD_Y - top)
        small = _default_font(t.font_size_xs)

        if self._write_step == 1:
            if self._writing:
                done, total = self._write_progress
                tx, ty, tw = draw_card_status(c, img, t, body, tr("Writing"),
                                               [tr("Place a blank tag"), tr("on the reader.")])
                if total:
                    ProgressBar(fraction=done / total, color=t.accent).render(c, img, (tx, ty, tw, 8))
                    c.text((tx, ty + 10), tr("{done}/{total} pages").format(done=done, total=total),
                           font=small, fill=t.muted)
            else:
                draw_card_status(c, img, t, body, tr("Waiting"),
                                 [tr("Place a blank tag"), tr("on the reader.")])
            render_key_hints(c, img, hints=[("ESC", tr("Cancel"))], text_color=t.muted)
            return

        label, detail = self._write_outcome or ("error", "unknown")
        if label == "ok":
            draw_card_status(c, img, t, body, tr("Written"), [detail[:26]], found=True)
            if self._write_offer_save:
                render_action_bar(
                    c, img, [tr("Save")],
                    base_centers=self._ctx.capabilities.action_slot_centers,
                    key_labels=self._ctx.capabilities.action_slot_key_labels,
                )
                return
            hints = [("OK", tr("New")), ("ESC", tr("Home"))]
        else:
            draw_error(c, img, t, body, detail)
            hints = [("OK", tr("Retry")), ("ESC", tr("Home"))]
        render_key_hints(c, img, hints=hints, text_color=t.muted)

    def _on_key_write(self, key: str) -> "str | tuple | None":
        if self._write_step == 0:
            return self._on_key_write_build(key)
        if self._write_step == 1:
            if key == "BACK":
                # Previously ignored outright while self._writing (bug found
                # 2026-12-02): the worker blocks on nfc_write_ndef()'s own
                # up-to-15s wait for a tag, which BACK did nothing to
                # shorten, so ESC only "worked" once that wait timed out on
                # its own. _stop_write() now cancels it directly (ADR-0022:
                # ESC always exits/cancels).
                if self._writing:
                    self._stop_write()
                self._write_step = 0
                self._screen = "home"
            return None
        # Result
        if key == "OK":
            self._write_step, self._write_outcome = 0, None
            self._write_preset_message = None
            return None
        if key == KEY1 and self._write_offer_save and self._write_outcome and self._write_outcome[0] == "ok":
            self._save_last_write()
            return None
        if key == "BACK":
            self._write_step, self._write_outcome = 0, None
            self._write_preset_message = None
            self._screen = "home"
            return None
        return None

    def _on_key_write_build(self, key: str) -> "str | tuple | None":
        result = self._write_form.on_key(key)
        if result == "SUBMIT":
            self._start_write()
            return None
        if result == "BACK":
            self._screen = "home"
            return None
        return result   # ("PUSH", VirtualKeyboardScreen) without a keyboard

    def _start_write(self) -> None:
        if self._write_preset_message is not None:
            message = self._write_preset_message
        else:
            try:
                message = self._build_write_message()
            except NdefBuildError as exc:
                self._write_outcome = ("error", str(exc))
                self._write_step = 2
                return
        self._write_step = 1
        self._writing = True
        self._write_progress = (0, 0)
        self._write_started = time.monotonic()
        self._write_stop.clear()
        self._write_thread = threading.Thread(target=self._write_worker, args=(message,), daemon=True)
        self._write_thread.start()

    def _on_write_progress(self, done: int, total: int) -> None:
        self._write_progress = (done, total)

    def _stop_write(self) -> None:
        self._write_stop.set()
        thread = self._write_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=_JOIN_TIMEOUT_S)

    def _write_worker(self, message: bytes) -> None:
        try:
            result = self._ctx.hal.nfc_write_ndef(
                message, timeout_s=15.0, on_progress=self._on_write_progress,
                stop=self._write_stop.is_set)
            if self._write_stop.is_set():
                # Cancelled via BACK (_on_key_write already moved the screen
                # away) -- nothing to show, and setting an outcome now would
                # otherwise race the key handler's own navigation and flash
                # a stale "no tag found" result right after backing out.
                return
            if result is None:
                self._write_outcome = ("error", "no tag found")
            elif result["written"]:
                self._write_outcome = ("ok", f"UID {result['uid']}")
                self._write_offer_save = self._write_preset_message is None
                self._write_last_message = message
            else:
                self._write_outcome = ("error", str(result["reason"]))
        except Exception as exc:
            if not self._write_stop.is_set():
                self._write_outcome = ("error", str(exc))
        finally:
            self._writing = False
            if not self._write_stop.is_set():
                self._write_step = 2

    def _save_last_write(self) -> None:
        last_message = self._write_last_message
        if last_message is None:
            return
        tlv = bytes([0x03, len(last_message)]) + last_message + bytes([0xFE])
        pages = [tlv[i:i + 4].ljust(4, b"\x00") for i in range(0, len(tlv), 4)]
        f = build_ntag_ultralight(uid=b"\x00\x00\x00\x00", atqa=b"\x00\x00", sak=0x00,
                                   ntag_type=None, pages=[bytes(4)] * 4 + pages, pages_complete=False)
        try:
            self._lib.save(f"NDEF {self._write_values.get('kind', 'URL')}", f)
            self._write_offer_save = False
        except Exception:
            pass

    def _start_write_from_saved(self, nfc_file) -> None:
        """Entry point used by the Saved file view's Write button: replays
        the file's stored NDEF message instead of building a new one, so
        the flow starts at Place, not Build."""
        self._write_preset_message = _ndef_message_from_nfc_file(nfc_file)
        self._write_step = 0
        self._start_write()

    # ------------------------------------------------------------------ #
    # Emulate (Listener, #225)                                            #
    # ------------------------------------------------------------------ #

    def _start_emulate(self, tag: dict, return_screen: str) -> None:
        self._emulate_tag = tag
        self._emulate_return_screen = return_screen
        self._emulate_counts = {"selected": 0, "read": 0, "write": 0}
        self._emulate_selected = False
        self._emulate_error = None
        self._emulate_stop.clear()
        self._emulate_running = True
        self._screen = "emulate"
        self._ctx.ui_fps_cap = _EMULATE_UI_FPS
        self._emulate_thread = threading.Thread(
            target=self._emulate_worker, args=(tag,), daemon=True)
        self._emulate_thread.start()

    def _stop_emulate(self) -> None:
        self._emulate_stop.set()
        thread = self._emulate_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=_JOIN_TIMEOUT_S)

    def _emulate_worker(self, tag: dict) -> None:
        def on_event(event: dict) -> None:
            kind = event.get("kind")
            if kind == "selected":
                self._emulate_selected = True
                self._emulate_counts["selected"] = self._emulate_counts.get("selected", 0) + 1
            elif kind in ("read", "write"):
                self._emulate_counts[kind] = self._emulate_counts.get(kind, 0) + 1

        try:
            self._ctx.hal.nfc_emulate(tag, stop=self._emulate_stop.is_set, on_event=on_event)
        except Exception as exc:
            self._emulate_error = str(exc) or type(exc).__name__
        finally:
            self._emulate_running = False
            self._ctx.ui_fps_cap = None

    def _render_emulate(self, c: Any, img: Any, theme: Any) -> None:
        from flint.ui.primitives import draw_alert
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, tr("EMULATE"), title_color=t.accent, bg_color=t.status_bg)
        top = HEADER_H + _PAD_Y
        body = (_PAD_X, top, w - 2 * _PAD_X, h - HINT_H - _PAD_Y - top)
        counts = self._emulate_counts
        # "selected" (the reader completed anticollision/SELECT) is shown
        # even for tag types with no Type 2 memory (Classic/DESFire/plain
        # ISO14443-3A) -- reads/writes alone stay at 0 for those forever,
        # which looked like nothing was happening even while a real reader
        # was actively re-reading the tag (confirmed on real hardware
        # 2026-12-01, selection logged repeatedly with no visible UI change).
        summary = tr("Selected {selected}x · {reads} reads · {writes} writes").format(
            selected=counts.get("selected", 0),
            reads=counts.get("read", 0),
            writes=counts.get("write", 0),
        )

        if self._emulate_error:
            draw_error(c, img, t, body, self._emulate_error)
            render_key_hints(c, img, hints=[("ESC", tr("Back"))], text_color=t.muted)
            return

        if self._emulate_running:
            draw_card_status(
                c, img, t, body, tr("Emulating"),
                [tr("Present to a reader."),
                 tr("Selected {n}x").format(n=counts.get("selected", 0)),
                 tr("{reads} reads · {writes} writes").format(
                     reads=counts.get("read", 0), writes=counts.get("write", 0))],
                found=self._emulate_selected)
            render_key_hints(c, img, hints=[("ESC", tr("Stop"))], text_color=t.muted)
            return

        draw_alert(
            img, (_PAD_X, top, w - _PAD_X, top + 32),
            tr("Emulation stopped — {summary}").format(summary=summary), draw=c)
        render_key_hints(c, img, hints=[("OK", tr("Back")), ("ESC", tr("Back"))],
                         text_color=t.muted)

    def _on_key_emulate(self, key: str) -> "str | None":
        if self._emulate_running:
            if key == "BACK":
                # Used to just stop and stay on an "Emulation stopped --
                # Selected Nx..." screen, needing a second BACK/OK to
                # actually leave (user feedback, 2026-12-02: go straight
                # back to the tag details, from Read or from Saved, either
                # way -- that summary screen isn't needed at all).
                # _stop_emulate() joins the worker thread (with a timeout),
                # so this is still synchronous and safe to follow with an
                # immediate navigation.
                self._stop_emulate()
                self._screen = self._emulate_return_screen
            return None
        if key in ("OK", "BACK"):
            self._screen = self._emulate_return_screen
            return None
        return None

    # ------------------------------------------------------------------ #
    # CLI support (Track 2) -- see docs/flint-cli.md                      #
    # ------------------------------------------------------------------ #

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: "Callable[[dict], None]",
        should_stop: "Callable[[], bool]",
    ) -> None:
        self._ctx = ctx
        if args.get("action") == "write":
            self._cli_write(ctx, args, emit)
        else:
            self._cli_read(ctx, args, emit, should_stop)

    def _cli_read(self, ctx: Any, args: dict, emit: "Callable[[dict], None]",
                  should_stop: "Callable[[], bool]") -> None:
        caps = ctx.hal.nfc_capabilities()
        if not caps.get("has_nfc"):
            error = str(caps.get("error") or "No NFC hardware detected")
            emit({"type": "line", "text": f"error: {error}"})
            emit({"type": "result", "data": {"tags": [], "error": error}})
            return

        timeout_s = 5.0
        emit({"type": "line", "text": f"scanning for a tag ({timeout_s:.0f}s)..."})
        try:
            tags = ctx.hal.nfc_scan(timeout_s=timeout_s)
        except Exception as exc:
            emit({"type": "line", "text": f"error: {exc}"})
            emit({"type": "result", "data": {"tags": [], "error": str(exc)}})
            return

        for tag in tags:
            emit({"type": "line", "text": f"uid={tag['uid']} type={tag['type']} sak={tag.get('sak')}"})
            if args.get("save"):
                try:
                    nfc_file = _nfc_file_for_tag(tag)
                    path = self._lib.save(_tag_file_name(tag), nfc_file)
                    emit({"type": "line", "text": f"saved: {path.name}"})
                except Exception as exc:
                    emit({"type": "line", "text": f"save failed: {exc}"})
        if not tags:
            emit({"type": "line", "text": "no tag found"})
        emit({"type": "result", "data": {"tags": [_tag_export(t) for t in tags]}})

    def _cli_write(self, ctx: Any, args: dict, emit: "Callable[[dict], None]") -> None:
        try:
            message = _build_ndef_message(args)
        except NdefBuildError as exc:
            emit({"type": "line", "text": f"error: {exc}"})
            emit({"type": "result", "data": {"written": False, "reason": str(exc)}})
            return

        timeout_s = 15.0
        emit({"type": "line", "text": f"place tag on reader ({timeout_s:.0f}s)..."})
        try:
            result = ctx.hal.nfc_write_ndef(message, timeout_s=timeout_s)
        except Exception as exc:
            emit({"type": "line", "text": f"error: {exc}"})
            emit({"type": "result", "data": {"written": False, "reason": str(exc)}})
            return
        if result is None:
            emit({"type": "line", "text": "no tag presented"})
            emit({"type": "result", "data": {"written": False, "reason": "no tag presented"}})
            return
        emit({"type": "line", "text": f"written={result['written']} uid={result['uid']} reason={result['reason']}"})
        emit({"type": "result", "data": result})
