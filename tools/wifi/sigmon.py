import threading
import time
from collections import deque

from PIL import Image

from flint.core.context import FlintContext
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.display.theme import (
    load_font,
    VOID, BG_SECONDARY, STONE_700,
    TEXT_PRIMARY, TEXT_MUTED, TEXT_ACCENT,
    CYAN_500, WARNING, ERROR, SUCCESS,
)
from flint.ui.widgets import LineChart
from flint.ui.key_hints import render_key_hints, HINT_H

_HEADER_H = 18
_PAD_X = 4
_PAD_Y = 2
_MAX_SAMPLES = 60
_POLL_INTERVAL = 1.0


@flint_tool
class SigMon:
    id = "sigmon"
    name = "Signal Monitor"
    category = "WiFi"
    icon = chr(0xF012)  # fa-signal

    def __init__(self) -> None:
        self._samples: deque[float] = deque(maxlen=_MAX_SAMPLES)
        self._bssid: str = ""
        self._ssid: str = ""
        self._running = False
        self._error: str | None = None
        self._ctx: FlintContext | None = None
        self._thread: threading.Thread | None = None

    def init(self, ctx: FlintContext) -> None:
        self._ctx = ctx
        self._samples.clear()
        self._error = None
        self._running = True
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def _worker(self) -> None:
        if self._ctx is None:
            return
        # First pass: pick the strongest visible AP as the target
        try:
            aps = self._ctx.hal.wifi_scan()
            if not aps:
                self._error = "No networks found"
                self._running = False
                return
            target = max(aps, key=lambda a: a.get("rssi", -100))
            self._bssid = target.get("bssid", "")
            self._ssid = target.get("ssid", "?")
        except Exception as e:
            self._error = str(e)
            self._running = False
            return

        # Poll RSSI every second until deinit
        while self._running:
            try:
                aps = self._ctx.hal.wifi_scan()
                rssi = next(
                    (a["rssi"] for a in aps if a.get("bssid", "").lower() == self._bssid.lower()),
                    None,
                )
                if rssi is not None:
                    self._samples.append(float(rssi))
            except Exception:
                pass
            time.sleep(_POLL_INTERVAL)

    def deinit(self, ctx: FlintContext) -> None:
        self._running = False

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        w, h = img.width, img.height
        font_sm = load_font("sm")
        font_xs = load_font("xs")

        # Background
        draw.rectangle([(0, 0), (w, h)], fill=VOID)

        # Header
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        draw.text((_PAD_X, 3), "SIGNAL MONITOR", font=font_sm, fill=TEXT_PRIMARY)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)

        content_top = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y

        if self._error:
            draw.text((_PAD_X, content_top + 4), f"ERR: {self._error[:38]}", font=font_sm, fill=ERROR)
            render_key_hints(draw, img, hints=[("OK", "Retry"), ("BACK", "Exit")])
            return

        samples = list(self._samples)

        # Target info row
        ssid_label = self._ssid[:20] if self._ssid else "SCANNING..."
        bssid_label = self._bssid.upper() if self._bssid else ""
        draw.text((_PAD_X, content_top + 2), ssid_label, font=font_sm, fill=TEXT_ACCENT)
        draw.text((_PAD_X + 140, content_top + 2), bssid_label, font=font_xs, fill=TEXT_MUTED)

        # Current RSSI badge
        if samples:
            current = int(samples[-1])
            color = SUCCESS if current >= -60 else WARNING if current >= -75 else ERROR
            rssi_str = f"{current} dBm"
            draw.text((w - 56, content_top + 2), rssi_str, font=font_sm, fill=color)

        if not samples or len(samples) < 2:
            msg = "COLLECTING DATA..." if self._running else "NO DATA"
            draw.text((_PAD_X, content_top + 20), msg, font=font_sm, fill=TEXT_MUTED)
            render_key_hints(draw, img, hints=[("OK", "Restart"), ("BACK", "Exit")])
            return

        # LineChart occupies remaining content area
        chart_top = content_top + 16
        chart_h = content_bottom - chart_top - 2
        chart = LineChart(samples=samples, label="dBm", color=CYAN_500)
        chart.render(draw, img, (_PAD_X, chart_top, w - _PAD_X * 2, chart_h))

        render_key_hints(draw, img, hints=[("OK", "Restart"), ("BACK", "Exit")])

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if key == "OK":
            self._running = False
            if self._thread and self._thread.is_alive():
                self._thread.join(timeout=2.0)
            self._samples.clear()
            self._error = None
            self._running = True
            self._thread = threading.Thread(target=self._worker, daemon=True)
            self._thread.start()
        elif key == "BACK":
            self._running = False
            return "BACK"
        return None
