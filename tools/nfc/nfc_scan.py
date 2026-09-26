from __future__ import annotations
import logging
import textwrap
import threading
import time
from typing import Any, Callable

from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import (
    ERROR,
    WARNING,
)
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from pixie.screens.param_screen import ParamDef
from pixie.widgets import ScrollableTable

_log = logging.getLogger(__name__)

_HEADER_H = HEADER_H
_PAD_X    = 4
_PAD_Y    = 4

_IDLE     = "idle"       # stopped: failed to start, or the listener hit an error
_SCANNING = "scanning"   # listening for tags (with or without rows yet)

_POLL_TIMEOUT_S = 0.5    # per nfc_scan() call; keeps BACK / deinit responsive
_POLL_PAUSE_S   = 0.3    # after a hit, so a tag left on the reader is not re-read in a tight loop
_JOIN_TIMEOUT_S = 1.0    # deinit waits this long for the RF field to be switched off
_ROW_H          = 14     # ScrollableTable row height

_ERROR_MAX_LEN = 96
_ERROR_WRAP_COLS = 34
_ERROR_MAX_LINES = 4

_NDEF_SUMMARY_MAX_LEN = 40
_NDEF_URI_PREFIXES = {
    0x00: "", 0x01: "http://www.", 0x02: "https://www.",
    0x03: "http://", 0x04: "https://", 0x05: "tel:", 0x06: "mailto:",
}


def _decode_ndef_record(message: bytes) -> "str | None":
    """Decodes the first short NDEF record's payload into a display string,
    for the common well-known URI ('U') and Text ('T') record types.
    Returns None for anything else (caller falls back to a byte count)."""
    if len(message) < 3 or not (message[0] & 0x10):  # SR (short record) bit
        return None
    tnf = message[0] & 0x07
    type_len = message[1]
    payload_len = message[2]
    header = 3
    if len(message) < header + type_len + payload_len:
        return None
    record_type = message[header:header + type_len]
    payload = message[header + type_len:header + type_len + payload_len]

    if tnf == 0x01 and record_type == b"U" and payload:
        text = _NDEF_URI_PREFIXES.get(payload[0], "") + payload[1:].decode("ascii", errors="replace")
        return text[:_NDEF_SUMMARY_MAX_LEN]
    if tnf == 0x01 and record_type == b"T" and payload:
        lang_len = payload[0] & 0x3F
        text = payload[1 + lang_len:].decode("utf-8", errors="replace")
        return text[:_NDEF_SUMMARY_MAX_LEN]
    return None


def _ndef_summary(tag: dict) -> str:
    """Short table-cell summary of a tag's NDEF content (issue #65)."""
    ndef = tag.get("ndef")
    if not ndef:
        return "-"
    message = ndef.get("message")
    if not message:
        return "empty" if ndef.get("readable") else "locked"
    decoded = _decode_ndef_record(message)
    return decoded if decoded is not None else f"{len(message)}B"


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
the table. A tag already listed is not added twice.

# Controls
OK         Clear the table
UP / DOWN  Scroll the table
BACK       Exit (switches the RF field off)
"""

    cli_params: list[ParamDef] = []

    def __init__(self) -> None:
        self._state: str = _IDLE
        self._tags: list[dict] = []
        self._seen: set[str] = set()
        self._error: str | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._table = ScrollableTable(columns=["TYPE", "UID", "SAK", "NDEF"], col_widths=[40, 150, 30, 90])
        self._follow = True   # keep the newest row visible until the user scrolls up

    def init(self, ctx) -> None:
        self._ctx = ctx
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
        w, h = img.width, img.height
        font_base = _default_font(_t.font_size_md)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        draw_tool_header(c, img, "NFC SCAN", title_color=_t.accent, bg_color=_t.status_bg)

        content_top    = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y
        cy = content_top + 6

        with self._lock:
            tags = list(self._tags)

        if tags:
            table = self._table
            table.rows = [
                [t["type"], t["uid"], str(t["sak"]) if t["sak"] is not None else "-", _ndef_summary(t)]
                for t in tags
            ]
            max_rows = max(1, (content_bottom - content_top - _ROW_H) // _ROW_H)
            newest_first_visible = max(0, len(tags) - max_rows)
            if self._follow:
                table.scroll_offset = newest_first_visible
            table.scroll_offset = min(table.scroll_offset, newest_first_visible)
            table.highlight_last = True
            table.render(c, img, (0, content_top, w, content_bottom - content_top))
            hints = [("OK", "Clear"), ("BACK", "Exit")] if self._state == _SCANNING else [("OK", "Scan"), ("BACK", "Exit")]
            render_key_hints(c, img, hints=hints, text_color=_t.muted)
            return

        if self._state == _SCANNING:
            c.text((_PAD_X, cy), "Waiting for a tag", font=font_base, fill=WARNING)
            render_key_hints(c, img, hints=[("BACK", "Exit")], text_color=_t.muted)
            return

        # IDLE: stopped, usually because of an error — show why instead of an empty screen
        if self._error:
            lines = textwrap.wrap(self._error, _ERROR_WRAP_COLS)[:_ERROR_MAX_LINES]
            for i, line in enumerate(["Scan failed"] + lines):
                c.text((_PAD_X, cy + i * (_t.font_size_md + 2)), line, font=font_base,
                       fill=ERROR if i == 0 else _t.muted)
        render_key_hints(c, img, hints=[("OK", "Retry"), ("BACK", "Exit")], text_color=_t.muted)

    def on_key(self, ctx, key: str) -> str | None:
        if key == "OK":
            if self._state == _SCANNING:
                self._clear_tags()
            else:
                self._start_listening()
            return None

        if key == "UP":
            self._follow = False
            self._table.on_key("UP")
            return None

        if key == "DOWN":
            self._table.on_key("DOWN")
            with self._lock:
                last = max(0, len(self._tags) - 1)
            self._follow = self._table.scroll_offset >= last
            return None

        if key == "BACK":
            self._stop.set()
            self._state = _IDLE
            return "BACK"
        return None

    # ------------------------------------------------------------------ #
    # Continuous listening (on-device UI)                                 #
    # ------------------------------------------------------------------ #

    def _clear_tags(self) -> None:
        with self._lock:
            self._tags = []
            self._seen = set()
        self._table.scroll_offset = 0
        self._follow = True

    def _add_tag(self, tag: dict) -> None:
        with self._lock:
            if tag["uid"] in self._seen:
                return
            self._seen.add(tag["uid"])
            self._tags.append(tag)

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
        emit({"type": "result", "data": {"tags": self._tags, "error": self._error}})
