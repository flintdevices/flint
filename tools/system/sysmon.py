from __future__ import annotations

import threading
import time
from collections import deque
from typing import TYPE_CHECKING


from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    STONE_500, STONE_600, STONE_700, STONE_800,
    SUCCESS, WARNING, ERROR,
    load_font,
)
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, draw_badge, HEADER_H
from pixie.screens.list_menu_screen import ListMenuScreen, ListItem
from pixie.widgets.canvas import Canvas

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_HEADER_H = HEADER_H
_PAD_X = 4
_PAD_Y = 2
_ROW_H = 13
_REFRESH_INTERVAL = 2.0
_HISTORY_LEN = 60

_VIEWS = ["Dashboard", "CPU Graph", "Network", "Net Info"]

# Column layout constants (canvas-local, content area is 320 wide)
_COL1_W = 102
_COL2_X = _COL1_W + 3
_COL2_W = 106
_COL3_X = _COL2_X + _COL2_W + 3
_COL3_W = 320 - _COL3_X   # = 106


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


def _bat_color(pct: int, charging: bool) -> tuple[int, int, int]:
    if charging:
        return SUCCESS
    if pct > 60:
        return SUCCESS
    if pct > 20:
        return WARNING
    return ERROR


def _draw_step_histogram(
    c,
    rect: tuple[int, int, int, int],
    samples: list[float],
    bg_color: tuple,
    fg_color: tuple,
    max_val: float = 100.0,
) -> None:
    x, y, w, h = rect
    c.rectangle([(x, y), (x + w - 1, y + h - 1)], fill=bg_color)
    if not samples or max_val <= 0 or w < 2 or h < 2:
        return
    bar_w = 4
    n = min(len(samples), w // bar_w)
    disp = samples[-n:]
    for i, val in enumerate(disp):
        bar_h = max(0, int(val / max_val * (h - 1)))
        bx = x + i * bar_w
        if bar_h > 0:
            c.rectangle(
                [(bx, y + h - 1 - bar_h), (bx + bar_w - 2, y + h - 1)],
                fill=fg_color,
            )


def _draw_pie(
    c,
    cx: int,
    cy: int,
    r: int,
    used_pct: float,
    used_color: tuple,
    bg_color: tuple,
) -> None:
    bbox = [(cx - r, cy - r), (cx + r, cy + r)]
    c.ellipse(bbox, fill=bg_color, outline=STONE_600, width=1)
    if used_pct > 0:
        end = -90 + used_pct / 100 * 360
        c.pieslice([(cx - r, cy - r), (cx + r, cy + r)], start=-90, end=end, fill=used_color)


def _draw_battery_icon(
    c,
    x: int,
    y: int,
    w: int,
    h: int,
    pct: int,
    charging: bool,
) -> None:
    term_w = 4
    term_h = max(4, h * 2 // 5)
    body_w = w - term_w

    term_y = y + (h - term_h) // 2
    c.rectangle(
        [(x + body_w, term_y), (x + w - 1, term_y + term_h - 1)],
        fill=STONE_600,
    )

    c.rectangle([(x, y), (x + body_w - 1, y + h - 1)], fill=STONE_800, outline=STONE_500, width=1)

    if pct >= 0:
        pad = 2
        max_fw = body_w - 2 * pad - 2
        fw = max(0, int(max_fw * min(pct, 100) / 100))
        if fw > 0:
            fill_col = _bat_color(pct, charging)
            c.rectangle(
                [(x + pad + 1, y + pad), (x + pad + fw, y + h - pad - 1)],
                fill=fill_col,
            )

    if charging:
        mx = x + body_w // 2
        my = y + h // 2
        c.line([(mx, my - 3), (mx, my + 3)], fill=STONE_700, width=1)
        c.line([(mx - 3, my), (mx + 3, my)], fill=STONE_700, width=1)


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
        self._sd_disk: tuple[float, float, float] | None = None
        self._bat_pct: int = -1
        self._bat_mv: int = -1
        self._bat_charging: bool = False
        self._uptime: int = 0
        self._load: float = 0.0
        self._net_rates: dict[str, tuple[int, int]] = {}
        self._iface_ips: list[tuple[str, str]] = []
        self._cpu_history: deque[float] = deque(maxlen=_HISTORY_LEN)
        self._mem_history: deque[float] = deque(maxlen=_HISTORY_LEN)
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
        mem_total_mb = hal.sys_mem_total_mb()
        temp = hal.sys_temp_celsius()
        disk = hal.sys_disk_gb()
        sd_disk = hal.sys_sd_disk_gb()
        bat_pct = hal.sys_battery_percent()
        bat_mv = hal.sys_battery_voltage_mv()
        bat_charging = hal.sys_battery_charging()
        uptime = hal.sys_uptime_seconds()
        load = hal.sys_load_avg()
        net_rates = hal.sys_net_rates()
        iface_ips = hal.sys_iface_ips()
        mem_pct = (mem_mb / mem_total_mb * 100.0) if mem_total_mb > 0 else 0.0
        with self._lock:
            self._cpu_pct = cpu
            self._mem_used = mem_mb
            self._mem_total = mem_total_mb
            self._temp = temp
            self._disk_used, self._disk_free, self._disk_total = disk
            self._sd_disk = sd_disk
            self._bat_pct = bat_pct
            self._bat_mv = bat_mv
            self._bat_charging = bat_charging
            self._uptime = uptime
            self._load = load
            self._net_rates = net_rates
            self._iface_ips = iface_ips
            self._cpu_history.append(cpu)
            self._mem_history.append(mem_pct)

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
            mem_total = self._mem_total
            temp = self._temp
            disk_used = self._disk_used
            disk_free = self._disk_free
            disk_total = self._disk_total
            sd_disk = self._sd_disk
            bat_pct = self._bat_pct
            bat_mv = self._bat_mv
            bat_charging = self._bat_charging
            uptime = self._uptime
            load = self._load
            net_rates = dict(self._net_rates)
            iface_ips = list(self._iface_ips)
            cpu_hist = list(self._cpu_history)
            mem_hist = list(self._mem_history)

        if view_name == "Dashboard":
            canvas = Canvas(painter=lambda draw, img, rect: self._paint_dashboard(
                draw, rect,
                cpu, mem, mem_total, temp,
                disk_used, disk_free, disk_total,
                sd_disk, bat_pct, bat_mv, bat_charging,
                uptime, load, cpu_hist, mem_hist, _t,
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
        cpu, mem, mem_total, temp,
        disk_used, disk_free, disk_total,
        sd_disk, bat_pct, bat_mv, bat_charging,
        uptime, load, cpu_hist, mem_hist, _t,
    ) -> None:
        _x, _y, w, h = rect
        font_xs = load_font("xs")

        # Vertical column dividers
        c.line([(_COL2_X - 1, 0), (_COL2_X - 1, h)], fill=STONE_700, width=1)
        c.line([(_COL3_X - 1, 0), (_COL3_X - 1, h)], fill=STONE_700, width=1)

        # ── Column 1: CPU + RAM ──────────────────────────────────────────────
        pad = 3
        cpu_color = _cpu_color(cpu)
        c.text((pad, 1), f"CPU  {cpu:.0f}%", font=font_xs, fill=cpu_color)

        half_h = (h - 14) // 2
        cpu_graph_rect = (pad, 12, _COL1_W - pad * 2, half_h)
        _draw_step_histogram(c, cpu_graph_rect, cpu_hist, STONE_700, cpu_color)

        ram_y = 12 + half_h + 4
        ram_pct = (mem / mem_total * 100.0) if mem_total > 0 else 0.0
        ram_color = _cpu_color(ram_pct)
        if mem_total > 0:
            ram_label = f"RAM  {mem}/{mem_total}"
        else:
            ram_label = f"RAM  {mem}MB"
        c.text((pad, ram_y), ram_label, font=font_xs, fill=ram_color)

        mem_graph_rect = (pad, ram_y + 11, _COL1_W - pad * 2, h - ram_y - 13)
        _draw_step_histogram(c, mem_graph_rect, mem_hist, STONE_700, ram_color)

        # ── Column 2: Storage ────────────────────────────────────────────────
        cx2 = _COL2_X
        c.text((cx2 + pad, 1), "Storage", font=font_xs, fill=_t.muted)
        c.line([(cx2, 12), (cx2 + _COL2_W, 12)], fill=STONE_700, width=1)

        sec_h = (h - 14) // 2
        pie_r = min(sec_h // 2 - 2, 13)
        pie_cx = cx2 + _COL2_W - pie_r - 4

        # Internal storage
        sec1_y = 14
        c.text((cx2 + pad, sec1_y), "Internal:", font=font_xs, fill=_t.muted)
        if disk_total > 0:
            int_pct = disk_used / disk_total * 100.0
            c.text((cx2 + pad, sec1_y + 11), f"Free {disk_free:.1f}G", font=font_xs, fill=_t.fg)
            c.text((cx2 + pad, sec1_y + 22), f"Cap: {disk_total:.0f}G", font=font_xs, fill=_t.muted)
        else:
            int_pct = 0.0
            c.text((cx2 + pad, sec1_y + 11), "N/A", font=font_xs, fill=_t.muted)
        pie1_cy = sec1_y + sec_h // 2
        _draw_pie(c, pie_cx, pie1_cy, pie_r, int_pct, _t.accent, STONE_700)

        div_y = 14 + sec_h
        c.line([(cx2, div_y), (cx2 + _COL2_W, div_y)], fill=STONE_700, width=1)

        # SD card
        sec2_y = div_y + 2
        if sd_disk is not None:
            sd_used, sd_free, sd_total = sd_disk
            sd_pct = (sd_used / sd_total * 100.0) if sd_total > 0 else 0.0
            c.text((cx2 + pad, sec2_y), "SD card:", font=font_xs, fill=_t.muted)
            c.text((cx2 + pad, sec2_y + 11), f"Free {sd_free:.0f}G", font=font_xs, fill=_t.fg)
            c.text((cx2 + pad, sec2_y + 22), f"Cap: {sd_total:.0f}G", font=font_xs, fill=_t.muted)
            pie2_cy = sec2_y + sec_h // 2
            _draw_pie(c, pie_cx, pie2_cy, pie_r, sd_pct, _t.accent, STONE_700)
        else:
            c.text((cx2 + pad, sec2_y), "SD card:", font=font_xs, fill=_t.muted)
            c.text((cx2 + pad, sec2_y + 11), "Not found", font=font_xs, fill=_t.muted)

        # ── Column 3: Battery ────────────────────────────────────────────────
        cx3 = _COL3_X
        c.text((cx3 + pad, 1), "Battery", font=font_xs, fill=_t.muted)
        c.line([(cx3, 12), (cx3 + _COL3_W, 12)], fill=STONE_700, width=1)

        icon_w, icon_h = 52, 22
        icon_x = cx3 + (_COL3_W - icon_w) // 2
        icon_y = 15
        _draw_battery_icon(c, icon_x, icon_y, icon_w, icon_h, bat_pct, bat_charging)

        stat_y = icon_y + icon_h + 6
        row_h = _ROW_H

        if bat_pct >= 0:
            bc = _bat_color(bat_pct, bat_charging)
            c.text((cx3 + pad, stat_y), f"BAT  {bat_pct}%", font=font_xs, fill=bc)
            stat_y += row_h

        tc = _temp_color(temp)
        c.text((cx3 + pad, stat_y), f"TEMP {temp:.0f}C", font=font_xs, fill=tc)
        stat_y += row_h

        if bat_mv >= 0:
            volts = bat_mv / 1000.0
            c.text((cx3 + pad, stat_y), f"VOLT {volts:.1f}V", font=font_xs, fill=_t.fg)
            stat_y += row_h

        chg_label = "CHG  Yes" if bat_charging else "CHG  No"
        chg_col = SUCCESS if bat_charging else _t.muted
        c.text((cx3 + pad, stat_y), chg_label, font=font_xs, fill=chg_col)

        stat_y += row_h
        c.text((cx3 + pad, stat_y), f"UP {_fmt_uptime(uptime)}", font=font_xs, fill=_t.muted)

    def _paint_cpu_graph(self, c, rect, cpu, cpu_hist, _t) -> None:
        x, y_off, w, h = rect
        font_xs = load_font("xs")

        graph_left = 20
        graph_right = w - _PAD_X
        graph_top = 2
        graph_bottom = h - 4
        rect_w = graph_right - graph_left
        rect_h = graph_bottom - graph_top

        from pixie.widgets import Sparkline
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
