from __future__ import annotations
import threading
import time
from typing import Any, Callable

from flint.core.i18n import N_, tr
from flint.core.prefs import PrefsStore
from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import SUCCESS, WARNING
from flint.ui.key_hints import ACTION_BAR_H, render_action_bar, render_key_hints
from pixie.keys import KEY1, KEY2
from flint.ui.primitives import draw_tool_header, draw_badge, HEADER_H
from flint.ui.theme import Theme
from pixie.screens.param_screen import ParamDef
from flint.ui.primitives import draw_alert
from pixie.widgets import ProgressBar, PulseTrain, RadarPulse, StepTracker
from tools.rf._visuals import anim_phase, durations_of, protocol_label, signal_detail
from tools.rf.ism_frequencies import DEFAULT_FREQ_MHZ, find_active_frequency
from tools.rf.protocols import try_decode

_HEADER_H = HEADER_H
_PAD_X    = 4
_PAD_Y    = 4
_STEPS_H  = 30
_STEPS    = (N_("Sweep"), N_("Capture"), N_("Replay"))
_CAPTURE_TIMEOUT_S = 10.0
_SENT_FLASH_S = 2.0


@flint_tool
class RfScanTool:
    id       = "rf_scan"
    name     = N_("RF Scan")
    category = N_("RF")
    icon     = ""  # fa-broadcast-tower
    help_text = N_("""# RF Scan
Finds a wireless remote for you. The device checks the common 315 / 433 MHz
frequencies one by one, then records the first signal it hears.

# How to use
1. Sweep: press OK, then press your remote's button repeatedly.
2. Capture: when a frequency lights up, keep pressing until it is recorded.
3. Replay: press OK to send the captured signal again.

# Controls
OK      Scan / Replay captured signal
5       Re-scan (4 = Replay)
ESC     Exit
""")

    cli_params: list[ParamDef] = []

    def __init__(self) -> None:
        self._beep_enabled: bool = True
        self._scanning: bool = False
        self._signal: dict | None = None
        self._error: str | None = None
        self._stop = threading.Event()
        self._freq_mhz: float = DEFAULT_FREQ_MHZ
        self._stage: str = "sweep"          # "sweep" | "capture"
        self._probe: tuple[float, int, int] = (DEFAULT_FREQ_MHZ, 0, 1)
        self._capture_started: float = 0.0
        self._sending: bool = False
        self._sent_at: float | None = None

    # ------------------------------------------------------------------ #
    # Tool contract                                                        #
    # ------------------------------------------------------------------ #

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._beep_enabled = PrefsStore.beep_enabled()
        self._scanning = False
        self._signal = None
        self._error = None
        self._stop.set()                 # release any worker left from a previous visit
        self._stop = threading.Event()

    def deinit(self, ctx) -> None:
        self._stop.set()
        self._scanning = False

    def render(self, c, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, tr("RF SCAN & COPY"), title_color=_t.accent, bg_color=_t.status_bg)

        top = _HEADER_H + _PAD_Y
        # ADR-0023: only the final (action-bar) branch below reaches `body`'s
        # bottom edge; the earlier text-footer branches just get a little
        # extra slack, which is harmless.
        bottom = h - ACTION_BAR_H - 1

        # Drawn beside the step tracker, in the content area (y >= top), not
        # the header: AppShell paints the global status bar over
        # y < theme.status_bar_h *after* the tool renders
        # (pixie/app_shell.py), so a badge inside draw_tool_header's own
        # HEADER_H strip is clipped to a sliver. The step tracker is
        # narrowed to leave room instead of overlapping it (draw_badge
        # defaults to font_size_xs internally — measure with the same font
        # instead of a flat "6px per char" guess, ADR-0020; draw=c is
        # required for correct scaling under the emulator's HiDPI scale,
        # flint/config.py EMULATOR_SCALE=2).
        freq_label = f"{self._freq_mhz:.2f} MHz"
        badge_w = int(_default_font(_t.font_size_xs).getlength(freq_label)) + 8
        badge_y = top + (_STEPS_H - 14) // 2
        draw_badge(img, (w - badge_w - 4, badge_y, w - 4, badge_y + 14), freq_label,
                   draw=c, variant="cyan")

        steps_rect = (_PAD_X, top, w - 2 * _PAD_X - badge_w - 6, _STEPS_H)
        body = (_PAD_X, top + _STEPS_H, w - 2 * _PAD_X, bottom - top - _STEPS_H)

        if self._error:
            StepTracker([tr(s) for s in _STEPS], 0 if self._stage == "sweep" else 1).render(c, img, steps_rect)
            self._render_error(c, img, _t, body)
            render_key_hints(c, img, hints=[("OK", tr("Retry")), ("ESC", tr("Back"))], text_color=_t.muted)
            return

        if self._scanning:
            StepTracker([tr(s) for s in _STEPS], 0 if self._stage == "sweep" else 1).render(c, img, steps_rect)
            if self._stage == "sweep":
                self._render_sweep(c, img, _t, body)
            else:
                self._render_capture(c, img, _t, body)
            render_key_hints(c, img, hints=[("ESC", tr("Stop"))], text_color=_t.muted)
            return

        if self._signal is None:
            StepTracker([tr(s) for s in _STEPS], 0).render(c, img, steps_rect)
            draw_alert(img, (body[0], body[1] + 4, body[0] + body[2], body[1] + 22),
                       tr("Press OK, then use your remote"), draw=c, variant="info")
            small = _default_font(_t.font_size_xs)
            c.text((body[0], body[1] + 32), tr("Checks 315 / 433 MHz and records"), font=small, fill=_t.muted)
            c.text((body[0], body[1] + 46), tr("the first signal it hears."), font=small, fill=_t.muted)
            render_key_hints(c, img, hints=[("OK", tr("Scan")), ("ESC", tr("Exit"))], text_color=_t.muted)
            return

        StepTracker([tr(s) for s in _STEPS], 3 if self._sent_recently() else 2).render(c, img, steps_rect)
        self._render_captured(c, img, _t, body)
        render_action_bar(c, img, [tr("Replay"), tr("Rescan")], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)   # keys 4, 5

    def _render_sweep(self, c, img, _t, body) -> None:
        x, y, w, h = body
        freq, idx, total = self._probe
        RadarPulse(anim_phase(), color=_t.accent, bg=_t.bg).render(c, img, (x, y, 64, 64))
        font = _default_font(_t.font_size_md)
        small = _default_font(_t.font_size_xs)
        tx = x + 76
        c.text((tx, y + 2), tr("Sweeping..."), font=font, fill=WARNING)
        c.text((tx, y + 20), tr("Trying {freq:.3f} MHz").format(freq=freq), font=small, fill=_t.fg)
        c.text((tx, y + 32), tr("Keep pressing your remote."), font=small, fill=_t.fg)
        ProgressBar((idx + 1) / max(1, total), color=WARNING).render(c, img, (tx, y + 50, w - 76, 8))
        c.text((tx, y + 60), tr("{i} of {n} frequencies").format(i=idx + 1, n=total), font=small, fill=_t.muted)

    def _render_capture(self, c, img, _t, body) -> None:
        x, y, w, h = body
        RadarPulse(anim_phase(0.9), color=_t.accent, bg=_t.bg).render(c, img, (x, y, 64, 64))
        font = _default_font(_t.font_size_md)
        small = _default_font(_t.font_size_xs)
        tx = x + 76
        c.text((tx, y + 2), tr("Signal found!"), font=font, fill=SUCCESS)
        c.text((tx, y + 20), f"{self._freq_mhz:.3f} MHz", font=small, fill=_t.fg)
        c.text((tx, y + 32), tr("Press the remote again."), font=small, fill=_t.fg)
        elapsed = time.monotonic() - self._capture_started
        ProgressBar(elapsed / _CAPTURE_TIMEOUT_S, color=SUCCESS).render(c, img, (tx, y + 50, w - 76, 8))
        left = max(0, int(_CAPTURE_TIMEOUT_S - elapsed + 0.999))
        c.text((tx, y + 60), tr("{n}s left").format(n=left), font=small, fill=_t.muted)

    def _render_captured(self, c, img, _t, body) -> None:
        x, y, w, h = body
        sig = self._signal or {}
        PulseTrain(durations_of(sig), color=_t.accent).render(c, img, (x, y, w, 32))
        font = _default_font(_t.font_size_md)
        small = _default_font(_t.font_size_xs)
        c.text((x, y + 36), protocol_label(sig), font=font, fill=_t.fg)
        c.text((x, y + 52), signal_detail(sig), font=small, fill=_t.muted)
        # Anchored to the bottom of `body` (ADR-0023 grew ACTION_BAR_H, which
        # shrank body's available height) instead of a fixed offset from the
        # top, so the box never overlaps the action bar below it.
        box = (x, y + h - 18, x + w, y + h)
        if self._sending:
            draw_alert(img, box, tr("Sending..."), draw=c, variant="warning")
        elif self._sent_recently():
            draw_alert(img, box, tr("Sent! Check your receiver."), draw=c, variant="success")
        else:
            draw_alert(img, box, tr("Captured. OK sends it again."), draw=c, variant="success")

    def _render_error(self, c, img, _t, body) -> None:
        x, y, w, h = body
        tips = {
            "No signal found": tr("No remote heard on any frequency."),
            "Receive timeout": tr("Heard it, but could not record."),
            "No RF hardware detected": tr("RF module not found (CC1101)."),
        }
        msg = tips.get(self._error or "", tr("Error: {error}").format(error=(self._error or "")[:28]))
        draw_alert(img, (x, y, x + w, y + 18), msg[:36], draw=c, variant="error")
        small = _default_font(_t.font_size_xs)
        c.text((x, y + 26), tr("Tips: press the remote right next to"), font=small, fill=_t.muted)
        c.text((x, y + 40), tr("the device and keep it pressed, or"), font=small, fill=_t.muted)
        c.text((x, y + 54), tr("use RF Listen to pick a frequency."), font=small, fill=_t.muted)

    def _sent_recently(self) -> bool:
        return self._sent_at is not None and time.monotonic() - self._sent_at < _SENT_FLASH_S

    def on_key(self, ctx, key: str) -> str | None:
        busy = self._scanning or self._sending
        # Slots exist only on the captured screen (footer: Replay, Re-scan).
        captured = self._signal is not None and not self._error and not busy
        if key == KEY1 and captured:    # slot 1 mirrors OK (Replay) — ADR-0022
            key = "OK"
        if key == KEY2 and captured:
            self._begin_scan()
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
                self._begin_scan()
            return None

        if key == "BACK":
            if self._scanning:               # stop scanning, back to the start screen
                self._stop.set()
                self._scanning = False
                return None
            if self._signal is not None or self._error:
                self._signal = None          # leave the capture / error, back to start
                self._error = None
                return None
            self._stop.set()
            return "BACK"
        return None

    def _begin_scan(self) -> None:
        self._signal = None
        self._error = None
        self._stage = "sweep"
        self._probe = (self._freq_mhz, 0, 1)
        self._stop.set()                     # a stopped worker must never touch the new run
        self._stop = threading.Event()
        self._scanning = True
        threading.Thread(target=self._worker, args=(self._stop,), daemon=True).start()

    # ------------------------------------------------------------------ #
    # Worker threads                                                       #
    # ------------------------------------------------------------------ #

    def _on_probe(self, freq: float, idx: int, total: int) -> None:
        self._probe = (freq, idx, total)

    def _worker(self, stop: threading.Event | None = None) -> None:
        stop = stop or self._stop
        try:
            caps = self._ctx.hal.rf_capabilities()
            if not caps.get("has_cc1101") and not caps.get("has_sdr"):
                if not stop.is_set():
                    self._error = "No RF hardware detected"
                return

            # Step 1: sweep known ISM frequencies for an active one
            self._stage = "sweep"
            found = find_active_frequency(
                self._ctx.hal, self._freq_mhz, stop, on_probe=self._on_probe)
            if stop.is_set():
                return
            if found is None:
                self._error = "No signal found"
                return

            self._freq_mhz = found

            # Step 2: capture one signal at that frequency
            self._stage = "capture"
            self._capture_started = time.monotonic()
            signal = self._ctx.hal.rf_receive(self._freq_mhz, timeout_s=_CAPTURE_TIMEOUT_S)
            if stop.is_set():
                return
            if signal is None:
                self._error = "Receive timeout"
                return

            # hal.rf_receive() only ever returns RAW timings — decoding is
            # not a hardware primitive (RealRfHAL.receive never attempts
            # it). Run it through the tool-layer decoder here.
            self._signal = try_decode(signal)
            if self._beep_enabled:
                self._ctx.hal.sound_notify()
        except Exception as exc:
            if not stop.is_set():
                self._error = str(exc)[:50]
        finally:
            if self._stop is stop:       # not superseded by a newer run
                self._scanning = False

    def _replay_worker(self, signal: dict, freq_mhz: float) -> None:
        try:
            self._ctx.hal.rf_transmit(signal, freq_mhz)
            self._sent_at = time.monotonic()
        except Exception as exc:
            self._error = str(exc)[:50]
        finally:
            self._sending = False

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
        self._stop.set()
        self._stop = threading.Event()
        self._scanning = True
        emit({"type": "line", "text": f"scanning at {self._freq_mhz:.2f} MHz"})

        thread = threading.Thread(target=self._worker, args=(self._stop,), daemon=True)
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
