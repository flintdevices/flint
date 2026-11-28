from __future__ import annotations
import threading
import time

from flint.core.context import FlintContext
from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import WARNING
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_alert, draw_tool_header, draw_badge, HEADER_H
from flint.ui.theme import Theme
from pixie.widgets import FreqDial, ProgressBar, PulseTrain, RadarPulse, StepTracker
from tools.rf._visuals import anim_phase, durations_of, protocol_label, signal_detail
from tools.rf.ism_frequencies import (
    DEFAULT_FREQ_MHZ, ISM_FREQUENCIES_MHZ, describe_frequency, next_preset,
)
from tools.rf.protocols import try_decode

_HEADER_H = HEADER_H
_PAD_X    = 4
_PAD_Y    = 4
_STEPS_H  = 30
_STEPS    = ["Tune", "Listen", "Replay"]

# Manual tuning step (50 kHz) — matches Bruce's rf_listen.cpp UP/DOWN step.
_TUNE_STEP_MHZ = 0.05
_FREQ_MIN_MHZ  = 300.0
_FREQ_MAX_MHZ  = 928.0

_RECEIVE_TIMEOUT_S = 10.0
_SENT_FLASH_S = 2.0


@flint_tool
class RfListenTool:
    id       = "rf_listen"
    name     = "RF Listen"
    category = "RF"
    icon     = ""  # fa-satellite-dish
    help_text = """# RF Listen
Records a wireless remote (garage door, car key, gate, sensor) so you can
send the same signal again. You pick the frequency; nothing is swept.

# How to use
1. Tune: most remotes use 433.92 MHz (UP/DOWN jumps between 315 / 433 / 868 / 915).
2. Listen: press OK, then press the remote's button close to the device.
3. Replay: press OK to transmit the captured signal.

# Controls
LEFT/RIGHT  Fine tune (50 kHz)
UP/DOWN     Jump to a common band
OK          Listen / Replay captured signal
TAB         Listen again
BACK        Exit
"""

    def __init__(self) -> None:
        self._ctx: FlintContext | None = None
        self._freq_mhz: float = DEFAULT_FREQ_MHZ
        self._listening: bool = False
        self._listen_started: float = 0.0
        self._sending: bool = False
        self._sent_at: float | None = None
        self._signal: dict | None = None
        self._error: str | None = None
        self._stop = threading.Event()

    # ------------------------------------------------------------------ #
    # Tool contract                                                        #
    # ------------------------------------------------------------------ #

    def init(self, ctx: FlintContext) -> None:
        self._ctx = ctx
        self._listening = False
        self._sending = False
        self._sent_at = None
        self._signal = None
        self._error = None
        self._stop.set()                 # release any worker left from a previous visit
        self._stop = threading.Event()

    def deinit(self, ctx: FlintContext) -> None:
        self._stop.set()
        self._listening = False

    # ------------------------------------------------------------------ #
    # Rendering                                                            #
    # ------------------------------------------------------------------ #

    def render(self, c, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, "RF LISTEN", title_color=_t.accent, bg_color=_t.status_bg)

        freq_label = f"{self._freq_mhz:.2f} MHz"
        badge_w = int(_default_font(_t.font_size_xs).getlength(freq_label)) + 8
        draw_badge(img, (w - badge_w - 4, 3, w - 4, HEADER_H - 3), freq_label, variant="cyan")

        top = _HEADER_H + _PAD_Y
        bottom = h - HINT_H - _PAD_Y
        body = (_PAD_X, top + _STEPS_H, w - 2 * _PAD_X, bottom - top - _STEPS_H)

        if self._error:
            StepTracker(_STEPS, 1).render(c, img, (_PAD_X, top, w - 2 * _PAD_X, _STEPS_H))
            self._render_error(c, img, _t, body)
            render_key_hints(c, img, hints=[("OK", "Retry"), ("BACK", "Back")], text_color=_t.muted)
            return

        if self._listening:
            StepTracker(_STEPS, 1).render(c, img, (_PAD_X, top, w - 2 * _PAD_X, _STEPS_H))
            self._render_listening(c, img, _t, body)
            render_key_hints(c, img, hints=[("BACK", "Stop")], text_color=_t.muted)
            return

        if self._signal is None:
            StepTracker(_STEPS, 0).render(c, img, (_PAD_X, top, w - 2 * _PAD_X, _STEPS_H))
            self._render_tune(c, img, _t, body)
            render_key_hints(c, img, hints=[
                ("LEFT/RIGHT", "Tune"), ("OK", "Listen"), ("BACK", "Exit"),
            ], text_color=_t.muted)
            return

        StepTracker(_STEPS, 3 if self._sent_recently() else 2).render(
            c, img, (_PAD_X, top, w - 2 * _PAD_X, _STEPS_H))
        self._render_captured(c, img, _t, body)
        render_key_hints(c, img, hints=[
            ("OK", "Replay"), ("TAB", "Re-listen"), ("BACK", "Back"),
        ], text_color=_t.muted)

    def _render_tune(self, c, img, _t, body) -> None:
        x, y, w, h = body
        FreqDial(self._freq_mhz, 20.0, list(ISM_FREQUENCIES_MHZ)).render(c, img, (x, y, w, 52))
        font = _default_font(_t.font_size_xs)
        note = describe_frequency(self._freq_mhz)
        c.text((x + (w - int(font.getlength(note))) // 2, y + 54), note, font=font, fill=_t.muted)
        draw_alert(img, (x, y + 74, x + w, y + 92),
                   "Press OK, then press your remote", draw=c, variant="info")

    def _render_listening(self, c, img, _t, body) -> None:
        x, y, w, h = body
        RadarPulse(anim_phase(), color=_t.accent, bg=_t.bg).render(c, img, (x, y, 64, 64))
        font = _default_font(_t.font_size_md)
        small = _default_font(_t.font_size_xs)
        tx = x + 76
        c.text((tx, y + 2), "Listening...", font=font, fill=WARNING)
        c.text((tx, y + 20), "Press your remote now,", font=small, fill=_t.fg)
        c.text((tx, y + 32), "close to the device.", font=small, fill=_t.fg)
        elapsed = time.monotonic() - self._listen_started
        left = max(0, int(_RECEIVE_TIMEOUT_S - elapsed + 0.999))
        ProgressBar(elapsed / _RECEIVE_TIMEOUT_S, color=WARNING).render(c, img, (tx, y + 50, w - 76, 8))
        c.text((tx, y + 60), f"{left}s left", font=small, fill=_t.muted)

    def _render_captured(self, c, img, _t, body) -> None:
        x, y, w, h = body
        sig = self._signal or {}
        PulseTrain(durations_of(sig), color=_t.accent).render(c, img, (x, y, w, 32))
        font = _default_font(_t.font_size_md)
        small = _default_font(_t.font_size_xs)
        c.text((x, y + 36), protocol_label(sig), font=font, fill=_t.fg)
        c.text((x, y + 52), signal_detail(sig), font=small, fill=_t.muted)
        if self._sending:
            draw_alert(img, (x, y + 70, x + w, y + 88), "Sending...", draw=c, variant="warning")
        elif self._sent_recently():
            draw_alert(img, (x, y + 70, x + w, y + 88), "Sent! Check your receiver.",
                       draw=c, variant="success")
        else:
            draw_alert(img, (x, y + 70, x + w, y + 88),
                       "Captured. OK sends it again.", draw=c, variant="success")

    def _render_error(self, c, img, _t, body) -> None:
        x, y, w, h = body
        tips = {
            "No signal": "Nothing heard. Move remote closer.",
            "No RF hardware detected": "RF module not found (CC1101).",
        }
        msg = tips.get(self._error or "", f"Error: {(self._error or '')[:34]}")
        draw_alert(img, (x, y, x + w, y + 18), msg[:36], draw=c, variant="error")
        small = _default_font(_t.font_size_xs)
        c.text((x, y + 26), "Tips: press the remote right next to", font=small, fill=_t.muted)
        c.text((x, y + 40), "the device; try 315 / 433.92 / 868 MHz", font=small, fill=_t.muted)
        c.text((x, y + 54), "(UP/DOWN); then OK to retry.", font=small, fill=_t.muted)

    def _sent_recently(self) -> bool:
        return self._sent_at is not None and time.monotonic() - self._sent_at < _SENT_FLASH_S

    # ------------------------------------------------------------------ #
    # Input                                                                #
    # ------------------------------------------------------------------ #

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        busy = self._listening or self._sending
        if key in ("LEFT", "RIGHT") and not busy:
            step = _TUNE_STEP_MHZ if key == "RIGHT" else -_TUNE_STEP_MHZ
            self._freq_mhz = round(
                min(_FREQ_MAX_MHZ, max(_FREQ_MIN_MHZ, self._freq_mhz + step)), 3
            )
            return None

        if key in ("UP", "DOWN") and not busy:
            self._freq_mhz = next_preset(self._freq_mhz, 1 if key == "UP" else -1)
            return None

        if key == "TAB" and not busy:
            self._signal = None
            self._error = None
            self._start_listen()
            return None

        if key == "OK" and not busy:
            if self._signal is not None:
                self._sending = True
                self._sent_at = None
                threading.Thread(
                    target=self._replay_worker,
                    args=(dict(self._signal), self._freq_mhz),
                    daemon=True,
                ).start()
            else:
                self._error = None
                self._start_listen()
            return None

        if key == "BACK":
            if self._listening:              # stop listening, back to the tune screen
                self._stop.set()
                self._listening = False
                return None
            if self._signal is not None or self._error:
                self._signal = None          # leave the capture / error, back to tune
                self._error = None
                return None
            self._stop.set()
            return "BACK"
        return None

    # ------------------------------------------------------------------ #
    # Worker threads                                                       #
    # ------------------------------------------------------------------ #

    def _start_listen(self) -> None:
        self._signal = None
        self._error = None
        self._stop.set()                     # a stopped worker must never touch the new run
        self._stop = threading.Event()
        self._listen_started = time.monotonic()
        self._listening = True
        threading.Thread(target=self._worker, args=(self._stop,), daemon=True).start()

    def _worker(self, stop: threading.Event | None = None) -> None:
        if self._ctx is None:
            return
        stop = stop or self._stop
        try:
            caps = self._ctx.hal.rf_capabilities()
            if not caps.get("has_cc1101") and not caps.get("has_sdr"):
                if not stop.is_set():
                    self._error = "No RF hardware detected"
                return

            signal = self._ctx.hal.rf_receive(self._freq_mhz, timeout_s=_RECEIVE_TIMEOUT_S)
            if stop.is_set():
                return
            if signal is None:
                self._error = "No signal"
                return
            self._signal = try_decode(signal)
        except Exception as exc:
            if not stop.is_set():
                self._error = str(exc)[:50]
        finally:
            if self._stop is stop:       # not superseded by a newer run
                self._listening = False

    def _replay_worker(self, signal: dict, freq_mhz: float) -> None:
        if self._ctx is None:
            self._sending = False
            return
        try:
            self._ctx.hal.rf_transmit(signal, freq_mhz)
            self._sent_at = time.monotonic()
        except Exception as exc:
            self._error = str(exc)[:50]
        finally:
            self._sending = False
