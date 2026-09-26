from __future__ import annotations
import threading
import time
from collections import deque
from typing import Any, Callable


from flint.core.context import FlintContext
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import WARNING, ERROR, SUCCESS
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from pixie.screens.param_screen import ParamDef
from pixie.widgets import LineChart

_HEADER_H = HEADER_H  # ADR-0020: tracks the draw_tool_header strip height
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
    help_text = """\
Wi-Fi signal monitor — tracks RSSI over time.

# Controls
OK      Start / stop
▲▼      Scroll
BACK    Exit
"""

    cli_params: list[ParamDef] = []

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

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if self._running:
            emit({"type": "line", "text": "signal monitor is already running"})
            return

        self._ctx = ctx
        self._samples.clear()
        self._error = None
        self._running = True
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()
        emit({"type": "line", "text": "signal monitor starting"})

        reported = 0
        while self._running and not should_stop():
            samples = list(self._samples)
            if len(samples) > reported:
                emit({"type": "line", "text": f"rssi: {samples[-1]} dBm (ssid={self._ssid or '?'})"})
                reported = len(samples)
            time.sleep(0.5)

        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

        error = self._error
        if error:
            emit({"type": "line", "text": f"error: {error}"})
        emit({"type": "result", "data": {
            "ssid": self._ssid,
            "bssid": self._bssid,
            "samples": list(self._samples),
        }})

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm = _default_font(_t.font_size_sm)
        font_xs = _default_font(_t.font_size_xs)

        # Background
        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        # Header
        draw_tool_header(c, img, "SIGNAL MONITOR", title_color=_t.accent, bg_color=_t.status_bg)

        content_top = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y

        if self._error:
            c.text((_PAD_X, content_top + 4), f"ERR: {self._error[:38]}", font=font_sm, fill=ERROR)
            render_key_hints(c, img, hints=[("OK", "Retry"), ("BACK", "Exit")], text_color=_t.muted)
            return

        samples = list(self._samples)

        # Target info row
        ssid_label = self._ssid[:20] if self._ssid else "SCANNING..."
        bssid_label = self._bssid.upper() if self._bssid else ""
        c.text((_PAD_X, content_top + 2), ssid_label, font=font_sm, fill=_t.accent)
        # A full BSSID ("AA:BB:CC:DD:EE:FF", 17 chars) at 12px (ADR-0020) no
        # longer fit between this fixed x and the RSSI badge on the right —
        # shift left instead of overlapping it, measuring the live font
        # rather than assuming a flat offset always has room.
        try:
            bssid_w = int(c.textlength(bssid_label, font=font_xs))
        except Exception:
            bssid_w = len(bssid_label) * 7
        bssid_x = min(_PAD_X + 140, (w - 56) - bssid_w - 8)
        c.text((bssid_x, content_top + 2), bssid_label, font=font_xs, fill=_t.muted)

        # Current RSSI badge
        if samples:
            current = int(samples[-1])
            color = SUCCESS if current >= -60 else WARNING if current >= -75 else ERROR
            rssi_str = f"{current} dBm"
            c.text((w - 56, content_top + 2), rssi_str, font=font_sm, fill=color)

        if not samples or len(samples) < 2:
            msg = "COLLECTING DATA..." if self._running else "NO DATA"
            c.text((_PAD_X, content_top + 20), msg, font=font_sm, fill=_t.muted)
            render_key_hints(c, img, hints=[("OK", "Restart"), ("BACK", "Exit")], text_color=_t.muted)
            return

        # LineChart occupies remaining content area
        chart_top = content_top + 16
        chart_h = content_bottom - chart_top - 2
        chart = LineChart(samples=samples, label="dBm", color=_t.accent)
        chart.render(c, img, (_PAD_X, chart_top, w - _PAD_X * 2, chart_h))

        render_key_hints(c, img, hints=[("OK", "Restart"), ("BACK", "Exit")], text_color=_t.muted)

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
