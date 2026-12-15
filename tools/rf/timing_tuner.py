"""Timing Tuner: compares a captured signal's measured short/long pulse
widths against a known protocol's nominal timing definition (issue #279,
ProtoPirate port). A debugging aid for whoever is porting a sub-GHz
protocol, not an end-user attack tool, per the issue's own framing.

Ported from ProtoPirate's scenes/plugins/protopirate_timing_tuner_plugin.c
(``calculate_timing_stats``/``get_result_line``) and
``protocols/protocol_timings.{c,h}`` (the timing table itself,
``tools/rf/timing_tuner_data.py``). The Flipper original is a
*continuous*, incremental edge-feed capture with a ring buffer and a
"protocol decoder matched mid-stream" callback; flint's RfHAL only ever
exposes a single already-framed capture (``hal.rf_receive()`` -- one
closed frame of pulses after 30ms silence, see ``RealRfHAL.receive``), so
this port captures ONE frame, decodes it once with
``tools/rf/protocols.try_decode`` (the same dispatcher every other RF
tool in this registry uses), then runs the same statistics/analysis over
that one frame's pulses. Not a scope simplification -- a direct
consequence of the HAL shapes being different.
"""
from __future__ import annotations

import threading
import time
from typing import Any

from flint.core.i18n import N_, tr
from flint.core.prefs import PrefsStore
from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import SUCCESS, WARNING
from flint.ui.key_hints import ACTION_BAR_H, render_key_hints
from flint.ui.primitives import HEADER_H, draw_alert, draw_tool_header
from flint.ui.theme import Theme
from pixie.widgets import RadarPulse, StepTracker, draw_scrollbar
from tools.rf._visuals import anim_phase
from tools.rf.ism_frequencies import DEFAULT_FREQ_MHZ
from tools.rf.protocols import try_decode
from tools.rf.timing_tuner_data import ProtocolTiming, analyze_timing, get_protocol_timing

_HEADER_H = HEADER_H
_PAD_X = 4
_PAD_Y = 4
_STEPS_H = 22
_STEPS = (N_("Tune"), N_("Listen"), N_("Analyze"))
_CAPTURE_TIMEOUT_S = 10.0
_TUNE_STEP_MHZ = 0.05
_FREQ_MIN_MHZ = 300.0
_FREQ_MAX_MHZ = 928.0
_LINE_H = 11


def result_lines(matched_protocol: str | None, timing: ProtocolTiming | None, stats: dict) -> list[str]:
    """get_result_line, transliterated into a flat list (no scroll-index
    indirection needed in Python): one string per displayed line, "" for
    the blank spacer lines the original draws between sections."""
    lines: list[str] = []
    if timing is not None:
        lines += [
            tr("PROTOCOL DEFINITION:"),
            tr("  Short: {n} us").format(n=timing.te_short),
            tr("  Long: {n} us").format(n=timing.te_long),
            tr("  Tolerance: +/-{n} us").format(n=timing.te_delta),
            "",
        ]
    elif matched_protocol is not None:
        lines += [tr("NO TIMING DATA FOR: {protocol}").format(protocol=matched_protocol), ""]
    else:
        lines += [tr("NO PROTOCOL MATCHED"), ""]

    lines += [
        tr("RECEIVED SIGNAL:"),
        tr("  Short Avg: {n} us").format(n=stats['avg_short']),
        tr("  Short Min: {n} us").format(n=stats['min_short']),
        tr("  Short Max: {n} us").format(n=stats['max_short']),
        tr("  Short Samples: {n}").format(n=stats['short_count']),
        tr("  Long Avg: {n} us").format(n=stats['avg_long']),
        tr("  Long Min: {n} us").format(n=stats['min_long']),
        tr("  Long Max: {n} us").format(n=stats['max_long']),
        tr("  Long Samples: {n}").format(n=stats['long_count']),
        "",
        tr("  Short Jitter: {n} us").format(n=stats['short_jitter']),
        tr("  Long Jitter: {n} us").format(n=stats['long_jitter']),
        "",
    ]

    if timing is None:
        lines.append(tr("Add to protocol_timings table."))
        return lines

    short_diff, long_diff = stats["short_diff"], stats["long_diff"]
    short_ok, long_ok = stats["short_ok"], stats["long_ok"]
    short_exact, long_exact = stats["short_exact"], stats["long_exact"]

    lines.append(tr("ANALYSIS:"))
    lines.append(tr("  Short Diff: {n:+d} us").format(n=short_diff))
    lines.append(tr("  Long Diff: {n:+d} us").format(n=long_diff))
    lines.append("")
    lines.append(tr("CONCLUSION:"))
    if short_exact:
        lines.append(tr("  Short: EXCELLENT"))
    elif short_ok:
        lines.append(tr("  Short: OK ({n:+d})").format(n=short_diff))
    elif short_diff > 0:
        lines.append(tr("  Short: HIGH by {n}").format(n=short_diff))
    else:
        lines.append(tr("  Short: LOW by {n}").format(n=-short_diff))
    if long_exact:
        lines.append(tr("  Long: EXCELLENT"))
    elif long_ok:
        lines.append(tr("  Long: OK ({n:+d})").format(n=long_diff))
    elif long_diff > 0:
        lines.append(tr("  Long: HIGH by {n}").format(n=long_diff))
    else:
        lines.append(tr("  Long: LOW by {n}").format(n=-long_diff))
    lines.append("")

    if short_exact and long_exact:
        lines.append(tr("Timing matches fob! No changes needed."))
    elif short_ok and long_ok:
        lines.append(tr("Within tolerance. Consider fine-tuning."))
    elif not short_ok and not long_ok:
        lines += [tr("NEEDS ADJUSTMENT:"),
                   tr("te_short={n}").format(n=stats['avg_short']),
                   tr("te_long={n}").format(n=stats['avg_long'])]
    elif not short_ok:
        lines += [tr("NEEDS ADJUSTMENT:"), tr("Set te_short={n}").format(n=stats['avg_short'])]
    else:
        lines += [tr("NEEDS ADJUSTMENT:"), tr("Set te_long={n}").format(n=stats['avg_long'])]
    return lines


