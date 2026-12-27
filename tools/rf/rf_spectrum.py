from __future__ import annotations
import threading
import time

from flint.core.context import FlintContext
from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.ui.key_hints import ACTION_BAR_H, render_action_bar, render_key_hints
from pixie.keys import KEY1, KEY2, KEY3
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from flint.ui.primitives import draw_alert
from pixie.widgets import FreqDial, ProgressBar, SignalMeter, SpectrumBars
from tools.rf.ism_frequencies import (
    BAND_PRESETS_MHZ,
    ISM_FREQUENCIES_MHZ,
    ISM_FREQUENCIES_HIGH_MHZ,
    describe_frequency,
)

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
    name     = N_("RF Spectrum")
    category = N_("RF")
    icon     = ""  # fa-chart-bar
    help_text = N_("""# RF Spectrum
A live picture of the radio bands using the CC1101 module.
Each bar is one frequency; the taller the bar, the stronger the signal there.
The orange bar is the strongest. Press your remote and watch it jump.
Use it to find an active channel before recording with RF Scan.
Switch between the 300-440 MHz band and the 779-928 MHz band with 6.

# Controls
OK      Lock onto the strongest frequency / unlock
5       Reset: restart the live sweep (4 = Lock/Unlock)
6       Switch band (only while sweeping)
ESC     Exit
""")

    def __init__(self) -> None:
        self._ctx: FlintContext | None = None
        self._running = False
        self._error: str | None = None
        self._thread: threading.Thread | None = None
        self._band = 0  # 0 = 300-440 MHz, 1 = 779-928 MHz
        self._rssi_by_freq: list[float | None] = [None] * len(ISM_FREQUENCIES_MHZ)
        self._peak_idx: int | None = None
        self._peak_rssi: float | None = None
        self._locked = False
        self._locked_freq: float | None = None
        self._locked_rssi: float | None = None
        self._probe_idx: int | None = None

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
        small = _default_font(_t.font_size_xs)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, tr("RF SPECTRUM"), title_color=_t.accent, bg_color=_t.status_bg)

        content_top    = _HEADER_H + _PAD_Y
        # ADR-0023: both branches below always draw the action bar; their
        # fixed-from-top layouts assumed the old, shorter bar and clipped
        # into the new one (found by rendering this screen, not a test).
        content_bottom = h - ACTION_BAR_H - 1
        body_w = w - _PAD_X * 2

        if self._error:
            tip = (tr("RF module not found (CC1101).") if "hardware" in self._error
                   else tr("Error: {error}").format(error=self._error[:30]))
            draw_alert(img, (_PAD_X, content_top + 4, _PAD_X + body_w, content_top + 22),
                       tip, draw=c, variant="error")
            render_key_hints(c, img, hints=[("ESC", tr("Exit"))], text_color=_t.muted)
            return

        if self._locked and self._locked_freq is not None:
            # No header badge here (AppShell's status bar would clip it to a
            # sliver, see other commits in this series) — FreqDial already
            # shows this exact frequency, big and centered, so there is
            # nothing to add rather than reposition.
            FreqDial(self._locked_freq, 10.0, list(BAND_PRESETS_MHZ)).render(
                c, img, (_PAD_X, content_top + 2, body_w, 52))
            SignalMeter(self._locked_rssi).render(
                c, img, (_PAD_X, content_top + 62, body_w, 24))
            c.text((_PAD_X, content_bottom - 28), tr("Locked on the strongest signal."), font=small, fill=_t.fg)
            c.text((_PAD_X, content_bottom - 15), tr("Press your remote: the bar should jump."),
                   font=small, fill=_t.muted)
            assert self._ctx is not None
            render_action_bar(c, img, [tr("Unlock"), tr("Reset")], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)   # keys 4, 5
            return

        # No header badge for the peak frequency (AppShell's status bar
        # would clip it to a sliver, see other commits in this series) —
        # the "Peak ... MHz" text below the bars already shows it.

        table = self._active_table()
        n = len(table)
        info_h = 28  # two text rows + a little breathing room
        bars_h = content_bottom - content_top - 2 - info_h
        SpectrumBars(
            values=list(self._rssi_by_freq),
            peak_idx=self._peak_idx,
            cursor_idx=self._probe_idx,
            x_labels=self._axis_labels(),
        ).render(c, img, (_PAD_X, content_top, body_w, bars_h))

        info_y = content_top + bars_h + 2
        if self._peak_idx is None or self._peak_rssi is None:
            ProgressBar(self._sweep_progress(n), color=_t.accent).render(
                c, img, (_PAD_X, info_y + 4, body_w, 8))
            band_range = "779-928 MHz" if self._band else "300-440 MHz"
            c.text((_PAD_X, info_y + 14), tr("Sweeping {band}...").format(band=band_range), font=small, fill=_t.muted)
        else:
            SignalMeter(self._peak_rssi).render(c, img, (_PAD_X, info_y, 150, 24))
            peak_freq = table[self._peak_idx]
            c.text((166, info_y), tr("Peak {freq:.3f} MHz").format(freq=peak_freq), font=small, fill=_t.fg)
            c.text((166, info_y + 12), describe_frequency(peak_freq), font=small, fill=_t.muted)
        assert self._ctx is not None
        band_label = "865-928" if self._band == 0 else "300-440"
        render_action_bar(c, img, [tr("Lock"), tr("Reset"), band_label], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)   # keys 4, 5, 6

    def _sweep_progress(self, n: int) -> float:
        done = sum(1 for v in self._rssi_by_freq if v is not None)
        return done / max(1, n)

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if key == "OK":
            if self._locked:
                self._unlock()
            else:
                self._lock()
            return None

        if key == KEY1:                 # slot 1 mirrors OK (Lock/Unlock) — ADR-0022
            key = "OK"
        if key == KEY2:
            self._unlock()
            self._reset_sweep()
            if not self._running:
                self._running = True
                self._thread = threading.Thread(target=self._worker, daemon=True)
                self._thread.start()
            return None
        if key == KEY3:
            if not self._locked:
                self._toggle_band()
            return None

        if key == "BACK":
            self._running = False
            return "BACK"
        return None

    # ------------------------------------------------------------------ #
    # Sweep / lock logic                                                   #
    # ------------------------------------------------------------------ #

    def _active_table(self) -> "tuple[float, ...]":
        return ISM_FREQUENCIES_HIGH_MHZ if self._band else ISM_FREQUENCIES_MHZ

    def _toggle_band(self) -> None:
        self._band = 1 - self._band
        self._reset_sweep()

    def _axis_labels(self) -> list[tuple[int, str]]:
        """Frequency labels under the bars: a few recognisable points for
        whichever band is currently active."""
        table = self._active_table()
        if self._band:
            marks = {868.350: "868", 915.000: "915"}
        else:
            marks = {300.0: "300", 315.0: "315", 433.92: "434", 440.175: "440"}
        return [(table.index(f), t) for f, t in marks.items() if f in table]

    def _reset_sweep(self) -> None:
        self._rssi_by_freq = [None] * len(self._active_table())
        self._peak_idx = None
        self._peak_rssi = None

    def _sweep_once(self) -> None:
        """One coarse pass across the curated ISM table."""
        if self._ctx is None:
            return
        table = self._active_table()
        rssi_by_freq = self._rssi_by_freq
        for i, freq in enumerate(table):
            if not self._running or self._locked:
                return
            self._probe_idx = i
            rssi = self._ctx.hal.rf_rssi_at(freq)
            # A band toggle (KEY3) during the probe replaces _rssi_by_freq and
            # resets the peak for the other band's table; this pass is stale,
            # so stop before writing old-table indices into the new state.
            if rssi_by_freq is not self._rssi_by_freq:
                return
            rssi_by_freq[i] = rssi
            if self._peak_rssi is None or rssi > self._peak_rssi:
                self._peak_idx = i
                self._peak_rssi = rssi

    def _lock(self) -> None:
        """Stop the live sweep and refine toward the current peak."""
        if self._ctx is None or self._peak_idx is None:
            return
        self._locked = True
        base_freq = self._active_table()[self._peak_idx]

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
