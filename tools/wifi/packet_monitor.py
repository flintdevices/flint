import threading
from collections import deque
from typing import Any

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.display.theme import (
    VOID, BG_SECONDARY, STONE_700,
    CYAN_500, INFO, WARNING, ERROR, TEXT_MUTED,
    load_font,
)
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.widgets import LineChart

_HEADER_H  = 18
_PAD_X     = 4
_PAD_Y     = 2
_MAX_SAMPLES = 60
_CHANNELS    = list(range(1, 14))

_MODE_RATE  = "rate"
_MODE_SWEEP = "sweep"


@flint_tool
class PacketMonitor:
    id = "packet_monitor"
    name = "PACKET MONITOR"
    category = "WiFi"
    icon = chr(0xF201)  # fa-chart-line

    def __init__(self) -> None:
        self._running = False
        self._error: str | None = None
        self._mode: str = _MODE_RATE
        self._rate_samples: deque[float] = deque(maxlen=_MAX_SAMPLES)
        self._channel_counts: dict[int, int] = {}
        self._current_channel: int = 0
        self._stop_event = threading.Event()
        self._ctx: Any = None
        self._chart = LineChart(samples=[], label="pkt/s", color=CYAN_500)

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._error = None
        self._rate_samples.clear()
        self._channel_counts = {}
        self._current_channel = 0
        self._stop_event = threading.Event()
        self._start_worker()

    def deinit(self, ctx: Any) -> None:
        self._stop_event.set()
        self._running = False

    def on_key(self, ctx: Any, key: str) -> str | None:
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

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        from flint.ui.theme import Theme
        _ = theme or Theme()
        w, h = img.width, img.height

        font_sm = load_font("sm")
        font_xs = load_font("xs")

        draw.rectangle([(0, 0), (w, h)], fill=VOID)

        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        mode_label = "RATE" if self._mode == _MODE_RATE else "SWEEP"
        draw.text((_PAD_X, 3), f"PACKET MONITOR · {mode_label}", font=font_sm, fill=CYAN_500)
        status_color = INFO if self._running else TEXT_MUTED
        status_text  = "LIVE" if self._running else "IDLE"
        draw.text((w - 28, 3), status_text, font=font_sm, fill=status_color)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)

        content_top    = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y

        if self._error:
            draw.text((_PAD_X, content_top + 6), f"ERR: {self._error[:44]}", font=font_xs, fill=ERROR)
            render_key_hints(draw, img, hints=[("OK", "Retry"), ("BACK", "Exit")])
            return

        if self._mode == _MODE_RATE:
            self._render_rate(draw, img, font_xs, content_top, content_bottom, w)
        else:
            self._render_sweep(draw, img, font_xs, content_top, content_bottom, w)

        ok_label = "Stop" if self._running else "Start"
        render_key_hints(draw, img, hints=[("OK", ok_label), ("←/→", "Mode"), ("BACK", "Exit")])

    # ------------------------------------------------------------------

    def _render_rate(
        self,
        draw: ScaledDraw,
        img: Image.Image,
        font_xs: Any,
        top: int,
        bottom: int,
        w: int,
    ) -> None:
        samples = list(self._rate_samples)
        if not samples:
            msg = "Sniffing..." if self._running else "No data"
            draw.text((_PAD_X, top + 8), msg, font=font_xs, fill=TEXT_MUTED)
            return

        self._chart.samples = [float(s) for s in samples]
        chart_rect = (_PAD_X, top + 2, w - _PAD_X * 2, bottom - top - 4)
        self._chart.render(draw, img, chart_rect)

        ch_text = f"CH {self._current_channel}" if self._current_channel else "CH ?"
        draw.text((_PAD_X, bottom - 10), ch_text, font=font_xs, fill=TEXT_MUTED)

    def _render_sweep(
        self,
        draw: ScaledDraw,
        img: Image.Image,
        font_xs: Any,
        top: int,
        bottom: int,
        w: int,
    ) -> None:
        counts = self._channel_counts
        if not counts:
            msg = "Sweeping..." if self._running else "No data"
            draw.text((_PAD_X, top + 8), msg, font=font_xs, fill=TEXT_MUTED)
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
            color = WARNING if cnt == max(counts.values()) else CYAN_500
            draw.rectangle([(x0, y0), (x1, y1)], fill=color)
            draw.text((x0, label_y), str(ch), font=font_xs, fill=TEXT_MUTED)

    # ------------------------------------------------------------------

    def _start_worker(self) -> None:
        self._running = True
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self) -> None:
        mon_iface = None
        try:
            ifaces = self._ctx.hal.sys_net_interfaces() or []
            wlan = next((i for i in ifaces if i.startswith("wlan")), None)
            if not wlan:
                self._error = "No wlan interface"
                return
            mon_iface = self._ctx.hal.wifi_monitor_mode(wlan)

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
                    self._ctx.hal.wifi_disable_monitor_mode(mon_iface)
                except Exception:
                    pass
