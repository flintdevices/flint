from __future__ import annotations
import json
import logging
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from flint.core.tool import flint_tool
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from pixie.screens.detail_screen import DetailField, DetailScreen
from pixie.screens.param_screen import ParamDef
from pixie.widgets import ScrollableTable, ROW_H
from pixie.widgets import RadarPulse
from tools.nfc._ndef import NdefError, NdefRecord, parse_message
from tools.nfc._visuals import anim_phase, draw_error, draw_waiting

_log = logging.getLogger(__name__)

_monotonic = time.monotonic   # patched in tests
_LOOT_DIR = Path.home() / "flint" / "loot" / "NFC"

_HEADER_H = HEADER_H
_PAD_X    = 4
_PAD_Y    = 4

_IDLE     = "idle"       # stopped: failed to start, or the listener hit an error
_SCANNING = "scanning"   # listening for tags (with or without rows yet)

_POLL_TIMEOUT_S = 0.5    # per nfc_scan() call; keeps BACK / deinit responsive
_POLL_PAUSE_S   = 0.3    # after a hit, so a tag left on the reader is not re-read in a tight loop
_JOIN_TIMEOUT_S = 1.0    # deinit waits this long for the RF field to be switched off
_ROW_H          = ROW_H  # tracks pixie.widgets.scrollable_table's row height (ADR-0020)

_DETAIL_VALUE_COLS  = 32   # DetailScreen right-aligns one line per row; longer values wrap
_DETAIL_TEXT_ROWS   = 4    # decoded NDEF text rows before it is cut with an ellipsis
_DETAIL_RAW_BYTES   = 64   # raw NDEF bytes shown; the rest is summarised
_DETAIL_RAW_PER_ROW = 8
_DETAIL_MAX_RECORDS = 6

# ISO 14443-3 SAK -> tag family. A hint only: clones and re-programmed cards
# can report a SAK that does not match their real silicon.
_SAK_FAMILY = {
    0x00: "Type 2 (Ultralight/NTAG)",
    0x08: "MIFARE Classic 1K",
    0x09: "MIFARE Classic Mini",
    0x18: "MIFARE Classic 4K",
    0x20: "ISO-DEP (14443-4)",
    0x28: "MIFARE Classic 1K",   # same silicon family as 0x08, seen on some clones
    0x38: "MIFARE Classic 4K",   # same silicon family as 0x18, seen on some clones
}


def _family_for_sak(sak: "int | None") -> "str | None":
    """Family hint for a SAK not in the exact-match table above: bit 0x20 set
    (and not already a known family) means ISO-DEP (14443-4) is layered on
    top — covers DESFire, MIFARE Plus SL3, NTAG 4xx, and other ISO-DEP tags
    that do not use the plain SAK=0x20 byte."""
    if sak is None:
        return None
    family = _SAK_FAMILY.get(sak)
    if family is not None:
        return family
    return "ISO-DEP (14443-4)" if (sak & 0x20) else None

_ERROR_MAX_LEN = 96
_ERROR_WRAP_COLS = 34
_ERROR_MAX_LINES = 4

_NDEF_SUMMARY_MAX_LEN = 40


def _ndef_summary(tag: dict) -> str:
    """Short table-cell summary of a tag's NDEF content (issue #65)."""
    ndef = tag.get("ndef")
    if not ndef:
        return "-"
    message = ndef.get("message")
    if not message:
        return "empty" if ndef.get("readable") else "locked"
    try:
        records = parse_message(message)
    except NdefError:
        return f"{len(message)}B"
    first = next((r for r in records if r.summary), None)
    if first is None:
        return f"{len(message)}B"
    more = f" +{len(records) - 1}" if len(records) > 1 else ""
    return first.summary[:_NDEF_SUMMARY_MAX_LEN - len(more)] + more


# GET_VERSION (product type, subtype, storage size) -> chip, from the NXP
# NTAG21x / MIFARE Ultralight EV1 datasheets.
_CHIP_NAMES = {
    (0x04, 0x01, 0x0B): "NTAG210",
    (0x04, 0x01, 0x0E): "NTAG212",
    (0x04, 0x02, 0x0F): "NTAG213",
    (0x04, 0x02, 0x11): "NTAG215",
    (0x04, 0x02, 0x13): "NTAG216",
    (0x03, 0x01, 0x0B): "Ultralight EV1 (MF0UL11)",
    (0x03, 0x01, 0x0E): "Ultralight EV1 (MF0UL21)",
}


