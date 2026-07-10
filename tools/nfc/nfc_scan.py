from __future__ import annotations
import threading
import time
from typing import Any, Callable

from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import (
    WARNING,
)
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from pixie.screens.param_screen import ParamDef
from pixie.widgets import ScrollableTable

_HEADER_H = HEADER_H
_PAD_X    = 4
_PAD_Y    = 4

_IDLE     = "idle"
_SCANNING = "scanning"
_RESULTS  = "results"


@flint_tool
class NfcScanTool:
    id       = "nfc_scan"
    name     = "NFC Scan"
    category = "NFC"
    icon     = None
    help_text = """\
Reads NFC tags (ISO 14443-A/B, FeliCa, MIFARE).

# Controls
OK / TAB   Start scan
BACK       Exit
"""

    cli_params: list[ParamDef] = []

    def __init__(self) -> None:
        self._state: str = _IDLE
        self._tags: list[dict] = []
        self._error: str | None = None
        self._stop = threading.Event()

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._state = _IDLE
        self._tags = []
        self._error = None
        self._stop.clear()

    def deinit(self, ctx) -> None:
        self._stop.set()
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

        if self._state == _SCANNING:
            c.text((_PAD_X, cy), "Scanning", font=font_base, fill=WARNING)
            render_key_hints(c, img, hints=[("BACK", "Stop")], text_color=_t.muted)
            return

        if self._state == _RESULTS and self._tags:
            rows = [
                [t["type"], t["uid"], str(t["sak"]) if t["sak"] is not None else "-"]
                for t in self._tags
            ]
            table = ScrollableTable(
                columns=["TYPE", "UID", "SAK"],
                col_widths=[50, 185, 35],
                rows=rows,
            )
            rect = (0, content_top, w, content_bottom)
            table.render(c, img, rect)
            render_key_hints(c, img, hints=[("OK", "Scan"), ("BACK", "Exit")], text_color=_t.muted)
            return

        if self._state == _RESULTS and not self._tags:
            c.text((_PAD_X, cy), "No Tags Found", font=font_base, fill=_t.muted)
            render_key_hints(c, img, hints=[("OK", "Scan"), ("BACK", "Exit")], text_color=_t.muted)
            return

        # IDLE
        render_key_hints(c, img, hints=[("TAB", "Scan"), ("BACK", "Exit")], text_color=_t.muted)

    def on_key(self, ctx, key: str) -> str | None:
        if key in ("OK", "TAB") and self._state != _SCANNING:
            self._tags = []
            self._error = None
            self._stop.clear()
            self._state = _SCANNING
            threading.Thread(target=self._worker, daemon=True).start()
            return None

        if key == "BACK":
            self._stop.set()
            self._state = _IDLE
            return "BACK"
        return None

    def _worker(self) -> None:
        try:
            caps = self._ctx.hal.nfc_capabilities()
            if not caps.get("has_nfc"):
                self._error = "No NFC hardware detected"
                self._state = _IDLE
                return

            tags = self._ctx.hal.nfc_scan(timeout_s=3.0)
            if not self._stop.is_set():
                self._tags = tags
                self._state = _RESULTS
        except Exception as exc:
            self._error = str(exc)[:50]
            self._state = _IDLE
        finally:
            if self._state == _SCANNING:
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
