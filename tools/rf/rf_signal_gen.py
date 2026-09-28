from __future__ import annotations
import threading

from flint.core.context import FlintContext
from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import ERROR, SUCCESS
from flint.ui.key_hints import render_key_hints
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from tools.rf.ism_frequencies import DEFAULT_FREQ_MHZ
from tools.rf.protocols import encode_princeton

_HEADER_H = HEADER_H
_PAD_X    = 4
_PAD_Y    = 4

_KEY_MAX = (1 << 24) - 1
_TUNE_STEP_MHZ = 0.05
_FREQ_MIN_MHZ  = 300.0
_FREQ_MAX_MHZ  = 928.0
_DEFAULT_TE    = 350


@flint_tool
class RfSignalGenTool:
    id       = "rf_signal_gen"
    name     = "RF Signal Gen"
    category = "RF"
    icon     = ""  # fa-key
    help_text = """# RF Signal Gen
Manually construct and transmit a Princeton/EV1527 fixed-code signal —
for testing decoders and access-control systems you're authorized to test.

# Controls
TAB          Switch between KEY and FREQ
LEFT/RIGHT   Adjust the focused field
OK           Send
BACK         Exit
"""

    def __init__(self) -> None:
        self._ctx: FlintContext | None = None
        self._key: int = 0
        self._freq_mhz: float = DEFAULT_FREQ_MHZ
        self._focus: str = "key"  # "key" | "freq"
        self._sending: bool = False
        self._error: str | None = None
        self._last_sent: int | None = None

    # ------------------------------------------------------------------ #
    # Tool contract                                                        #
    # ------------------------------------------------------------------ #

    def init(self, ctx: FlintContext) -> None:
        self._ctx = ctx
        self._error = None
        self._sending = False

    def deinit(self, ctx: FlintContext) -> None:
        pass

    def render(self, c, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height
        font_md = _default_font(_t.font_size_md)
        font_sm = _default_font(_t.font_size_sm)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, "RF SIGNAL GEN", title_color=_t.accent, bg_color=_t.status_bg)

        content_top = _HEADER_H + _PAD_Y
        cy = content_top + 4

        c.text((_PAD_X, cy), "Princeton (EV1527), 24-bit", font=font_sm, fill=_t.muted)
        cy += 16

        key_color = _t.accent if self._focus == "key" else _t.fg
        c.text((_PAD_X, cy), f"KEY:  0x{self._key:06X}", font=font_md, fill=key_color)
        cy += 20

        freq_color = _t.accent if self._focus == "freq" else _t.fg
        c.text((_PAD_X, cy), f"FREQ: {self._freq_mhz:.2f} MHz", font=font_md, fill=freq_color)
        cy += 24

        if self._error:
            c.text((_PAD_X, cy), f"ERR: {self._error[:38]}", font=font_sm, fill=ERROR)
        elif self._last_sent is not None:
            c.text((_PAD_X, cy), f"Sent 0x{self._last_sent:06X}", font=font_sm, fill=SUCCESS)
        elif self._sending:
            c.text((_PAD_X, cy), "Sending...", font=font_sm, fill=_t.muted)

        render_key_hints(c, img, hints=[
            ("OK", "Send"), ("TAB", "Switch"), ("BACK", "Exit"),
        ], text_color=_t.muted)

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if key == "TAB":
            self._focus = "freq" if self._focus == "key" else "key"
            return None

        if key in ("LEFT", "RIGHT"):
            sign = 1 if key == "RIGHT" else -1
            if self._focus == "key":
                self._key = min(_KEY_MAX, max(0, self._key + sign))
            else:
                self._freq_mhz = round(
                    min(_FREQ_MAX_MHZ, max(_FREQ_MIN_MHZ, self._freq_mhz + sign * _TUNE_STEP_MHZ)), 3
                )
            return None

        if key == "OK" and not self._sending:
            self._error = None
            self._last_sent = None
            self._sending = True
            threading.Thread(
                target=self._send_worker, args=(self._key, self._freq_mhz), daemon=True,
            ).start()
            return None

        if key == "BACK":
            return "BACK"
        return None

    def _send_worker(self, key: int, freq_mhz: float) -> None:
        if self._ctx is None:
            return
        try:
            signal = {
                "freq_hz": int(freq_mhz * 1_000_000),
                "protocol": "Princeton (EV1527)",
                "preset": "1",
                "key": key,
                "bit_len": 24,
                "te": _DEFAULT_TE,
                "data": encode_princeton(key, te=_DEFAULT_TE),
                "manufacturer": "Unknown",
            }
            self._ctx.hal.rf_transmit(signal, freq_mhz)
            self._last_sent = key
        except Exception as exc:
            self._error = str(exc)[:50]
        finally:
            self._sending = False
