from __future__ import annotations
import threading
import time

from flint.core.context import FlintContext
from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import WARNING
from flint.ui.key_hints import HINT_H, render_key_hints
from flint.ui.primitives import draw_alert, draw_tool_header, draw_badge, HEADER_H
from flint.ui.theme import Theme
from pixie.widgets import ProgressBar, PulseTrain, RadarPulse
from tools.rf._visuals import anim_phase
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


def _format_eta(seconds: float) -> str:
    """Rough duration in the unit a person would say out loud."""
    if seconds < 90:
        return tr("~{n} sec").format(n=f"{seconds:.0f}")
    if seconds < 5400:
        return tr("~{n} min").format(n=f"{seconds / 60:.0f}")
    if seconds < 2 * 86400:
        return tr("~{n} hours").format(n=f"{seconds / 3600:.0f}")
    return tr("~{n} days").format(n=f"{seconds / 86400:.0f}")


@flint_tool
class RfBruteforceTool:
    id       = "rf_bruteforce"
    name     = N_("RF Bruteforce")
    category = N_("RF")
    icon     = ""  # fa-list-ol
    help_text = N_("""# RF Bruteforce
Tries every possible fixed code one after another, like pressing every
combination on a remote — for garage/gate systems you're authorized to test.
Each extra bit doubles the time: 12 bits takes minutes, 24 bits takes hours.
The bar shows how far along it is.

# Controls
LEFT/RIGHT  Adjust bit count
OK          Start
ESC         Stop / Exit
""")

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
        self._stop.set()                 # release any worker left from a previous visit
        self._stop = threading.Event()

    def deinit(self, ctx: FlintContext) -> None:
        self._stop.set()
        self._running = False

    def render(self, c, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height
        font_md = _default_font(_t.font_size_md)
        font_xs = _default_font(_t.font_size_xs)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, tr("RF BRUTEFORCE"), title_color=_t.accent, bg_color=_t.status_bg)

        top = _HEADER_H + _PAD_Y
        body_w = w - _PAD_X * 2
        total = 1 << self._bits

        # Drawn in the content area (y >= top), not the header: AppShell
        # paints the global status bar over y < theme.status_bar_h *after*
        # the tool renders (pixie/app_shell.py), so a badge inside
        # draw_tool_header's own HEADER_H strip is clipped to a sliver.
        # Every state's first row leaves the top-right corner free (the
        # "running" state's progress text ends well before the right edge),
        # so no extra vertical space needs to be reserved — draw=c is
        # required for correct scaling under the emulator's HiDPI scale
        # (flint/config.py, EMULATOR_SCALE=2).
        freq_label = f"{self._freq_mhz:.2f} MHz"
        badge_w = int(_default_font(_t.font_size_xs).getlength(freq_label)) + 8
        draw_badge(img, (w - badge_w - 4, top + 2, w - 4, top + 16), freq_label,
                   draw=c, variant="cyan")

        if self._error:
            # Stop short of the badge above instead of running under it.
            draw_alert(img, (_PAD_X, top + 4, w - badge_w - 10, top + 22),
                       tr("Error: {error}").format(error=self._error[:28]), draw=c, variant="error")
            render_key_hints(c, img, hints=[("OK", tr("Start")), ("ESC", tr("Back"))], text_color=_t.muted)
            return

        if self._running:
            # The PulseTrain strip is anchored to the bottom of the content
            # area (not a fixed offset from the top): HINT_H has grown twice
            # since this was tuned, and a fixed top+94 ended up under the
            # footer (found by rendering this screen, not a test).
            content_bottom = h - HINT_H - 1
            pulse_y = content_bottom - 24
            frac = self._current_code / total if total else 0.0
            RadarPulse(anim_phase(0.8), color=WARNING, bg=_t.bg, outward=True).render(
                c, img, (_PAD_X, top + 2, 56, 56))
            tx = _PAD_X + 68
            c.text((tx, top + 2), tr("Transmitting codes..."), font=font_md, fill=WARNING)
            c.text((tx, top + 22), f"0x{self._current_code:06X}", font=font_md, fill=_t.fg)
            c.text((tx, top + 40), tr("of 0x{code:06X}").format(code=total - 1), font=font_xs, fill=_t.muted)
            ProgressBar(frac, color=WARNING).render(c, img, (_PAD_X, top + 64, body_w, 10))
            c.text((_PAD_X, top + 78), tr("Progress: {pct}%").format(pct=int(frac * 100)), font=font_xs, fill=_t.muted)
            code_wave = [int(p) for p in encode_princeton(self._current_code, te=_DEFAULT_TE).split()]
            PulseTrain(code_wave[:50], color=_t.accent).render(c, img, (_PAD_X, pulse_y, body_w, 24))
            render_key_hints(c, img, hints=[("ESC", tr("Stop"))], text_color=_t.muted)
            return

        # Idle: show the size of the job before it starts.
        c.text((_PAD_X, top + 2), tr("Code length"), font=font_xs, fill=_t.muted)
        ProgressBar(self._bits / _BITS_MAX, color=_t.accent).render(
            c, img, (_PAD_X, top + 16, body_w, 10))
        c.text((_PAD_X, top + 30), tr("{n} bits").format(n=self._bits), font=font_md, fill=_t.fg)
        c.text((_PAD_X + 80, top + 33), tr("{n} codes").format(n=f"{total:,}"), font=font_xs, fill=_t.muted)
        eta_s = total * (_TX_DELAY_S + 0.02)
        draw_alert(img, (_PAD_X, top + 58, _PAD_X + body_w, top + 76),
                   tr("Takes {eta} on air").format(eta=_format_eta(eta_s)), draw=c,
                   variant="warning" if eta_s >= 3600 else "info")
        c.text((_PAD_X, top + 84), tr("Fewer bits = faster. 12 is a good start."), font=font_xs, fill=_t.muted)
        render_key_hints(c, img, hints=[
            ("◄ ►", tr("Bits")), ("OK", tr("Start")), ("ESC", tr("Exit")),
        ], text_color=_t.muted)

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if key in ("LEFT", "RIGHT") and not self._running:
            step = 1 if key == "RIGHT" else -1
            self._bits = min(_BITS_MAX, max(_BITS_MIN, self._bits + step))
            return None

        if key == "OK" and not self._running:
            self._error = None
            self._stop.set()                 # a stopped worker must never touch the new run
            self._stop = threading.Event()
            self._running = True
            self._current_code = 0
            threading.Thread(target=self._worker, args=(self._stop,), daemon=True).start()
            return None

        if key == "BACK":
            if self._running:                # stop the sweep, back to the code-length screen
                self._stop.set()
                self._running = False
                return None
            if self._error:
                self._error = None
                return None
            return "BACK"
        return None

    # ------------------------------------------------------------------ #
    # Worker thread                                                        #
    # ------------------------------------------------------------------ #

    def _worker(self, stop: threading.Event | None = None) -> None:
        if self._ctx is None:
            return
        stop = stop or self._stop
        try:
            total = 1 << self._bits
            for code in range(total):
                if stop.is_set():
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
                if stop.is_set():
                    return
                time.sleep(_TX_DELAY_S)
        except Exception as exc:
            if not stop.is_set():
                self._error = str(exc)[:50]
        finally:
            if self._stop is stop:       # not superseded by a newer run
                self._running = False
