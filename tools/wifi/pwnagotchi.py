import threading
from typing import Any

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.display.theme import (
    VOID, BG_SECONDARY, STONE_700,
    TEXT_MUTED,
    CYAN_500, ERROR, INFO,
    load_font,
)
from flint.ui.key_hints import render_key_hints
from flint.ui.widgets import ScrollableTable

_HEADER_H = 18
_PAD_X = 4
_PAD_Y = 2

_COL_HEADERS = ["Name",  "Face",   "Pwnd", "RSSI"]
_COL_WIDTHS  = [80,      80,       48,     48]


@flint_tool
class PwnagotchiDetector:
    id = "pwnagotchi"
    name = "PWNAGOTCHI"
    category = "WiFi"
    icon = chr(0xF6E2)  # fa-ghost

    def __init__(self) -> None:
        self._running = False
        self._error: str | None = None
        self._peers: dict[str, dict] = {}
        self._stop_event = threading.Event()
        self._table: ScrollableTable | None = None
        self._ctx: Any = None

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._running = False
        self._error = None
        self._peers = {}
        self._stop_event = threading.Event()
        self._table = None
        self._start_scan()

    def deinit(self, ctx: Any) -> None:
        self._stop_event.set()
        self._running = False

    def on_key(self, ctx: Any, key: str) -> str | None:
        if key == "OK":
            if self._running:
                self._stop_event.set()
                self._running = False
            else:
                self._error = None
                self._stop_event = threading.Event()
                self._start_scan()
        elif key in ("UP", "DOWN"):
            if self._table:
                self._table.on_key(key)
        elif key == "BACK":
            self._stop_event.set()
            self._running = False
            return "BACK"
        return None

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        from flint.ui.theme import Theme
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm = load_font("sm")
        font_xs = load_font("xs")

        draw.rectangle([(0, 0), (w, h)], fill=VOID)

        # Header
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        draw.text((_PAD_X, 3), "PWNAGOTCHI", font=font_sm, fill=CYAN_500)
        status_color = INFO if self._running else TEXT_MUTED
        status_text = "LIVE" if self._running else "IDLE"
        draw.text((w - 30, 3), status_text, font=font_sm, fill=status_color)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)

        if self._error:
            draw.text((_PAD_X, _HEADER_H + 8), f"ERR: {self._error[:44]}", font=font_xs, fill=ERROR)
            render_key_hints(draw, img, [("OK", "Retry"), ("BACK", "Exit")])
            return

        content_top = _HEADER_H + _PAD_Y
        content_bottom = h - 14 - _PAD_Y

        if not self._peers:
            msg = "Scanning..." if self._running else "No peers found"
            draw.text((_PAD_X, content_top + 8), msg, font=font_xs, fill=TEXT_MUTED)
        else:
            rows = [
                [
                    p.get("name", "")[:10],
                    p.get("face", ""),
                    str(p.get("pwnd_tot", 0)),
                    str(p.get("rssi", 0)),
                ]
                for p in self._peers.values()
            ]
            if self._table is None:
                self._table = ScrollableTable(
                    columns=_COL_HEADERS,
                    col_widths=_COL_WIDTHS,
                    rows=rows,
                )
            else:
                self._table.rows = rows

            table_rect = (_PAD_X, content_top, w - _PAD_X, content_bottom - content_top)
            self._table.render(draw, img, table_rect)

        hint = [("OK", "Stop"), ("BACK", "Exit")] if self._running else [("OK", "Scan"), ("BACK", "Exit")]
        render_key_hints(draw, img, hint)

    def _start_scan(self) -> None:
        self._running = True
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self) -> None:
        ifaces = self._ctx.hal.sys_net_interfaces() or ["wlan0mon"]
        iface = ifaces[0]

        def on_peer(peer: dict) -> None:
            key = peer.get("bssid", "")
            self._peers[key] = peer

        try:
            self._ctx.hal.wifi_sniff_pwnagotchi(
                iface,
                on_peer,
                lambda: self._stop_event.is_set(),
            )
        except Exception as e:
            self._error = str(e)
        finally:
            self._running = False
