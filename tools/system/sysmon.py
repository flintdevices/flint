from __future__ import annotations

import threading
import time
from collections import deque
from typing import TYPE_CHECKING

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.display.theme import (
    VOID, BG_SECONDARY, STONE_700,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_ACCENT,
    CYAN_500, CYAN_600,
    SUCCESS, WARNING, ERROR,
    load_font,
)
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.widgets import Sparkline

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_HEADER_H = 18
_PAD_X = 4
_PAD_Y = 2
_ROW_H = 13
_REFRESH_INTERVAL = 2.0
_CPU_HISTORY_LEN = 60

_VIEWS = ["Dashboard", "CPU Graph", "Network", "Net Info"]


def _fmt_bytes(b: int) -> str:
    if b < 1024:
        return f"{b}B/s"
    if b < 1024 * 1024:
        return f"{b // 1024}K/s"
    return f"{b // (1024 * 1024)}M/s"


def _fmt_uptime(secs: int) -> str:
    d = secs // 86400
    h = (secs % 86400) // 3600
    m = (secs % 3600) // 60
    return f"{d}d {h:02d}h {m:02d}m"


def _temp_color(t: float) -> tuple[int, int, int]:
    if t >= 75:
        return ERROR
    if t >= 60:
        return WARNING
    return SUCCESS


def _cpu_color(pct: float) -> tuple[int, int, int]:
    if pct > 80:
        return ERROR
    if pct > 50:
        return WARNING
    return SUCCESS


