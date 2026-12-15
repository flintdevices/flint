from __future__ import annotations
import threading

from flint.core.context import FlintContext
from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.ui.key_hints import render_key_hints
from flint.ui.primitives import draw_alert, draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from pixie.widgets import PulseTrain
from tools.rf.ism_frequencies import DEFAULT_FREQ_MHZ, describe_frequency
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
    name     = N_("RF Signal Gen")
    category = N_("RF")
    icon     = ""  # fa-key
    help_text = N_("""# RF Signal Gen
Build a remote-control code by hand and transmit it. The waveform on top is
exactly what will be sent. For testing decoders and access-control systems
you're authorized to test.

# Controls
TAB          Switch between KEY and FREQ
LEFT/RIGHT   Adjust the focused field
UP/DOWN      Adjust the focused field
OK           Send
ESC          Exit
""")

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
        font_xs = _default_font(_t.font_size_xs)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, tr("RF SIGNAL GEN"), title_color=_t.accent, bg_color=_t.status_bg)

        top = _HEADER_H + _PAD_Y
        body_w = w - _PAD_X * 2

        # What will go on the air: Princeton frame for the current key.
        durations = [int(p) for p in encode_princeton(self._key, te=_DEFAULT_TE).split()]
        c.text((_PAD_X, top - 2), tr("Signal preview (Princeton 24-bit)"), font=font_xs, fill=_t.muted)
        PulseTrain(durations[:50], color=_t.accent).render(c, img, (_PAD_X, top + 14, body_w, 28))

        row_y = top + 50
        for field, label, value in (
            ("key", tr("KEY"), f"0x{self._key:06X}"),
            ("freq", tr("FREQ"), f"{self._freq_mhz:.2f} MHz"),
        ):
            focused = self._focus == field
            if focused:
                c.rectangle([(_PAD_X, row_y - 1), (_PAD_X + 2, row_y + 14)], fill=_t.accent)
            c.text((_PAD_X + 8, row_y), f"{label}:", font=font_md, fill=_t.muted)
            c.text((_PAD_X + 56, row_y), value, font=font_md, fill=_t.accent if focused else _t.fg)
            if focused:
                hint = tr("◄ ► to change")
                c.text((w - _PAD_X - int(font_xs.getlength(hint)), row_y + 2), hint,
                       font=font_xs, fill=_t.muted)
            row_y += 18

        c.text((_PAD_X + 56, row_y - 2), describe_frequency(self._freq_mhz), font=font_xs, fill=_t.muted)

        box = (_PAD_X, row_y + 14, _PAD_X + body_w, row_y + 32)
        if self._error:
            draw_alert(img, box, tr("Error: {error}").format(error=self._error[:28]), draw=c, variant="error")
        elif self._sending:
            draw_alert(img, box, tr("Sending..."), draw=c, variant="warning")
        elif self._last_sent is not None:
            draw_alert(img, box, tr("Sent 0x{key:06X}").format(key=self._last_sent), draw=c, variant="success")

        render_key_hints(c, img, hints=[
            ("OK", tr("Send")), ("TAB", tr("Switch")), ("ESC", tr("Exit")),
        ], text_color=_t.muted)

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if key == "TAB":
            self._focus = "freq" if self._focus == "key" else "key"
            return None

        if key in ("LEFT", "RIGHT", "UP", "DOWN"):
            # UP/DOWN adjust the focused value the same way LEFT/RIGHT do;
            # this screen has no list to scroll, so they are not needed
            # for navigation.
            sign = 1 if key in ("RIGHT", "UP") else -1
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