def _chip_name(version: bytes) -> "str | None":
    """Name of the chip behind a Type 2 GET_VERSION reply. Unknown chips are
    shown as their raw bytes rather than guessed."""
    if len(version) != 8:
        return None
    nxp = version[1] == 0x04
    known = _CHIP_NAMES.get((version[2], version[3], version[6])) if nxp else None
    return known or (("NXP " if nxp else "") + version.hex(" ").upper())


def _wrap_value(text: str, max_rows: int) -> list[str]:
    """Splits `text` into rows of _DETAIL_VALUE_COLS; the last row ends in an
    ellipsis when the text does not fit in `max_rows`."""
    rows = [text[i:i + _DETAIL_VALUE_COLS] for i in range(0, len(text), _DETAIL_VALUE_COLS)] or [""]
    if len(rows) > max_rows:
        rows = rows[:max_rows]
        rows[-1] = rows[-1][:_DETAIL_VALUE_COLS - 1] + "…"
    return rows


def _labelled_rows(label: str, values: list[str]) -> list[DetailField]:
    """First row carries the label, continuation rows an empty one."""
    return [DetailField(key=label.lower(), label=label if i == 0 else "", value=v) for i, v in enumerate(values)]


def _record_fields(record: NdefRecord, number: "int | None") -> list[DetailField]:
    """Rows for one record; `number` prefixes the labels when the message has several."""
    rows: list[DetailField] = []
    for label, value in record.fields:
        prefix = f"{number} " if number is not None and not rows else ("  " if number is not None else "")
        rows.extend(_labelled_rows(prefix + label, _wrap_value(value, _DETAIL_TEXT_ROWS)))
    if not rows:
        rows.append(DetailField(key="kind", label=f"{number} {record.kind}" if number is not None else record.kind, value=""))
    return rows


def _ndef_message_fields(message: bytes) -> list[DetailField]:
    try:
        records = parse_message(message)
    except NdefError as exc:
        return [
            DetailField(key="ndef", label="NDEF", value=f"{len(message)} B"),
            *_labelled_rows("PARSE", _wrap_value(str(exc), 2)),
        ]

    count = len(records)
    rows = [DetailField(key="ndef", label="NDEF", value=f"{count} record{'s' if count != 1 else ''}")]
    for i, record in enumerate(records[:_DETAIL_MAX_RECORDS], start=1):
        rows.extend(_record_fields(record, i if count > 1 else None))
    if count > _DETAIL_MAX_RECORDS:
        rows.append(DetailField(key="more", label="", value=f"+{count - _DETAIL_MAX_RECORDS} more records"))
    return rows


def _detail_fields(tag: dict) -> list[DetailField]:
    """Key/value rows for the tag detail screen (issue #65).

    The screen shows ~8 rows without scrolling, so when the tag carries an
    NDEF message its content comes right after the UID, ahead of the chip
    identity rows.
    """
    sak = tag.get("sak")
    uid = DetailField(key="uid", label="UID", value=tag["uid"], accent=True)
    identity = [
        DetailField(key="type", label="TYPE", value=tag["type"]),
        DetailField(key="atqa", label="ATQA", value=tag.get("atqa") or "-"),
        DetailField(key="sak", label="SAK", value=f"0x{sak:02X}" if sak is not None else "-"),
    ]
    family = _family_for_sak(sak)
    if family:
        identity.append(DetailField(key="family", label="FAMILY", value=family))
    version = tag.get("version")
    chip = _chip_name(version) if version else None
    if chip:
        identity.append(DetailField(key="chip", label="CHIP", value=chip))
    ats = tag.get("ats")
    if ats:
        ats_rows = [" ".join(f"{b:02X}" for b in ats[i:i + _DETAIL_RAW_PER_ROW])
                    for i in range(0, len(ats), _DETAIL_RAW_PER_ROW)]
        identity.extend(_labelled_rows("ATS", ats_rows))

    ndef = tag.get("ndef")
    if not ndef:
        return [uid, *identity, DetailField(key="ndef", label="NDEF", value="-")]

    identity.append(DetailField(key="capacity", label="CAPACITY", value=f"{ndef.get('capacity', 0)} B"))
    message = ndef.get("message")
    if not message:
        status = "empty" if ndef.get("readable") else "locked"
        return [uid, *identity, DetailField(key="ndef", label="NDEF", value=status)]

    shown = message[:_DETAIL_RAW_BYTES]
    raw_rows = [
        " ".join(f"{b:02X}" for b in shown[i:i + _DETAIL_RAW_PER_ROW])
        for i in range(0, len(shown), _DETAIL_RAW_PER_ROW)
    ]
    if len(message) > len(shown):
        raw_rows.append(f"+{len(message) - len(shown)} more bytes")
    return [uid, *_ndef_message_fields(message), *identity, *_labelled_rows("RAW", raw_rows)]


