"""Passive frame-rate sniffer over nexmon monitor mode on the onboard chip.

A consumer of nexmon, not its manager: this tool turns nexmon monitor mode
on for its own capture session and off when it stops — exactly like the
USB-dongle tools (tools/wifi/packet_monitor.py) turn their own monitor mode
on/off around a capture session. Firmware Activate/Restore is a separate
concern owned by the Settings hub's Firmware view
(tools/wifi/_firmware_view.py); this tool gates on NexmonGate and
points the user there if the patched firmware isn't active yet.

No radiotap, no injection — a frame-rate counter, not a packet decoder.
Porting the existing 14 dongle-based monitor tools to optionally use the
onboard chip instead is tracked as backlog (see ADR-0033).
"""
from __future__ import annotations
from flint.core.i18n import N_, tr

import threading
from collections import deque
from typing import Any

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import ERROR, SUCCESS
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.nexmon_unavailable import NexmonGate
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from pixie.widgets import LineChart

_PAD_X = 4
_PAD_Y = 2
_MAX_SAMPLES = 60


@flint_tool
class NexmonMonitorTool:
    id = "nexmon_monitor"
    name = N_('NEXMON SNIFFER')
    category = N_('WiFi')
    icon = chr(0xF201)  # fa-chart-line
    help_text = N_('Live frame-rate counter over nexmon monitor mode on the onboard\nWiFi chip (CardputerZero only). No radiotap, no injection — this\ncounts frames, it does not decode them.\n\nRequires nexmon firmware active first (Wi-Fi > Settings > Firmware).\n\n# Controls\nOK      Start / stop\nESC     Exit (stops monitor mode)\n')

    def __init__(self) -> None:
        self._ctx: Any = None
        self._gate = NexmonGate()
        self._running = False
        self._error: str | None = None
        self._rate_samples: deque[float] = deque(maxlen=_MAX_SAMPLES)
        self._stop_event = threading.Event()
        self._chart = LineChart(samples=[], label=tr('fps'))

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._gate.check(ctx)
        self._running = False
        self._error = None
        self._rate_samples.clear()
        self._stop_event = threading.Event()

    def deinit(self, ctx: Any) -> None:
        self._stop_event.set()
        self._running = False
        self._ctx = None

    # ------------------------------------------------------------------
    # Input
    # ------------------------------------------------------------------

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self._gate.blocked:
            return self._gate.on_key(ctx, key)
        if key == "OK":
            if self._running:
                self._stop_event.set()
                self._running = False
            else:
                self._error = None
                self._rate_samples.clear()
                self._stop_event = threading.Event()
                self._start_worker(ctx)
        elif key == "BACK":
            self._stop_event.set()
            self._running = False
            return "BACK"
        return None

    # ------------------------------------------------------------------
    # Worker
    # ------------------------------------------------------------------

    def _start_worker(self, ctx: Any) -> None:
        self._running = True
        threading.Thread(target=self._worker, args=(ctx,), daemon=True).start()

    def _worker(self, ctx: Any) -> None:
        swapped_on = False
        try:
            ctx.hal.wifi_nexmon_swap(True)
            swapped_on = True

            def _on_tick(_channel: int, count: int) -> None:
                self._rate_samples.append(count)

            ctx.hal.wifi_sniff_packets("wlan0", _on_tick, lambda: self._stop_event.is_set())
        except Exception as e:
            self._error = str(e)
        finally:
            self._running = False
            if swapped_on:
                try:
                    ctx.hal.wifi_nexmon_swap(False)
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # Render
    # ------------------------------------------------------------------

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        if self._gate.blocked:
            self._gate.render(c, img, theme or Theme())
            return
        _t = theme or Theme()
        w, h = img.width, img.height
        font_xs = _default_font(_t.font_size_xs)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, tr('NEXMON SNIFFER'), title_color=_t.accent, bg_color=_t.status_bg)

        content_top = HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y

        if self._error:
            c.text((_PAD_X, content_top + 6), tr('ERR: {value_0}').format(value_0=self._error[:44]), font=font_xs, fill=ERROR)
            render_key_hints(c, img, hints=[("OK", tr('Retry')), ("ESC", tr('Exit'))], text_color=_t.muted)
            return

        samples = list(self._rate_samples)
        if self._running:
            c.text((_PAD_X, content_top), tr('MONITOR ON · wlan0'), fill=SUCCESS, font=font_xs)
            if not samples:
                c.text((_PAD_X, content_top + 14), tr('Listening...'), fill=_t.muted, font=font_xs)
            else:
                self._chart.samples = [float(s) for s in samples]
                self._chart.color = _t.accent
                chart_rect = (_PAD_X, content_top + 12, w - _PAD_X * 2, content_bottom - content_top - 14)
                self._chart.render(c, img, chart_rect)
        else:
            c.text((_PAD_X, content_top + 6), tr('Press OK to start sniffing'), fill=_t.muted, font=font_xs)

        ok_label = tr('Stop') if self._running else tr('Start')
        render_key_hints(c, img, hints=[("OK", ok_label), ("ESC", tr('Exit'))], text_color=_t.muted)
