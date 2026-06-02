import threading
from PIL import Image

from flint.core.tool import flint_tool
from flint.display.theme import (
    VOID, BG_SECONDARY, STONE_700,
    TEXT_PRIMARY, TEXT_MUTED, WARNING,
    load_font,
)
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.widgets import ScrollableTable

_HEADER_H = 18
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

    def render(self, draw, img: Image.Image, theme=None) -> None:
        w, h = img.width, img.height
        font_sm   = load_font("sm")
        font_base = load_font("base")

        draw.rectangle([(0, 0), (w, h)], fill=VOID)

        # Header
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        draw.text((_PAD_X, 4), "NFC SCAN", font=font_sm, fill=TEXT_PRIMARY)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)

        content_top    = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y
        cy = content_top + 6

        if self._state == _SCANNING:
            draw.text((_PAD_X, cy), "Scanning", font=font_base, fill=WARNING)
            render_key_hints(draw, img, hints=[("BACK", "Stop")])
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
            table.render(draw, img, rect)
            render_key_hints(draw, img, hints=[("TAB", "Scan"), ("BACK", "Exit")])
            return

        if self._state == _RESULTS and not self._tags:
            draw.text((_PAD_X, cy), "No Tags Found", font=font_base, fill=TEXT_MUTED)
            render_key_hints(draw, img, hints=[("TAB", "Scan"), ("BACK", "Exit")])
            return

        # IDLE
        render_key_hints(draw, img, hints=[("TAB", "Scan"), ("BACK", "Exit")])

    def on_key(self, ctx, key: str) -> None:
        if key in ("KEY1", "TAB") and self._state != _SCANNING:
            self._tags = []
            self._error = None
            self._stop.clear()
            self._state = _SCANNING
            threading.Thread(target=self._worker, daemon=True).start()
            return

        if key == "BACK":
            self._stop.set()
            self._state = _IDLE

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
