from __future__ import annotations
import threading

from flint.core.context import FlintContext
from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import WARNING, ERROR
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, draw_badge, HEADER_H
from flint.ui.theme import Theme
from pixie.widgets import StatsGrid, StatCard
from tools.rf.ism_frequencies import DEFAULT_FREQ_MHZ
from tools.rf.protocols import try_decode

_HEADER_H = HEADER_H
_PAD_X    = 4
_PAD_Y    = 4

# Manual tuning step (50 kHz) — matches Bruce's rf_listen.cpp UP/DOWN step.
_TUNE_STEP_MHZ = 0.05
_FREQ_MIN_MHZ  = 300.0
_FREQ_MAX_MHZ  = 928.0

_RECEIVE_TIMEOUT_S = 10.0


@flint_tool
class RfListenTool:
    id       = "rf_listen"
    name     = "RF Listen"
    category = "RF"
    icon     = ""  # fa-satellite-dish
    help_text = """# RF Listen
Passive listening on a manually tuned SubGHz frequency using the CC1101
module. Unlike RF Scan, this never sweeps — you pick the frequency.

# Controls
LEFT/RIGHT  Tune frequency
OK          Listen / Replay captured signal
TAB         Re-listen
BACK        Exit
"""

    def __init__(self) -> None:
        self._ctx: FlintContext | None = None
        self._freq_mhz: float = DEFAULT_FREQ_MHZ
        self._listening: bool = False
        self._signal: dict | None = None
        self._error: str | None = None
        self._stop = threading.Event()

    # ------------------------------------------------------------------ #
    # Tool contract                                                        #
    # ------------------------------------------------------------------ #

    def init(self, ctx: FlintContext) -> None:
        self._ctx = ctx
        self._listening = False
        self._signal = None
        self._error = None
        self._stop.clear()

    def deinit(self, ctx: FlintContext) -> None:
        self._stop.set()
        self._listening = False

    def render(self, c, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height
        font_base = _default_font(_t.font_size_md)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, "RF LISTEN", title_color=_t.accent, bg_color=_t.status_bg)

        freq_label = f"{self._freq_mhz:.2f} MHz"
        badge_w = int(_default_font(_t.font_size_xs).getlength(freq_label)) + 8
        draw_badge(img, (w - badge_w - 4, 3, w - 4, HEADER_H - 3), freq_label, variant="cyan")

        content_top    = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y
        cy = content_top + 6

        if self._error:
            c.text((_PAD_X, cy), f"ERR: {self._error[:38]}", font=font_base, fill=ERROR)
            render_key_hints(c, img, hints=[("OK", "Listen"), ("BACK", "Exit")], text_color=_t.muted)
            return

        if self._listening:
            c.text((_PAD_X, cy), "Listening...", font=font_base, fill=WARNING)
            render_key_hints(c, img, hints=[("BACK", "Stop")], text_color=_t.muted)
            return

        if self._signal is None:
            c.text((_PAD_X, cy), "LEFT/RIGHT to tune, OK to listen.", font=font_base, fill=_t.muted)
            render_key_hints(c, img, hints=[
                ("LEFT/RIGHT", "Tune"), ("OK", "Listen"), ("BACK", "Exit"),
            ], text_color=_t.muted)
            return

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
        rect = (0, content_top, w, content_bottom - content_top)
        grid.render(c, img, rect)

        render_key_hints(c, img, hints=[
            ("OK", "Replay"), ("TAB", "Re-listen"), ("BACK", "Exit"),
        ], text_color=_t.muted)

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if key in ("LEFT", "RIGHT") and not self._listening:
            step = _TUNE_STEP_MHZ if key == "RIGHT" else -_TUNE_STEP_MHZ
            self._freq_mhz = round(
                min(_FREQ_MAX_MHZ, max(_FREQ_MIN_MHZ, self._freq_mhz + step)), 3
            )
            return None

        if key == "TAB" and not self._listening:
            self._signal = None
            self._error = None
            self._start_listen()
            return None

        if key == "OK" and not self._listening:
            if self._signal is not None:
                threading.Thread(
                    target=self._replay_worker,
                    args=(dict(self._signal), self._freq_mhz),
                    daemon=True,
                ).start()
            else:
                self._start_listen()
            return None

        if key == "BACK":
            self._stop.set()
            self._listening = False
            return "BACK"
        return None

    # ------------------------------------------------------------------ #
    # Worker threads                                                       #
    # ------------------------------------------------------------------ #

    def _start_listen(self) -> None:
        self._signal = None
        self._error = None
        self._stop.clear()
        self._listening = True
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self) -> None:
        if self._ctx is None:
            return
        try:
            caps = self._ctx.hal.rf_capabilities()
            if not caps.get("has_cc1101") and not caps.get("has_sdr"):
                self._error = "No RF hardware detected"
                return

            signal = self._ctx.hal.rf_receive(self._freq_mhz, timeout_s=_RECEIVE_TIMEOUT_S)
            if self._stop.is_set():
                return
            if signal is None:
                self._error = "No signal"
                return
            self._signal = try_decode(signal)
        except Exception as exc:
            self._error = str(exc)[:50]
        finally:
            self._listening = False

    def _replay_worker(self, signal: dict, freq_mhz: float) -> None:
        if self._ctx is None:
            return
        try:
            self._ctx.hal.rf_transmit(signal, freq_mhz)
        except Exception as exc:
            self._error = str(exc)[:50]
