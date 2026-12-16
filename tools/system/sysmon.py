from __future__ import annotations

import threading
from collections import deque
from typing import TYPE_CHECKING


from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    SUCCESS, WARNING, ERROR,
)
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, draw_badge, HEADER_H
from flint.ui.theme import Theme
from pixie.layout import glyph_height, text_row_height
from pixie.screens.list_menu_screen import ListMenuScreen, ListItem
from pixie.widgets.canvas import Canvas
from pixie.widgets.step_histogram import StepHistogram
from pixie.widgets.pie_chart import PieChart
from pixie.widgets.battery_icon import BatteryIcon

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_HEADER_H = HEADER_H
_PAD_X = 4
_PAD_Y = 2
# Reserved strip, below the header, for the view-name badge ("DASH", "CPU ",
# ...). AppShell draws the global status bar *after* the tool renders
# (pixie/app_shell.py), painting over y < theme.status_bar_h (18px) — a
# badge drawn inside draw_tool_header's own HEADER_H strip (y 0..24,
# pixie/primitives.py) used to be clipped down to a sliver by it. Reserving
# a row below the header for every view keeps the badge in the untouched
# content area without needing per-view layout math.
_BADGE_ROW_H = text_row_height(Theme().font_size_xs)
# The Dashboard view (_paint_dashboard) packs several short stat labels
# ("BAT 69%", "Free 45.5G", ...) tightly stacked in three narrow columns —
# this is bespoke compact-panel spacing, not pixie.widgets.scrollable_table's
# row height (an earlier revision conflated the two, which overflowed the
# panel once TEXT_SIZE["xs"] was raised to 12px — ADR-0020).
_LINE_H = glyph_height(Theme().font_size_xs, pad=2)    # tight inter-line spacing for stacked labels
_BOX_CLEAR = text_row_height(Theme().font_size_xs)     # generous clearance before a hard box edge (histograms)
_REFRESH_INTERVAL = 2.0
_HISTORY_LEN = 60

_VIEWS = [N_("Dashboard"), N_("CPU Graph"), N_("Network"), N_("Net Info")]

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
    if charging or pct > 60:
        return SUCCESS
    if pct > 20:
        return WARNING
    return ERROR


