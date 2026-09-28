from __future__ import annotations
import threading
import time
from typing import Any, Callable

from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import (
    WARNING, ERROR,
)
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, draw_badge, HEADER_H
from flint.ui.theme import Theme
from pixie.screens.param_screen import ParamDef
from pixie.widgets import StatsGrid, StatCard
from tools.rf.ism_frequencies import DEFAULT_FREQ_MHZ, find_active_frequency
from tools.rf.protocols import try_decode

_HEADER_H = HEADER_H
_PAD_X    = 4
_PAD_Y    = 4


@flint_tool
class RfScanTool:
    id       = "rf_scan"
    name     = "RF Scan"
    category = "RF"
    icon     = ""  # fa-broadcast-tower
    help_text = """# RF Scan
Scans the 433/315 MHz bands for RF signals using the CC1101 module.

# Controls
OK      Scan / Replay captured signal
TAB     Re-scan
BACK    Exit
"""

    cli_params: list[ParamDef] = []

    def __init__(self) -> None:
        self._scanning: bool = False
        self._signal: dict | None = None
        self._error: str | None = None
        self._stop = threading.Event()
        self._freq_mhz: float = DEFAULT_FREQ_MHZ

    # ------------------------------------------------------------------ #
    # Tool contract                                                        #
    # ------------------------------------------------------------------ #

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._scanning = False
        self._signal = None
        self._error = None
        self._stop.clear()

    def deinit(self, ctx) -> None:
        self._stop.set()
        self._scanning = False

    def render(self, c, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height

        font_base = _default_font(_t.font_size_md)

        # Background
        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        draw_tool_header(c, img, "RF SCAN & COPY", title_color=_t.accent, bg_color=_t.status_bg)
        freq_label = f"{self._freq_mhz:.2f} MHz"
        # draw_badge defaults to font_size_xs internally — measure with the
        # same font instead of a flat "6px per char" guess (ADR-0020).
        badge_w = int(_default_font(_t.font_size_xs).getlength(freq_label)) + 8
        draw_badge(img, (w - badge_w - 4, 3, w - 4, HEADER_H - 3), freq_label, variant="cyan")

        content_top    = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y
        cy = content_top + 6

        if self._error:
            c.text((_PAD_X, cy), f"ERR: {self._error[:38]}", font=font_base, fill=ERROR)
            render_key_hints(c, img, hints=[("OK", "Scan"), ("BACK", "Exit")], text_color=_t.muted)
            return

        if self._scanning:
            c.text((_PAD_X, cy), "Scanning...", font=font_base, fill=WARNING)
            render_key_hints(c, img, hints=[("BACK", "Stop")], text_color=_t.muted)
            return

        if self._signal is None:
            c.text((_PAD_X, cy), "Press OK to scan for a signal.", font=font_base, fill=_t.muted)
            render_key_hints(c, img, hints=[("OK", "Scan"), ("BACK", "Exit")], text_color=_t.muted)
            return

        # Signal captured — render stats grid
        sig = self._signal
        freq_mhz = sig["freq_hz"] / 1_000_000
        key_hex  = f"0x{sig['key']:X}" if sig["key"] else "RAW"
        proto    = sig["protocol"][:10]
        bits     = str(sig["bit_len"])

        grid = StatsGrid(cards=[
            StatCard("FREQ",  f"{freq_mhz:.3f}"),
            StatCard("PROTO", proto),
            StatCard("KEY",   key_hex),
            StatCard("BITS",  bits),
        ])
        # 4th element is a height, not content_bottom's absolute y.
        rect = (0, content_top, w, content_bottom - content_top)
        grid.render(c, img, rect)

        render_key_hints(c, img, hints=[
            ("OK",   "Replay"),
            ("TAB",  "Re-scan"),
            ("BACK", "Exit"),
        ], text_color=_t.muted)

    def on_key(self, ctx, key: str) -> str | None:
        if key == "TAB" and not self._scanning:
            self._signal = None
            self._error  = None
            self._stop.clear()
            self._scanning = True
            threading.Thread(target=self._worker, daemon=True).start()
            return None

        if key == "OK" and not self._scanning:
            if self._signal is not None:
                threading.Thread(
                    target=self._replay_worker,
                    args=(dict(self._signal), self._freq_mhz),
                    daemon=True,
                ).start()
            else:
                self._signal = None
                self._error  = None
                self._stop.clear()
                self._scanning = True
                threading.Thread(target=self._worker, daemon=True).start()
            return None

        if key == "BACK":
            self._stop.set()
            self._scanning = False
            return "BACK"
        return None

    # ------------------------------------------------------------------ #
    # Worker threads                                                       #
    # ------------------------------------------------------------------ #

    def _worker(self) -> None:
        try:
            caps = self._ctx.hal.rf_capabilities()
            if not caps.get("has_cc1101") and not caps.get("has_sdr"):
                self._error = "No RF hardware detected"
                return

            # Step 1: sweep known ISM frequencies for an active one
            found = find_active_frequency(self._ctx.hal, self._freq_mhz, self._stop)
            if self._stop.is_set():
                return
            if found is None:
                self._error = "No signal found"
                return

            self._freq_mhz = found

            # Step 2: capture one signal at that frequency
            signal = self._ctx.hal.rf_receive(self._freq_mhz, timeout_s=10.0)
            if self._stop.is_set():
                return
            if signal is None:
                self._error = "Receive timeout"
                return

            # hal.rf_receive() only ever returns RAW timings — decoding is
            # not a hardware primitive (RealRfHAL.receive never attempts
            # it). Run it through the tool-layer decoder here.
            self._signal = try_decode(signal)
        except Exception as exc:
            self._error = str(exc)[:50]
        finally:
            self._scanning = False

    def _replay_worker(self, signal: dict, freq_mhz: float) -> None:
        try:
            self._ctx.hal.rf_transmit(signal, freq_mhz)
        except Exception as exc:
            self._error = str(exc)[:50]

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
        if self._scanning:
            emit({"type": "line", "text": "rf scan is already running"})
            return

        self._ctx = ctx
        self._signal = None
        self._error = None
        self._stop.clear()
        self._scanning = True
        emit({"type": "line", "text": f"scanning at {self._freq_mhz:.2f} MHz"})

        thread = threading.Thread(target=self._worker, daemon=True)
        thread.start()

        while self._scanning and not should_stop():
            time.sleep(0.5)

        if self._scanning:
            self._stop.set()
        thread.join(timeout=1.0)
        self._scanning = False

        if self._error:
            emit({"type": "line", "text": f"error: {self._error}"})
        emit({"type": "result", "data": {"signal": self._signal, "error": self._error}})
