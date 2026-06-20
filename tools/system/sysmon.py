from __future__ import annotations

import threading
import time
from collections import deque
from typing import TYPE_CHECKING


from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    STONE_700,
    SUCCESS, WARNING, ERROR,
    load_font,
)
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, draw_badge, HEADER_H
from pixie.screens.list_menu_screen import ListMenuScreen, ListItem
from pixie.widgets import Sparkline
from pixie.widgets.canvas import Canvas

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_HEADER_H = HEADER_H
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

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        from flint.ui.theme import Theme
        _t = theme or Theme()
        w, h = img.width, img.height

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        view_name = _VIEWS[self._view_idx]
        draw_tool_header(c, img, "SYSMON", title_color=_t.fg, bg_color=_t.status_bg)
        badge_w = len(view_name[:4]) * 6 + 8
        draw_badge(img, (w - badge_w - 4, 3, w - 4, HEADER_H - 3), view_name[:4].upper(), variant="muted")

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
            canvas = Canvas(painter=lambda draw, img, rect: self._paint_dashboard(
                draw, rect, cpu, mem, temp, disk_used, disk_free, disk_total, uptime, load, _t,
            ))
            canvas.render(c, img, (0, content_top, w, content_bottom - content_top))
        elif view_name == "CPU Graph":
            canvas = Canvas(painter=lambda draw, img, rect: self._paint_cpu_graph(
                draw, rect, cpu, cpu_hist, _t,
            ))
            canvas.render(c, img, (0, content_top, w, content_bottom - content_top))
        elif view_name == "Network":
            if not net_rates:
                font_xs = _default_font(_t.font_size_xs)
                c.text((_PAD_X, content_top + 20), "No interfaces", font=font_xs, fill=_t.muted)
            else:
                screen = self._build_network_list(net_rates)
                screen.render(c, img, _t)
        else:  # Net Info
            if not iface_ips:
                font_xs = _default_font(_t.font_size_xs)
                c.text((_PAD_X, content_top + 20), "No interfaces", font=font_xs, fill=_t.muted)
            else:
                screen = self._build_net_info_list(iface_ips)
                screen.render(c, img, _t)

        if view_name in ("Dashboard", "CPU Graph"):
            render_key_hints(c, img, [("◄ ►", "Switch"), ("OK", "Refresh"), ("BACK", "Exit")], text_color=_t.muted)

    def _paint_dashboard(
        self, c, rect,
        cpu, mem, temp, disk_used, disk_free, disk_total, uptime, load,
        _t,
    ) -> None:
        x, y_off, w, h = rect
        font_xs = load_font("xs")
        y = 2

        c.text((_PAD_X, y), "CPU", font=font_xs, fill=_t.muted)
        bar_x = 30
        bar_w = w - bar_x - _PAD_X - 38
        c.rectangle([(bar_x, y + 1), (bar_x + bar_w, y + 8)], outline=STONE_700, width=1)
        fill_w = max(0, int(cpu / 100 * bar_w))
        if fill_w > 0:
            c.rectangle([(bar_x + 1, y + 2), (bar_x + fill_w, y + 7)], fill=_cpu_color(cpu))
        c.text((bar_x + bar_w + 4, y), f"{cpu:.0f}%", font=font_xs, fill=_cpu_color(cpu))
        y += _ROW_H

        tc = _temp_color(temp)
        c.text((_PAD_X, y), "TEMP", font=font_xs, fill=_t.muted)
        c.text((40, y), f"{temp:.1f}C", font=font_xs, fill=tc)
        y += _ROW_H

        c.text((_PAD_X, y), "RAM", font=font_xs, fill=_t.muted)
        c.text((40, y), f"{mem}MB", font=font_xs, fill=_t.fg)
        y += _ROW_H

        c.text((_PAD_X, y), "DISK", font=font_xs, fill=_t.muted)
        c.text((40, y), f"{disk_used}/{disk_total}G", font=font_xs, fill=_t.fg)
        y += _ROW_H

        c.line([(0, y), (w, y)], fill=STONE_700, width=1)
        y += 3
        c.text((_PAD_X, y), "UP", font=font_xs, fill=_t.muted)
        c.text((28, y), _fmt_uptime(uptime), font=font_xs, fill=_t.muted)
        y += _ROW_H
        c.text((_PAD_X, y), "LOAD", font=font_xs, fill=_t.muted)
        c.text((40, y), f"{load:.2f}", font=font_xs, fill=_t.muted)

    def _paint_cpu_graph(self, c, rect, cpu, cpu_hist, _t) -> None:
        x, y_off, w, h = rect
        font_xs = load_font("xs")

        graph_left = 20
        graph_right = w - _PAD_X
        graph_top = 2
        graph_bottom = h - 4
        rect_w = graph_right - graph_left
        rect_h = graph_bottom - graph_top

        sparkline = Sparkline(samples=list(cpu_hist), color=_t.accent)
        sparkline.render(c, None, (graph_left, graph_top, rect_w, rect_h))  # type: ignore[arg-type]

        for pct in (0, 50, 100):
            y_pos = graph_bottom - int(pct / 100 * rect_h)
            c.text((0, y_pos - 4), f"{pct:>3}", font=font_xs, fill=_t.muted)

    def _build_network_list(self, net_rates: dict) -> ListMenuScreen:
        return ListMenuScreen(
            items=[
                ListItem(
                    label=iface.upper(),
                    sublabel=f"RX {_fmt_bytes(rx)}  TX {_fmt_bytes(tx)}",
                )
                for iface, (rx, tx) in net_rates.items()
            ],
            on_select=lambda _: None,
        )

    def _build_net_info_list(self, iface_ips: list) -> ListMenuScreen:
        return ListMenuScreen(
            items=[
                ListItem(label=iface.upper(), sublabel=ip)
                for iface, ip in iface_ips
            ],
            on_select=lambda _: None,
        )

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        if key == "RIGHT":
            self._view_idx = (self._view_idx + 1) % len(_VIEWS)
        elif key == "LEFT":
            self._view_idx = (self._view_idx - 1) % len(_VIEWS)
        elif key == "OK":
            threading.Thread(target=self._refresh, daemon=True).start()
        return None