def _seen_text(age_s: float) -> str:
    if age_s < 1.5:
        return "now"
    if age_s < 60:
        return f"{int(age_s)}s ago"
    return f"{int(age_s // 60)}m ago"


def _tag_export(tag: dict, saved_at: "str | None" = None) -> dict:
    """JSON-serialisable snapshot of a tag, for the loot folder and the CLI
    (tags carry raw bytes that json.dumps cannot encode). `saved_at` is omitted
    from the result when None."""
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
    export = {
        "uid": tag["uid"],
        "type": tag["type"],
        "atqa": tag.get("atqa"),
        "sak": sak,
        "family": _family_for_sak(sak),
        "chip": _chip_name(version) if version else None,
        "version_hex": version.hex() if version else None,
        "ats_hex": tag["ats"].hex() if tag.get("ats") else None,
        "ndef": exported_ndef,
    }
    return {"saved_at": saved_at, **export} if saved_at is not None else export


def _save_tag(tag: dict) -> str:
    """Writes the tag to the loot folder and returns the file name. Files are
    created 0600 (a tag can carry Wi-Fi keys) and never overwrite an earlier save."""
    now = datetime.now()
    _LOOT_DIR.mkdir(parents=True, exist_ok=True)
    base = f"nfc_{tag['uid'].replace(':', '')}_{now.strftime('%Y%m%d_%H%M%S')}"
    payload = json.dumps(_tag_export(tag, now.isoformat(timespec="seconds")), indent=2)
    for n in range(1, 100):
        name = f"{base}.json" if n == 1 else f"{base}_{n}.json"
        try:
            fd = os.open(_LOOT_DIR / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        with os.fdopen(fd, "w") as fh:
            fh.write(payload)
        return name
    raise FileExistsError(f"too many saves of {tag['uid']} in the same second")


@flint_tool
class NfcScanTool:
    id       = "nfc_scan"
    name     = "NFC Scan"
    category = "NFC"
    icon     = None
    help_text = """\
Reads NFC-A tags (ISO 14443-A): UID, SAK, and NDEF content for
Type 2 / Ultralight / NTAG-compatible tags.

Listens continuously: hold a tag to the reader and it is added to
the table. A tag already listed is not added twice. Reading goes on
while a tag's details are open.

# Controls
OK         Open the details of the selected tag; in the details, save it
UP / DOWN  Select a row (the newest is selected until you move)
TAB        Clear the table
BACK       Exit; in the details, back to the table

Saved tags go to ~/flint/loot/NFC as JSON (readable only by you).
"""

    cli_params: list[ParamDef] = []

    def __init__(self) -> None:
        self._state: str = _IDLE
        self._tags: list[dict] = []
        self._last_seen: dict[str, float] = {}   # uid -> monotonic time of the latest read
        self._error: str | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._table = ScrollableTable(columns=["TYPE", "UID", "SAK", "NDEF"], col_widths=[40, 150, 30, 90])
        self._selected: int | None = None   # None = follow the newest row
        self._detail: DetailScreen | None = None
        self._detail_uid: str | None = None
        self._save_msg: tuple[str, str] | None = None   # (label, value) shown in the details

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._close_detail()
        self._clear_tags()
        self._error = None
        self._start_listening()

    def deinit(self, ctx) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=_JOIN_TIMEOUT_S)
        self._state = _IDLE

    def render(self, c, img, theme=None) -> None:
        _t = theme or Theme()
        if self._detail is not None:
            self._refresh_detail()
            self._detail.render(c, img, _t)
            return

        w, h = img.width, img.height

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        draw_tool_header(c, img, "NFC SCAN", title_color=_t.accent, bg_color=_t.status_bg)

        content_top    = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y

        with self._lock:
            tags = list(self._tags)

        if tags:
            table = self._table
            table.rows = [
                [t["type"], t["uid"], str(t["sak"]) if t["sak"] is not None else "-", _ndef_summary(t)]
                for t in tags
            ]
            max_rows = max(1, (content_bottom - content_top - _ROW_H) // _ROW_H)
            selected = self._selected_index()
            offset = table.scroll_offset
            if selected < offset:
                offset = selected
            elif selected >= offset + max_rows:
                offset = selected - max_rows + 1
            table.scroll_offset = max(0, min(offset, max(0, len(tags) - max_rows)))
            table.selected_index = selected
            table.render(c, img, (0, content_top, w, content_bottom - content_top))
            if self._state == _SCANNING:   # live "still listening" indicator in the header
                RadarPulse(anim_phase(), color=_t.accent, bg=_t.status_bg).render(c, img, (w - 22, 2, 18, 16))
            clear_label = "Clear" if self._state == _SCANNING else "Rescan"
            render_key_hints(
                c, img, hints=[("OK", "Details"), ("TAB", clear_label), ("BACK", "Exit")], text_color=_t.muted,
            )
            return

        body = (_PAD_X, content_top, w - 2 * _PAD_X, content_bottom - content_top)
        if self._state == _SCANNING:
            draw_waiting(c, img, _t, body, "Waiting for a tag",
                         ["Hold a tag or card flat", "on the reader. It is added", "to the list on its own."])
            render_key_hints(c, img, hints=[("BACK", "Exit")], text_color=_t.muted)
            return
        # IDLE: stopped, usually because of an error — show why and what to try
        draw_error(c, img, _t, body, self._error or "no tag found")
        render_key_hints(c, img, hints=[("OK", "Retry"), ("BACK", "Exit")], text_color=_t.muted)

    def on_key(self, ctx, key: str) -> str | None:
        if self._detail is not None:
            if key == "OK":
                self._save_detail()
                return None
            if self._detail.on_key(key) == "BACK":
                self._close_detail()   # back to the live table, not out of the tool
            return None

        if key == "OK":
            if not self._open_detail() and self._state != _SCANNING:
                self._start_listening()   # nothing to show and stopped: retry
            return None

        if key == "TAB":
            self._clear_tags()
            if self._state != _SCANNING:
                self._start_listening()
            return None

        if key in ("UP", "DOWN"):
            self._move_selection(-1 if key == "UP" else 1)
            return None

        if key == "BACK":
            self._stop.set()
            self._state = _IDLE
            return "BACK"
        return None

    # ------------------------------------------------------------------ #
    # Selection and detail view                                           #
    # ------------------------------------------------------------------ #

    def _resolve_selection(self, count: int) -> int:
        """The highlighted row for `count` tags: the user's choice, else the newest."""
        if count == 0:
            return 0
        if self._selected is None:
            return count - 1
        return max(0, min(self._selected, count - 1))

    def _selected_index(self) -> int:
        with self._lock:
            return self._resolve_selection(len(self._tags))

    def _move_selection(self, step: int) -> None:
        with self._lock:
            count = len(self._tags)
            if count == 0:
                return
            target = max(0, min(self._resolve_selection(count) + step, count - 1))
            # Landing on the newest row resumes following it as new tags arrive.
            self._selected = None if target == count - 1 else target

    def _open_detail(self) -> bool:
        with self._lock:
            if not self._tags:
                return False
            uid = self._tags[self._resolve_selection(len(self._tags))]["uid"]
        self._detail_uid = uid
        self._save_msg = None
        self._detail = DetailScreen(
            "TAG DETAILS", [], module_name="nfc_scan",
            key_hints=[("OK", "Save"), ("▲▼", "Scroll"), ("BACK", "Back")],
        )
        self._refresh_detail()
        return True

    def _refresh_detail(self) -> None:
        """Rebuilds the open detail rows from the live tag data, so a re-read
        (or the passing seconds) shows up without leaving the view."""
        if self._detail is None:
            return
        with self._lock:
            tag = next((dict(t) for t in self._tags if t["uid"] == self._detail_uid), None)
            last = self._last_seen.get(self._detail_uid or "")
        if tag is None:
            return
        rows = _detail_fields(tag)
        extra: list[DetailField] = []
        if last is not None:
            extra.append(DetailField(key="seen", label="SEEN", value=_seen_text(_monotonic() - last)))
        if self._save_msg is not None:
            label, value = self._save_msg
            extra.extend(_labelled_rows(label, _wrap_value(value, 2)))
        self._detail.set_fields([rows[0], *extra, *rows[1:]])

    def _save_detail(self) -> None:
        with self._lock:
            tag = next((dict(t) for t in self._tags if t["uid"] == self._detail_uid), None)
        if tag is None:
            return
        try:
            self._save_msg = ("SAVED", _save_tag(tag))
        except Exception as exc:
            _log.exception("nfc_scan: saving %s failed", tag["uid"])
            self._save_msg = ("SAVE", f"ERR: {exc}"[:64])

    def _close_detail(self) -> None:
        self._detail = None
        self._detail_uid = None
        self._save_msg = None

    # ------------------------------------------------------------------ #
    # Continuous listening (on-device UI)                                 #
    # ------------------------------------------------------------------ #

    def _clear_tags(self) -> None:
        with self._lock:
            self._tags = []
            self._last_seen = {}
        self._table.scroll_offset = 0
        self._selected = None

    def _add_tag(self, tag: dict) -> None:
        """Adds a new UID as a row; a UID already listed keeps its row but takes
        the latest data (the tag may have been rewritten) and a fresh 'seen' time."""
        uid = tag["uid"]
        with self._lock:
            if uid in self._last_seen:
                index = next(i for i, t in enumerate(self._tags) if t["uid"] == uid)
                self._tags[index] = tag
            else:
                self._tags.append(tag)
            self._last_seen[uid] = _monotonic()

    def _start_listening(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._error = None
        self._stop.clear()
        self._state = _SCANNING
        self._thread = threading.Thread(target=self._listen, daemon=True)
        self._thread.start()

    def _listen(self) -> None:
        try:
            caps = self._ctx.hal.nfc_capabilities()
            if not caps.get("has_nfc"):
                self._error = str(caps.get("error") or "No NFC hardware detected")[:_ERROR_MAX_LEN]
                _log.error("nfc_scan: %s", self._error)
                return

            while not self._stop.is_set():
                tags = self._ctx.hal.nfc_scan(timeout_s=_POLL_TIMEOUT_S)
                if self._stop.is_set():
                    break
                for tag in tags:
                    self._add_tag(tag)
                if tags:
                    self._stop.wait(_POLL_PAUSE_S)
        except Exception as exc:
            _log.exception("nfc_scan listener failed")
            self._error = str(exc)[:_ERROR_MAX_LEN] or type(exc).__name__
        finally:
            self._state = _IDLE

    # ------------------------------------------------------------------ #
    # Single scan, used by the CLI                                         #
    # ------------------------------------------------------------------ #

    def _worker(self) -> None:
        try:
            caps = self._ctx.hal.nfc_capabilities()
            if not caps.get("has_nfc"):
                self._error = str(caps.get("error") or "No NFC hardware detected")[:_ERROR_MAX_LEN]
                _log.error("nfc_scan: %s", self._error)
                return

            tags = self._ctx.hal.nfc_scan(timeout_s=3.0)
            if not self._stop.is_set():
                self._tags = tags
        except Exception as exc:
            _log.exception("nfc_scan worker failed")
            self._error = str(exc)[:_ERROR_MAX_LEN] or type(exc).__name__
        finally:
            self._state = _IDLE

    # ------------------------------------------------------------------ #
    # CLI support (Track 2)                                                #
    # ------------------------------------------------------------------ #

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if self._state == _SCANNING:
            emit({"type": "line", "text": "nfc scan is already running"})
            return

        self._ctx = ctx
        self._tags = []
        self._error = None
        self._stop.clear()
        self._state = _SCANNING
        emit({"type": "line", "text": "scanning for NFC tags"})

        thread = threading.Thread(target=self._worker, daemon=True)
        thread.start()

        while self._state == _SCANNING and not should_stop():
            time.sleep(0.5)

        if self._state == _SCANNING:
            self._stop.set()
        thread.join(timeout=1.0)
        if self._state == _SCANNING:
            self._state = _IDLE

        if self._error:
            emit({"type": "line", "text": f"error: {self._error}"})
        emit({"type": "result", "data": {"tags": [_tag_export(t) for t in self._tags], "error": self._error}})
