from __future__ import annotations
import threading
import time

from flint.core.context import FlintContext
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import WARNING, ERROR, SUCCESS
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, draw_badge, HEADER_H
from flint.ui.theme import Theme
from pixie.widgets import LineChart
from tools.rf.ism_frequencies import ISM_FREQUENCIES_MHZ

_HEADER_H = HEADER_H
_PAD_X    = 4
_PAD_Y    = 2

# Brief per-point dwell for the live coarse sweep — this is a continuous
# display, not a one-shot search, so it favors a responsive refresh rate
# over rf_scan.py's longer per-frequency budget.
_SWEEP_DWELL_S = 0.01

# Fine-lock refinement (mirrors Momentum's frequency_analyzer_worker fine
# stage): once locked, narrow in ±_FINE_HALF_SPAN_MHZ around the current
# peak in _FINE_STEP_MHZ steps. NOTE: unlike Momentum, flint's real CC1101
# HAL uses the same RX filter bandwidth for both passes (RealRfHAL._configure
# doesn't yet expose a narrower-filter preset) — this narrows the *search
# resolution* around the peak, not the receiver's selectivity. Still useful
# to pin down an exact frequency for a follow-up rf_scan/replay.
_FINE_STEP_MHZ = 0.02
_FINE_HALF_SPAN_MHZ = 0.15


@flint_tool
class RfSpectrumTool:
    id       = "rf_spectrum"
    name     = "RF Spectrum"
    category = "RF"
    icon     = ""  # fa-chart-bar
    help_text = """# RF Spectrum
Live RSSI across the 433/315 MHz ISM bands using the CC1101 module.
Use it to find an active channel before recording with RF Scan.

# Controls
OK      Lock onto the strongest frequency / unlock
TAB     Restart the live sweep
BACK    Exit
"""

    def __init__(self) -> None:
        self._ctx: FlintContext | None = None
        self._running = False
        self._error: str | None = None
        self._thread: threading.Thread | None = None
        self._rssi_by_freq: list[float | None] = [None] * len(ISM_FREQUENCIES_MHZ)
        self._peak_idx: int | None = None
        self._peak_rssi: float | None = None
        self._locked = False
        self._locked_freq: float | None = None
        self._locked_rssi: float | None = None

    # ------------------------------------------------------------------ #
    # Tool contract                                                        #
    # ------------------------------------------------------------------ #

    def init(self, ctx: FlintContext) -> None:
        self._ctx = ctx
        self._error = None
        self._reset_sweep()
        self._running = True
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def deinit(self, ctx: FlintContext) -> None:
        self._running = False

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm = _default_font(_t.font_size_sm)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, "RF SPECTRUM", title_color=_t.accent, bg_color=_t.status_bg)

        content_top    = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y

        if self._error:
            c.text((_PAD_X, content_top + 4), f"ERR: {self._error[:38]}", font=font_sm, fill=ERROR)
            render_key_hints(c, img, hints=[("BACK", "Exit")], text_color=_t.muted)
            return

        if self._locked and self._locked_freq is not None:
            label = f"{self._locked_freq:.3f} MHz"
            badge_w = int(_default_font(_t.font_size_xs).getlength(label)) + 8
            draw_badge(img, (w - badge_w - 4, 3, w - 4, HEADER_H - 3), label, variant="cyan")
            rssi = self._locked_rssi if self._locked_rssi is not None else float("nan")
            color = SUCCESS if rssi >= -60 else WARNING if rssi >= -80 else ERROR
            c.text((_PAD_X, content_top + 4), "LOCKED", font=font_sm, fill=_t.accent)
            c.text((_PAD_X, content_top + 20), f"{rssi:.0f} dBm", font=font_sm, fill=color)
            render_key_hints(c, img, hints=[
                ("OK", "Unlock"), ("TAB", "Restart"), ("BACK", "Exit"),
            ], text_color=_t.muted)
            return

        samples = [v if v is not None else -95.0 for v in self._rssi_by_freq]
        if self._peak_idx is not None:
            peak_label = f"{ISM_FREQUENCIES_MHZ[self._peak_idx]:.3f} MHz"
            badge_w = int(_default_font(_t.font_size_xs).getlength(peak_label)) + 8
            draw_badge(img, (w - badge_w - 4, 3, w - 4, HEADER_H - 3), peak_label, variant="cyan")

        chart_h = content_bottom - content_top - 2
        chart = LineChart(samples=samples, label="dBm", color=_t.accent)
        chart.render(c, img, (_PAD_X, content_top, w - _PAD_X * 2, chart_h))

        render_key_hints(c, img, hints=[
            ("OK", "Lock"), ("TAB", "Restart"), ("BACK", "Exit"),
        ], text_color=_t.muted)

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if key == "OK":
            if self._locked:
                self._unlock()
            else:
                self._lock()
            return None

        if key == "TAB":
            self._unlock()
            self._reset_sweep()
            if not self._running:
                self._running = True
                self._thread = threading.Thread(target=self._worker, daemon=True)
                self._thread.start()
            return None

        if key == "BACK":
            self._running = False
            return "BACK"
        return None

    # ------------------------------------------------------------------ #
    # Sweep / lock logic                                                   #
    # ------------------------------------------------------------------ #

    def _reset_sweep(self) -> None:
        self._rssi_by_freq = [None] * len(ISM_FREQUENCIES_MHZ)
        self._peak_idx = None
        self._peak_rssi = None

    def _sweep_once(self) -> None:
        """One coarse pass across the curated ISM table."""
        if self._ctx is None:
            return
        for i, freq in enumerate(ISM_FREQUENCIES_MHZ):
            if not self._running or self._locked:
                return
            rssi = self._ctx.hal.rf_rssi_at(freq)
            self._rssi_by_freq[i] = rssi
            if self._peak_rssi is None or rssi > self._peak_rssi:
                self._peak_idx = i
                self._peak_rssi = rssi

    def _lock(self) -> None:
        """Stop the live sweep and refine toward the current peak."""
        if self._ctx is None or self._peak_idx is None:
            return
        self._locked = True
        base_freq = ISM_FREQUENCIES_MHZ[self._peak_idx]

        steps = int(_FINE_HALF_SPAN_MHZ / _FINE_STEP_MHZ)
        best_freq = base_freq
        best_rssi = self._ctx.hal.rf_rssi_at(base_freq)
        for k in range(-steps, steps + 1):
            freq = base_freq + k * _FINE_STEP_MHZ
            rssi = self._ctx.hal.rf_rssi_at(freq)
            if rssi > best_rssi:
                best_rssi = rssi
                best_freq = freq

        self._locked_freq = best_freq
        self._locked_rssi = best_rssi

    def _unlock(self) -> None:
        self._locked = False
        self._locked_freq = None
        self._locked_rssi = None

    def _worker(self) -> None:
        try:
            caps = self._ctx.hal.rf_capabilities() if self._ctx else {}
            if not caps.get("has_cc1101") and not caps.get("has_sdr"):
                self._error = "No RF hardware detected"
                self._running = False
                return

            while self._running:
                if self._locked:
                    time.sleep(0.05)
                    continue
                self._sweep_once()
                time.sleep(_SWEEP_DWELL_S)
        except Exception as exc:
            self._error = str(exc)[:50]
            self._running = False