@flint_tool
class TimingTunerTool:
    id = "timing_tuner"
    name = N_("Timing Tuner")
    category = N_("RF")
    icon = ""  # fa-ruler
    help_text = N_("""# Timing Tuner
A debugging aid for porting sub-GHz protocols: captures one signal and
compares its measured short/long pulse widths against the matched
protocol's nominal timing definition.

# Controls
OK        Listen / retry
LEFT RIGHT Tune frequency
UP DOWN   Scroll results
ESC       Exit
""")

    def __init__(self) -> None:
        self._freq_mhz: float = DEFAULT_FREQ_MHZ
        self._listening = False
        self._error: str | None = None
        self._result: dict[str, Any] | None = None
        self._scroll = 0
        self._stop = threading.Event()
        self._listen_started = 0.0
        self._beep_enabled = True

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._beep_enabled = PrefsStore.beep_enabled()
        self._listening = False
        self._error = None
        self._result = None
        self._stop.set()
        self._stop = threading.Event()

    def deinit(self, ctx) -> None:
        self._stop.set()
        self._listening = False

    def render(self, c, img, theme=None) -> None:
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, tr("TIMING TUNER"), title_color=t.accent, bg_color=t.status_bg)

        top = _HEADER_H + _PAD_Y
        bottom = h - ACTION_BAR_H - 1
        steps_rect = (_PAD_X, top, w - 2 * _PAD_X, _STEPS_H)
        body = (_PAD_X, top + _STEPS_H, w - 2 * _PAD_X, bottom - top - _STEPS_H)

        if self._error:
            StepTracker([tr(s) for s in _STEPS], 1).render(c, img, steps_rect)
            draw_alert(img, (body[0], body[1], body[0] + body[2], body[1] + 18),
                       tr("Error: {error}").format(error=self._error[:32]), draw=c, variant="error")
            render_key_hints(c, img, hints=[("OK", tr("Retry")), ("ESC", tr("Back"))], text_color=t.muted)
            return

        if self._listening:
            StepTracker([tr(s) for s in _STEPS], 1).render(c, img, steps_rect)
            self._render_listening(c, img, t, body)
            render_key_hints(c, img, hints=[("ESC", tr("Stop"))], text_color=t.muted)
            return

        if self._result is None:
            StepTracker([tr(s) for s in _STEPS], 0).render(c, img, steps_rect)
            small = _default_font(t.font_size_xs)
            c.text((body[0], body[1] + 4), tr("Frequency: {freq:.2f} MHz").format(freq=self._freq_mhz), font=small, fill=t.fg)
            c.text((body[0], body[1] + 20), tr("Press OK, then key your remote."), font=small, fill=t.muted)
            render_key_hints(c, img, hints=[("OK", tr("Listen")), ("◀▶", tr("Tune")), ("ESC", tr("Back"))],
                              text_color=t.muted)
            return

        StepTracker([tr(s) for s in _STEPS], 2).render(c, img, steps_rect)
        self._render_results(c, img, t, body)
        render_key_hints(c, img, hints=[("OK", tr("Retry")), ("▲▼", tr("Scroll")), ("ESC", tr("Back"))],
                          text_color=t.muted)

    def _render_listening(self, c, img, t, body) -> None:
        x, y, w, h = body
        RadarPulse(anim_phase(), color=t.accent, bg=t.bg).render(c, img, (x, y, 56, 56))
        font = _default_font(t.font_size_md)
        small = _default_font(t.font_size_xs)
        tx = x + 64
        c.text((tx, y + 2), tr("Listening..."), font=font, fill=WARNING)
        c.text((tx, y + 20), f"{self._freq_mhz:.3f} MHz", font=small, fill=t.fg)
        elapsed = time.monotonic() - self._listen_started
        left = max(0, int(_CAPTURE_TIMEOUT_S - elapsed + 0.999))
        c.text((tx, y + 34), tr("{n}s left").format(n=left), font=small, fill=t.muted)

    def _render_results(self, c, img, t, body) -> None:
        x, y, w, h = body
        result = self._result or {}
        lines: list[str] = result.get("lines", [])
        header = result.get("matched_protocol") or tr("No protocol matched")
        small = _default_font(t.font_size_xs)
        c.text((x, y), header[:40], font=small, fill=SUCCESS if result.get("matched_protocol") else t.muted)

        list_y = y + _LINE_H + 2
        visible = max(1, (h - _LINE_H - 2) // _LINE_H)
        max_scroll = max(0, len(lines) - visible)
        self._scroll = max(0, min(self._scroll, max_scroll))
        for i in range(visible):
            idx = self._scroll + i
            if idx >= len(lines):
                break
            c.text((x, list_y + i * _LINE_H), lines[idx][:44], font=small, fill=t.fg)
        draw_scrollbar(c, x=x + w - 3, y_top=list_y, height=visible * _LINE_H,
                        total=len(lines), visible=visible, offset=self._scroll)

    def on_key(self, ctx, key: str) -> str | None:
        if key == "BACK":
            if self._listening:
                self._stop.set()
                self._listening = False
                return None
            if self._result is not None or self._error:
                self._result = None
                self._error = None
                self._scroll = 0
                return None
            self._stop.set()
            return "BACK"

        if self._listening:
            return None

        if key in ("LEFT", "RIGHT") and self._result is None and not self._error:
            step = _TUNE_STEP_MHZ if key == "RIGHT" else -_TUNE_STEP_MHZ
            self._freq_mhz = round(min(_FREQ_MAX_MHZ, max(_FREQ_MIN_MHZ, self._freq_mhz + step)), 3)
            return None

        if key in ("UP", "DOWN") and self._result is not None:
            self._scroll += -1 if key == "UP" else 1
            return None

        if key == "OK":
            self._begin_listen()
            return None
        return None

    def _begin_listen(self) -> None:
        self._result = None
        self._error = None
        self._scroll = 0
        self._stop.set()
        self._stop = threading.Event()
        self._listening = True
        self._listen_started = time.monotonic()
        threading.Thread(target=self._worker, args=(self._stop,), daemon=True).start()

    def _worker(self, stop: threading.Event) -> None:
        try:
            caps = self._ctx.hal.rf_capabilities()
            if not caps.get("has_cc1101") and not caps.get("has_sdr"):
                if not stop.is_set():
                    self._error = "No RF hardware detected"
                return

            signal = self._ctx.hal.rf_receive(self._freq_mhz, timeout_s=_CAPTURE_TIMEOUT_S)
            if stop.is_set():
                return
            if signal is None:
                self._error = "Receive timeout"
                return

            decoded = try_decode(signal)
            matched = decoded.get("protocol") if decoded.get("protocol") != "RAW" else None
            timing = get_protocol_timing(matched) if matched else None
            durations = [int(p) for p in str(signal.get("data", "")).split()]
            stats = analyze_timing(durations, timing)
            self._result = {
                "matched_protocol": matched,
                "lines": result_lines(matched, timing, stats),
            }
            if self._beep_enabled:
                self._ctx.hal.sound_notify()
        except Exception as exc:
            if not stop.is_set():
                self._error = str(exc)[:50]
        finally:
            if self._stop is stop:
                self._listening = False
