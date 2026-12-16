from __future__ import annotations
from flint.core.i18n import N_, tr
import threading
import time
from collections import deque
from typing import Any, Callable


from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import INFO, WARNING, ERROR
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from flint.ui.monitor_source_gate import MonitorSourceGate
from pixie.screens.param_screen import ParamDef
from pixie.widgets import LineChart
from tools.wifi._iface import enter_monitor_mode, exit_monitor_mode, monitor_source_ready

_HEADER_H  = HEADER_H  # ADR-0020: tracks the draw_tool_header strip height
_PAD_X     = 4
_PAD_Y     = 2
_MAX_SAMPLES = 60
_CHANNELS    = list(range(1, 14))

_MODE_RATE  = "rate"
_MODE_SWEEP = "sweep"


@flint_tool
class PacketMonitor:
    id = "packet_monitor"
    name = N_('PACKET MONITOR')
    category = N_('WiFi')
    icon = chr(0xF201)  # fa-chart-line
    help_text = N_('Live capture and display of 802.11 packets in monitor mode.\n\n# Controls\nOK      Start / stop\n▲▼      Scroll\nESC     Exit\n')

    cli_params: list[ParamDef] = [
        ParamDef(key="iface", label=tr('Iface'), type="string", default="wlan0"),
        ParamDef(key="mode", label=tr('Mode'), type="enum", default=_MODE_RATE,
                 choices=[_MODE_RATE, _MODE_SWEEP]),
    ]

    def __init__(self) -> None:
        self._gate = MonitorSourceGate()
        self._running = False
        self._error: str | None = None
        self._iface: str = ""
        self._mode: str = _MODE_RATE
        self._rate_samples: deque[float] = deque(maxlen=_MAX_SAMPLES)
        self._channel_counts: dict[int, int] = {}
        self._current_channel: int = 0
        self._stop_event = threading.Event()
        self._ctx: Any = None
        self._chart = LineChart(samples=[], label=tr('pkt/s'), color=(0, 210, 211))

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if not monitor_source_ready(ctx):
            emit({"type": "line", "text": "monitor mode not available on this device"})
            return
        if self._running:
            emit({"type": "line", "text": "packet monitor is already running"})
            return

        self._ctx = ctx
        self._error = None
        self._rate_samples.clear()
        self._channel_counts = {}
        self._current_channel = 0
        self._mode = str(args.get("mode", _MODE_RATE))
        self._iface = str(args.get("iface", "wlan0"))
        self._stop_event = threading.Event()
        self._start_worker()
        emit({"type": "line", "text": f"packet monitor starting: iface={self._iface} "
                                       f"mode={self._mode}"})

        while self._running and not should_stop():
            time.sleep(0.5)

        self._stop_event.set()
        self._running = False
        if self._error:
            emit({"type": "line", "text": f"error: {self._error}"})
        emit({"type": "result", "data": {
            "mode": self._mode,
            "rate_samples": list(self._rate_samples),
            "channel_counts": dict(self._channel_counts),
        }})

    def init(self, ctx: Any) -> None:
        self._gate.check(ctx)
        self._ctx = ctx
        self._error = None
        self._rate_samples.clear()
        self._channel_counts = {}
        self._current_channel = 0
        self._stop_event = threading.Event()
        ifaces = ctx.hal.sys_net_interfaces() or []
        self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0] if ifaces else "wlan0")
        self._start_worker()

    def deinit(self, ctx: Any) -> None:
        self._stop_event.set()
        self._running = False
        self._ctx = None

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self._gate.blocked:
            return self._gate.on_key(ctx, key)
        if key == "OK":
            if self._running:
                self._stop_event.set()
                self._running = False
            else:
                self._error = None
                self._stop_event = threading.Event()
                self._start_worker()
        elif key in ("RIGHT",):
            self._mode = _MODE_SWEEP if self._mode == _MODE_RATE else _MODE_RATE
        elif key in ("LEFT",):
            self._mode = _MODE_RATE if self._mode == _MODE_SWEEP else _MODE_SWEEP
        elif key == "BACK":
            self._stop_event.set()
            self._running = False
            return "BACK"
        return None

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        if self._gate.blocked:
            self._gate.render(c, img, theme or Theme())
            return
        _t = theme or Theme()
        w, h = img.width, img.height

        font_sm = _default_font(_t.font_size_sm)
        font_xs = _default_font(_t.font_size_xs)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        mode_label = tr('RATE') if self._mode == _MODE_RATE else tr('SWEEP')
        draw_tool_header(c, img, tr('PACKET MONITOR · {mode_label}').format(mode_label=mode_label), title_color=_t.accent, bg_color=_t.status_bg)

        status_color = INFO if self._running else _t.muted
        status_text  = tr('LIVE') if self._running else tr('IDLE')
        c.text((w - 28, 3), status_text, font=font_sm, fill=status_color)

        content_top    = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y

        if self._error:
            c.text((_PAD_X, content_top + 6), tr('ERR: {value_0}').format(value_0=self._error[:44]), font=font_xs, fill=ERROR)
            render_key_hints(c, img, hints=[("OK", tr('Retry')), ("ESC", tr('Exit'))], text_color=_t.muted)
            return

        if self._mode == _MODE_RATE:
            self._render_rate(c, img, font_xs, content_top, content_bottom, w, _t)
        else:
            self._render_sweep(c, img, font_xs, content_top, content_bottom, w, _t)

        ok_label = tr('Stop') if self._running else tr('Start')
        render_key_hints(c, img, hints=[("OK", ok_label), ("←/→", tr('Mode')), ("ESC", tr('Exit'))], text_color=_t.muted)

    # ------------------------------------------------------------------

    def _render_rate(
        self,
        c: ScaledDraw,
        img,
        font_xs: Any,
        top: int,
        bottom: int,
        w: int,
        _t: Theme,
    ) -> None:
        samples = list(self._rate_samples)
        if not samples:
            msg = tr('Sniffing...') if self._running else tr('No data')
            c.text((_PAD_X, top + 8), msg, font=font_xs, fill=_t.muted)
            return

        self._chart.samples = [float(s) for s in samples]
        self._chart.color = _t.accent
        chart_rect = (_PAD_X, top + 2, w - _PAD_X * 2, bottom - top - 4)
        self._chart.render(c, img, chart_rect)

        ch_text = f"CH {self._current_channel}" if self._current_channel else "CH ?"
        c.text((_PAD_X, bottom - 10), ch_text, font=font_xs, fill=_t.muted)

    def _render_sweep(
        self,
        c: ScaledDraw,
        img,
        font_xs: Any,
        top: int,
        bottom: int,
        w: int,
        _t: Theme,
    ) -> None:
        counts = self._channel_counts
        if not counts:
            msg = tr('Sweeping...') if self._running else tr('No data')
            c.text((_PAD_X, top + 8), msg, font=font_xs, fill=_t.muted)
            return

        max_count = max(counts.values()) or 1
        bar_area_h = bottom - top - 14
        bar_area_w = w - _PAD_X * 2
        n = len(_CHANNELS)
        bar_w = max(1, bar_area_w // n - 2)
        label_y = bottom - 10

        for i, ch in enumerate(_CHANNELS):
            cnt = counts.get(ch, 0)
            bar_h = max(1, round(cnt / max_count * bar_area_h))
            x0 = _PAD_X + i * (bar_w + 2)
            x1 = x0 + bar_w
            y1 = bottom - 12
            y0 = y1 - bar_h
            color = WARNING if cnt == max(counts.values()) else _t.accent
            c.rectangle([(x0, y0), (x1, y1)], fill=color)
            c.text((x0, label_y), str(ch), font=font_xs, fill=_t.muted)

    # ------------------------------------------------------------------

    def _start_worker(self) -> None:
        self._running = True
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self) -> None:
        mon_iface = None
        try:
            if not self._iface:
                self._error = "No wlan interface"
                return
            mon_iface = enter_monitor_mode(self._ctx, self._iface)

            def _on_tick(channel: int, count: int) -> None:
                self._current_channel = channel
                if self._mode == _MODE_RATE:
                    self._rate_samples.append(count)
                else:
                    self._channel_counts[channel] = (
                        self._channel_counts.get(channel, 0) + count
                    )

            self._ctx.hal.wifi_sniff_packets(
                mon_iface,
                _on_tick,
                lambda: self._stop_event.is_set(),
            )
        except Exception as e:
            self._error = str(e)
        finally:
            self._running = False
            if mon_iface is not None:
                try:
                    exit_monitor_mode(self._ctx, mon_iface)
                except Exception:
                    pass
