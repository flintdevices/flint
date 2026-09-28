from __future__ import annotations
import threading
import time

from flint.core.context import FlintContext
from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import WARNING, ERROR
from flint.ui.key_hints import render_key_hints
from flint.ui.primitives import draw_tool_header, draw_badge, HEADER_H
from flint.ui.theme import Theme
from tools.rf.ism_frequencies import DEFAULT_FREQ_MHZ
from tools.rf.protocols import encode_princeton

_HEADER_H = HEADER_H
_PAD_X    = 4
_PAD_Y    = 4

_BITS_MIN = 4
_BITS_MAX = 24
_DEFAULT_BITS = 12  # dip-switch-style fixed codes — exhaustive in minutes,
                     # unlike the full 24-bit space (16.7M codes)
_DEFAULT_TE = 350
_TX_DELAY_S = 0.05  # gap between transmissions


@flint_tool
class RfBruteforceTool:
    id       = "rf_bruteforce"
    name     = "RF Bruteforce"
    category = "RF"
    icon     = ""  # fa-list-ol
    help_text = """# RF Bruteforce
Systematically transmits every possible Princeton/EV1527 fixed code —
for testing fixed-code garage/gate systems you're authorized to test.
Full 24-bit spaces take hours; lower bit counts finish in minutes.

# Controls
LEFT/RIGHT  Adjust bit count
OK          Start
BACK        Stop / Exit
"""

    def __init__(self) -> None:
        self._ctx: FlintContext | None = None
        self._bits: int = _DEFAULT_BITS
        self._freq_mhz: float = DEFAULT_FREQ_MHZ
        self._running: bool = False
        self._current_code: int = 0
        self._error: str | None = None
        self._stop = threading.Event()

    # ------------------------------------------------------------------ #
    # Tool contract                                                        #
    # ------------------------------------------------------------------ #

    def init(self, ctx: FlintContext) -> None:
        self._ctx = ctx
        self._running = False
        self._error = None
        self._stop.clear()

    def deinit(self, ctx: FlintContext) -> None:
        self._stop.set()
        self._running = False

    def render(self, c, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height
        font_md = _default_font(_t.font_size_md)
        font_sm = _default_font(_t.font_size_sm)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, "RF BRUTEFORCE", title_color=_t.accent, bg_color=_t.status_bg)

        freq_label = f"{self._freq_mhz:.2f} MHz"
        badge_w = int(_default_font(_t.font_size_xs).getlength(freq_label)) + 8
        draw_badge(img, (w - badge_w - 4, 3, w - 4, HEADER_H - 3), freq_label, variant="cyan")

        content_top = _HEADER_H + _PAD_Y
        cy = content_top + 4

        total = 1 << self._bits
        c.text((_PAD_X, cy), f"BITS: {self._bits}  ({total:,} codes)", font=font_sm, fill=_t.muted)
        cy += 18

        if self._error:
            c.text((_PAD_X, cy), f"ERR: {self._error[:38]}", font=font_sm, fill=ERROR)
            render_key_hints(c, img, hints=[("OK", "Start"), ("BACK", "Exit")], text_color=_t.muted)
            return

        if self._running:
            pct = int(self._current_code / total * 100) if total else 0
            c.text((_PAD_X, cy), f"0x{self._current_code:06X} / 0x{total-1:06X}",
                    font=font_md, fill=WARNING)
            cy += 20
            c.text((_PAD_X, cy), f"{pct}%", font=font_sm, fill=_t.muted)
            render_key_hints(c, img, hints=[("BACK", "Stop")], text_color=_t.muted)
            return

        c.text((_PAD_X, cy), "Press OK to start.", font=font_sm, fill=_t.muted)
        render_key_hints(c, img, hints=[
            ("LEFT/RIGHT", "Bits"), ("OK", "Start"), ("BACK", "Exit"),
        ], text_color=_t.muted)

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if key in ("LEFT", "RIGHT") and not self._running:
            step = 1 if key == "RIGHT" else -1
            self._bits = min(_BITS_MAX, max(_BITS_MIN, self._bits + step))
            return None

        if key == "OK" and not self._running:
            self._error = None
            self._stop.clear()
            self._running = True
            self._current_code = 0
            threading.Thread(target=self._worker, daemon=True).start()
            return None

        if key == "BACK":
            self._stop.set()
            self._running = False
            return "BACK"
        return None

    # ------------------------------------------------------------------ #
    # Worker thread                                                        #
    # ------------------------------------------------------------------ #

    def _worker(self) -> None:
        if self._ctx is None:
            return
        try:
            total = 1 << self._bits
            for code in range(total):
                if self._stop.is_set():
                    return
                self._current_code = code
                signal = {
                    "freq_hz": int(self._freq_mhz * 1_000_000),
                    "protocol": "Princeton (EV1527)",
                    "preset": "1",
                    "key": code,
                    "bit_len": 24,
                    "te": _DEFAULT_TE,
                    "data": encode_princeton(code, te=_DEFAULT_TE),
                    "manufacturer": "Unknown",
                }
                self._ctx.hal.rf_transmit(signal, self._freq_mhz)
                if self._stop.is_set():
                    return
                time.sleep(_TX_DELAY_S)
        except Exception as exc:
            self._error = str(exc)[:50]
        finally:
            self._running = False