@flint_tool
class SysmonTool:
    id = "sysmon"
    name = N_("Sys Monitor")
    category = N_("System")
    icon = chr(0xF625)  # fa-gauge
    help_text = N_("""\
System resource monitor — CPU, memory, temperature.

# Controls
TAB     Refresh
ESC     Exit
""")

    def __init__(self) -> None:
        self._view_idx = 0
        self._running = False
        self._stop = False
        self._lock = threading.Lock()
        self._refresh_event = threading.Event()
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
        if not self._running:
            self._running = True
            threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self) -> None:
        try:
            while not self._stop:
                try:
                    self._refresh()
                except Exception:
                    pass
                self._refresh_event.wait(timeout=_REFRESH_INTERVAL)
                self._refresh_event.clear()
        finally:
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
        _t = theme or Theme()
        w, h = img.width, img.height

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        view_name = _VIEWS[self._view_idx]
        view_label = tr(view_name)
        draw_tool_header(c, img, tr("SYSMON"), title_color=_t.fg, bg_color=_t.status_bg)

        # The Dashboard view's three columns are packed with zero vertical
        # slack (see the ADR-0020 overflow comments on _paint_dashboard) —
        # reserving a badge row would push its last stat line under the
        # footer. Every other view has ample headroom (confirmed by
        # rendering each through the real AppShell pipeline), so only those
        # reserve the row.
        show_badge = view_name != "Dashboard"
        if show_badge:
            # draw_badge defaults to font_size_xs internally — measure with
            # the same font instead of a flat "6px per char" guess (ADR-0020).
            badge_label = view_label[:4].upper()
            badge_w = int(_default_font(_t.font_size_xs).getlength(badge_label)) + 8
            badge_h = _BADGE_ROW_H - 4
            badge_y0 = _HEADER_H + _PAD_Y + 2
            # draw=c is required: without it draw_badge draws straight onto
            # the physical canvas in logical coordinates, which only looks
            # right at scale=1 — under the emulator's HiDPI scale
            # (flint/config.py, EMULATOR_SCALE=2) it lands at the wrong
            # position/size.
            draw_badge(img, (w - badge_w - 4, badge_y0, w - 4, badge_y0 + badge_h),
                       badge_label, draw=c, variant="muted")

        content_top = _HEADER_H + _PAD_Y + (_BADGE_ROW_H if show_badge else 0)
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
                c.text((_PAD_X, content_top + 20), tr("No interfaces"), font=font_xs, fill=_t.muted)
            else:
                screen = self._build_network_list(net_rates)
                screen.render(c, img, _t)
        else:  # Net Info
            if not iface_ips:
                font_xs = _default_font(_t.font_size_xs)
                c.text((_PAD_X, content_top + 20), tr("No interfaces"), font=font_xs, fill=_t.muted)
            else:
                screen = self._build_net_info_list(iface_ips)
                screen.render(c, img, _t)

        render_key_hints(c, img, [("◄ ►", tr("Switch")), ("OK", tr("Refresh")), ("ESC", tr("Exit"))], text_color=_t.muted)

    def _paint_dashboard(
        self, c, rect,
        cpu, mem, mem_total, temp,
        disk_used, disk_free, disk_total,
        sd_disk, bat_pct, bat_mv, bat_charging,
        uptime, load, cpu_hist, mem_hist, _t,
    ) -> None:
        _x, _y, w, h = rect
        font_xs = _default_font(_t.font_size_xs)

        # Vertical column dividers
        c.line([(_COL2_X - 1, 0), (_COL2_X - 1, h)], fill=_t.muted, width=1)
        c.line([(_COL3_X - 1, 0), (_COL3_X - 1, h)], fill=_t.muted, width=1)

        # ── Column 1: CPU + RAM ──────────────────────────────────────────────
        pad = 3
        gap = 4
        cpu_color = _cpu_color(cpu)
        c.text((pad, 1), tr("CPU  {percent:.0f}%").format(percent=cpu), font=font_xs, fill=cpu_color)

        # _BOX_CLEAR (not the tighter _LINE_H): the histogram is a filled box,
        # not another text line — a hard edge is much less forgiving of tight
        # spacing than text-on-text, which is what actually overlapped here
        # once TEXT_SIZE["xs"] grew to 12px (ADR-0020).
        hist1_top = 1 + _BOX_CLEAR
        half_h = max(1, (h - hist1_top - gap - _BOX_CLEAR - 2) // 2)
        StepHistogram(samples=cpu_hist, fg_color=cpu_color, bg_color=_t.muted).render(
            c, None, (pad, hist1_top, _COL1_W - pad * 2, half_h)  # type: ignore[arg-type]
        )

        ram_y = hist1_top + half_h + gap
        ram_pct = (mem / mem_total * 100.0) if mem_total > 0 else 0.0
        ram_color = _cpu_color(ram_pct)
        ram_label = (
            tr("RAM  {used}/{total}").format(used=mem, total=mem_total)
            if mem_total > 0
            else tr("RAM  {used}MB").format(used=mem)
        )
        c.text((pad, ram_y), ram_label, font=font_xs, fill=ram_color)

        hist2_top = ram_y + _BOX_CLEAR
        StepHistogram(samples=mem_hist, fg_color=ram_color, bg_color=_t.muted).render(
            c, None, (pad, hist2_top, _COL1_W - pad * 2, max(1, h - hist2_top - 2))  # type: ignore[arg-type]
        )

        # ── Column 2: Storage ────────────────────────────────────────────────
        cx2 = _COL2_X
        c.text((cx2 + pad, 1), tr("Storage"), font=font_xs, fill=_t.muted)
        divider_y = 1 + _LINE_H
        c.line([(cx2, divider_y), (cx2 + _COL2_W, divider_y)], fill=_t.muted, width=1)

        sec_h = (h - (divider_y + 2)) // 2
        pie_diam = min(sec_h - 4, 26)
        pie_x = cx2 + _COL2_W - pie_diam - 4

        # Internal storage
        sec1_y = divider_y + 2
        c.text((cx2 + pad, sec1_y), tr("Internal:"), font=font_xs, fill=_t.muted)
        if disk_total > 0:
            int_pct = disk_used / disk_total * 100.0
            c.text((cx2 + pad, sec1_y + _LINE_H), tr("Free {free:.1f}G").format(free=disk_free), font=font_xs, fill=_t.fg)
            c.text((cx2 + pad, sec1_y + 2 * _LINE_H), tr("Cap: {capacity:.0f}G").format(capacity=disk_total), font=font_xs, fill=_t.muted)
        else:
            int_pct = 0.0
            c.text((cx2 + pad, sec1_y + _LINE_H), tr("N/A"), font=font_xs, fill=_t.muted)
        pie1_y = sec1_y + (sec_h - pie_diam) // 2
        PieChart(used_pct=int_pct, used_color=_t.accent, bg_color=_t.muted).render(
            c, None, (pie_x, pie1_y, pie_diam, pie_diam)  # type: ignore[arg-type]
        )

        div_y = sec1_y + sec_h
        c.line([(cx2, div_y), (cx2 + _COL2_W, div_y)], fill=_t.muted, width=1)

        # SD card
        sec2_y = div_y + 2
        if sd_disk is not None:
            sd_used, sd_free, sd_total = sd_disk
            sd_pct = (sd_used / sd_total * 100.0) if sd_total > 0 else 0.0
            c.text((cx2 + pad, sec2_y), tr("SD card:"), font=font_xs, fill=_t.muted)
            c.text((cx2 + pad, sec2_y + _LINE_H), tr("Free {free:.0f}G").format(free=sd_free), font=font_xs, fill=_t.fg)
            c.text((cx2 + pad, sec2_y + 2 * _LINE_H), tr("Cap: {capacity:.0f}G").format(capacity=sd_total), font=font_xs, fill=_t.muted)
            pie2_y = sec2_y + (sec_h - pie_diam) // 2
            PieChart(used_pct=sd_pct, used_color=_t.accent, bg_color=_t.muted).render(
                c, None, (pie_x, pie2_y, pie_diam, pie_diam)  # type: ignore[arg-type]
            )
        else:
            c.text((cx2 + pad, sec2_y), tr("SD card:"), font=font_xs, fill=_t.muted)
            c.text((cx2 + pad, sec2_y + _LINE_H), tr("Not found"), font=font_xs, fill=_t.muted)

        # ── Column 3: Battery ────────────────────────────────────────────────
        cx3 = _COL3_X
        c.text((cx3 + pad, 1), tr("Battery"), font=font_xs, fill=_t.muted)
        divider_y3 = 1 + _LINE_H
        c.line([(cx3, divider_y3), (cx3 + _COL3_W, divider_y3)], fill=_t.muted, width=1)

        icon_w, icon_h = 52, 22
        icon_x = cx3 + (_COL3_W - icon_w) // 2
        icon_y = divider_y3 + 3
        BatteryIcon(percent=bat_pct, charging=bat_charging).render(
            c, None, (icon_x, icon_y, icon_w, icon_h)  # type: ignore[arg-type]
        )

        # Tight spacing (_LINE_H), not a full text row: five compact stat
        # labels must fit below the icon in the same budget the two-line
        # Storage sections above use — this previously borrowed
        # pixie.widgets.scrollable_table's row height, which is sized for
        # generously-spaced list rows, not this panel, and overflowed the
        # column into the footer once TEXT_SIZE["xs"] grew (ADR-0020).
        stat_y = icon_y + icon_h + 6
        row_h = _LINE_H

        if bat_pct >= 0:
            bc = _bat_color(bat_pct, bat_charging)
            c.text((cx3 + pad, stat_y), tr("BAT  {percent}%").format(percent=bat_pct), font=font_xs, fill=bc)
            stat_y += row_h

        tc = _temp_color(temp)
        c.text((cx3 + pad, stat_y), tr("TEMP {celsius:.0f}C").format(celsius=temp), font=font_xs, fill=tc)
        stat_y += row_h

        if bat_mv >= 0:
            volts = bat_mv / 1000.0
            c.text((cx3 + pad, stat_y), tr("VOLT {volts:.1f}V").format(volts=volts), font=font_xs, fill=_t.fg)
            stat_y += row_h

        chg_label = tr("CHG  Yes") if bat_charging else tr("CHG  No")
        chg_col = SUCCESS if bat_charging else _t.muted
        c.text((cx3 + pad, stat_y), chg_label, font=font_xs, fill=chg_col)

        stat_y += row_h
        c.text((cx3 + pad, stat_y), tr("UP {uptime}").format(uptime=_fmt_uptime(uptime)), font=font_xs, fill=_t.muted)

    def _paint_cpu_graph(self, c, rect, cpu, cpu_hist, _t) -> None:
        x, y_off, w, h = rect
        font_xs = _default_font(_t.font_size_xs)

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
                    sublabel=tr("RX {rx}  TX {tx}").format(rx=_fmt_bytes(rx), tx=_fmt_bytes(tx)),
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
            self._refresh_event.set()
        return None