@flint_tool
class SysmonTool:
    id = "sysmon"
    name = "Sys Monitor"
    category = "System"
    icon = chr(0xF625)  # fa-gauge

    def __init__(self) -> None:
        self._view_idx = 0
        self._scroll = 0
        self._running = False
        self._stop = False
        self._lock = threading.Lock()
        self._cpu_pct: float = 0.0
        self._mem_used: int = 0
        self._mem_total: int = 0
        self._temp: float = 0.0
        self._disk_used: float = 0.0
        self._disk_free: float = 0.0
        self._disk_total: float = 0.0
        self._uptime: int = 0
        self._load: float = 0.0
        self._net_rates: dict[str, tuple[int, int]] = {}
        self._iface_ips: list[tuple[str, str]] = []
        self._cpu_history: deque[float] = deque(maxlen=_CPU_HISTORY_LEN)
        self._ctx: FlintContext | None = None

    def init(self, ctx: FlintContext) -> None:
        self._ctx = ctx
        self._stop = False
        self._running = True
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self) -> None:
        while not self._stop:
            self._refresh()
            deadline = time.monotonic() + _REFRESH_INTERVAL
            while not self._stop and time.monotonic() < deadline:
                time.sleep(0.1)
        self._running = False

    def _refresh(self) -> None:
        if self._ctx is None:
            return
        hal = self._ctx.hal
        cpu = hal.sys_cpu_percent()
        mem_mb = hal.sys_memory_mb()
        temp = hal.sys_temp_celsius()
        disk = hal.sys_disk_gb()
        uptime = hal.sys_uptime_seconds()
        load = hal.sys_load_avg()
        net_rates = hal.sys_net_rates()
        iface_ips = hal.sys_iface_ips()
        with self._lock:
            self._cpu_pct = cpu
            self._mem_used = mem_mb
            self._temp = temp
            self._disk_used, self._disk_free, self._disk_total = disk
            self._uptime = uptime
            self._load = load
            self._net_rates = net_rates
            self._iface_ips = iface_ips
            self._cpu_history.append(cpu)

    def deinit(self, ctx: FlintContext) -> None:
        self._stop = True
        self._ctx = None

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        from flint.ui.theme import Theme
        _t = theme or Theme()
        w, h = img.width, img.height

        font_sm = load_font("sm")
        font_xs = load_font("xs")

        draw.rectangle([(0, 0), (w, h)], fill=VOID)

        # Header
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        view_name = _VIEWS[self._view_idx]
        draw.text((_PAD_X, 3), "SYSMON", font=font_sm, fill=TEXT_ACCENT)
        tab_x = 55
        for i, label in enumerate(_VIEWS):
            active = i == self._view_idx
            color = CYAN_500 if active else TEXT_MUTED
            short = label[:4].upper()
            draw.text((tab_x + i * 66, 3), short, font=font_xs, fill=color)
            if active:
                bar_x = tab_x + i * 66
                draw.rectangle([(bar_x, _HEADER_H - 2), (bar_x + 24, _HEADER_H - 1)], fill=CYAN_600)

        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700, width=1)

        content_top = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y

        with self._lock:
            cpu = self._cpu_pct
            mem = self._mem_used
            temp = self._temp
            disk_used = self._disk_used
            disk_free = self._disk_free
            disk_total = self._disk_total
            uptime = self._uptime
            load = self._load
            net_rates = dict(self._net_rates)
            iface_ips = list(self._iface_ips)
            cpu_hist = list(self._cpu_history)

        if view_name == "Dashboard":
            self._render_dashboard(draw, img, content_top, content_bottom, font_sm, font_xs,
                                   cpu, mem, temp, disk_used, disk_free, disk_total, uptime, load)
        elif view_name == "CPU Graph":
            self._render_cpu_graph(draw, img, content_top, content_bottom, font_sm, font_xs,
                                   cpu, cpu_hist)
        elif view_name == "Network":
            self._render_network(draw, img, content_top, content_bottom, font_sm, font_xs, net_rates)
        else:
            self._render_net_info(draw, img, content_top, content_bottom, font_sm, font_xs, iface_ips)

        # Footer hints
        if view_name in ("Network", "Net Info"):
            render_key_hints(draw, img, hints=[("◄ ►", "Switch"), ("▲▼", "Scroll"), ("OK", "Refresh"), ("BACK", "Exit")])
        else:
            render_key_hints(draw, img, hints=[("◄ ►", "Switch"), ("OK", "Refresh"), ("BACK", "Exit")])

    def _render_dashboard(
        self, draw, img, top, bottom, font_sm, font_xs,
        cpu, mem, temp, disk_used, disk_free, disk_total, uptime, load,
    ) -> None:
        w = img.width
        y = top + 2

        # CPU row with progress bar
        draw.text((_PAD_X, y), "CPU", font=font_xs, fill=TEXT_MUTED)
        bar_x = 30
        bar_w = w - bar_x - _PAD_X - 38
        draw.rectangle([(bar_x, y + 1), (bar_x + bar_w, y + 8)], outline=STONE_700, width=1)
        fill_w = max(0, int(cpu / 100 * bar_w))
        if fill_w > 0:
            draw.rectangle([(bar_x + 1, y + 2), (bar_x + fill_w, y + 7)], fill=_cpu_color(cpu))
        draw.text((bar_x + bar_w + 4, y), f"{cpu:.0f}%", font=font_xs, fill=_cpu_color(cpu))
        y += _ROW_H

        # Temp
        tc = _temp_color(temp)
        draw.text((_PAD_X, y), "TEMP", font=font_xs, fill=TEXT_MUTED)
        draw.text((40, y), f"{temp:.1f}C", font=font_xs, fill=tc)
        y += _ROW_H

        # Memory
        draw.text((_PAD_X, y), "RAM", font=font_xs, fill=TEXT_MUTED)
        draw.text((40, y), f"{mem}MB", font=font_xs, fill=TEXT_PRIMARY)
        y += _ROW_H

        # Disk
        draw.text((_PAD_X, y), "DISK", font=font_xs, fill=TEXT_MUTED)
        draw.text((40, y), f"{disk_used}/{disk_total}G", font=font_xs, fill=TEXT_PRIMARY)
        y += _ROW_H

        # Uptime & load
        draw.line([(0, y), (w, y)], fill=STONE_700, width=1)
        y += 3
        draw.text((_PAD_X, y), "UP", font=font_xs, fill=TEXT_MUTED)
        draw.text((28, y), _fmt_uptime(uptime), font=font_xs, fill=TEXT_SECONDARY)
        y += _ROW_H
        draw.text((_PAD_X, y), "LOAD", font=font_xs, fill=TEXT_MUTED)
        draw.text((40, y), f"{load:.2f}", font=font_xs, fill=TEXT_SECONDARY)

    def _render_cpu_graph(
        self, draw, img, top, bottom, font_sm, font_xs, cpu, cpu_hist,
    ) -> None:
        w = img.width
        graph_left = 20
        graph_right = w - _PAD_X
        graph_top = top + 2
        graph_bottom = bottom - 4

        sparkline = Sparkline(samples=list(cpu_hist), color=CYAN_500)
        rect_w = graph_right - graph_left
        rect_h = graph_bottom - graph_top
        sparkline.render(draw, img, (graph_left, graph_top, rect_w, rect_h))

        # Y-axis labels
        for pct in (0, 50, 100):
            y_pos = graph_bottom - int(pct / 100 * rect_h)
            draw.text((0, y_pos - 4), f"{pct:>3}", font=font_xs, fill=TEXT_MUTED)

        # Current value label
        # draw.text((_PAD_X, bottom - 2), f"NOW {cpu:.0f}%", font=font_xs, fill=_cpu_color(cpu))

    def _render_network(
        self, draw, img, top, bottom, font_sm, font_xs, net_rates,
    ) -> None:
        ifaces = list(net_rates.items())
        if not ifaces:
            draw.text((_PAD_X, top + 20), "No interfaces", font=font_xs, fill=TEXT_MUTED)
            return

        y = top + 2
        visible_rows = (bottom - top) // (_ROW_H * 2)
        start = self._scroll
        end = min(len(ifaces), start + visible_rows)

        for i in range(start, end):
            iface, (rx, tx) = ifaces[i]
            draw.text((_PAD_X, y), iface.upper(), font=font_xs, fill=TEXT_ACCENT)
            y += _ROW_H
            draw.text((_PAD_X + 8, y), f"RX {_fmt_bytes(rx)}", font=font_xs, fill=SUCCESS)
            draw.text((_PAD_X + 90, y), f"TX {_fmt_bytes(tx)}", font=font_xs, fill=WARNING)
            y += _ROW_H

    def _render_net_info(
        self, draw, img, top, bottom, font_sm, font_xs, iface_ips,
    ) -> None:
        if not iface_ips:
            draw.text((_PAD_X, top + 20), "No interfaces", font=font_xs, fill=TEXT_MUTED)
            return

        y = top + 2
        visible = (bottom - top) // (_ROW_H * 2)
        start = self._scroll
        end = min(len(iface_ips), start + visible)

        for i in range(start, end):
            iface, ip = iface_ips[i]
            draw.text((_PAD_X, y), iface.upper(), font=font_xs, fill=TEXT_ACCENT)
            y += _ROW_H
            draw.text((_PAD_X + 8, y), ip, font=font_xs, fill=TEXT_PRIMARY)
            y += _ROW_H

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        if key == "RIGHT":
            self._view_idx = (self._view_idx + 1) % len(_VIEWS)
            self._scroll = 0
        elif key == "LEFT":
            self._view_idx = (self._view_idx - 1) % len(_VIEWS)
            self._scroll = 0
        elif key == "DOWN":
            self._scroll += 1
        elif key == "UP":
            self._scroll = max(0, self._scroll - 1)
        elif key == "OK":
            threading.Thread(target=self._refresh, daemon=True).start()
        return None
