from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING, Any, Callable


from flint.core.nav_mixin import NavigationMixin
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import ERROR, WARNING
from flint.ui.key_hints import render_action_bar, ACTION_BAR_H, HINT_H, render_key_hints
from pixie.keys import KEY1, KEY2
from flint.ui.primitives import draw_tool_header, HEADER_H
from pixie.screens.param_screen import ParamDef
from flint.ui.theme import Theme
from flint.ui.monitor_unavailable import MonitorGate
from pixie.widgets import ScrollableTable
from tools.wifi._iface import resolve_monitor_iface

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_HEADER_H = HEADER_H  # ADR-0020: tracks the draw_tool_header strip height
_PAD_X = 4
_PAD_Y = 2
_CONTENT_TOP = _HEADER_H + _PAD_Y
# ADR-0023: the list view draws the (taller) positional action bar; the
# detail view draws the text-hint footer. Each reserves its own footer's
# actual height, not a shared constant.
_CONTENT_BOTTOM_OFFSET = HINT_H + _PAD_Y
_ACTION_BAR_BOTTOM_OFFSET = ACTION_BAR_H + 1

_OUI_TABLE: dict[str, str] = {
    "00:50:F2": "Microsoft",
    "00:0C:29": "VMware",
    "00:15:5D": "Hyper-V",
    "3C:5A:B4": "Google",
    "DC:A6:32": "RPi",
    "B8:27:EB": "RPi",
    "E4:5F:01": "RPi",
    "28:6C:07": "Xiaomi",
    "F8:A2:D6": "Samsung",
    "FC:F5:C4": "Apple",
    "F0:D4:F6": "Apple",
    "AC:BC:32": "Apple",
    "88:E9:FE": "Apple",
    "3C:22:FB": "Apple",
    "30:B4:9E": "TP-Link",
    "50:C7:BF": "TP-Link",
    "98:DA:C4": "TP-Link",
    "00:1E:58": "D-Link",
    "20:AA:4B": "Cisco",
    "00:1B:2F": "Netgear",
    "E0:46:9A": "Netgear",
    "00:24:D7": "Intel",
    "F8:34:41": "Intel",
    "7C:B0:C2": "Intel",
}

_SORT_MODES = ["packets", "probes"]


def _oui_lookup(mac: str) -> str:
    return _OUI_TABLE.get(mac[:8].upper(), "")


def _parse_airodump_csv(path: str) -> tuple[list[dict], dict[str, dict]]:
    """Parse airodump-ng CSV file into (clients, aps) without importing pandas."""
    import re

    clients: list[dict] = []
    aps: dict[str, dict] = {}

    try:
        with open(path, errors="ignore") as fh:
            raw = fh.read()
    except OSError:
        return clients, aps

    sections = raw.split("\r\n\r\n")
    if len(sections) < 2:
        sections = raw.split("\n\n")

    mac_re = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")

    if sections:
        for line in sections[0].strip().splitlines()[1:]:
            fields = [f.strip() for f in line.split(",")]
            if len(fields) < 14:
                continue
            bssid = fields[0]
            if not mac_re.match(bssid):
                continue
            try:
                ch = int(fields[3]) if fields[3].lstrip("-").isdigit() else 0
            except (ValueError, IndexError):
                ch = 0
            enc = fields[5] if len(fields) > 5 else ""
            essid = fields[13] if len(fields) > 13 else ""
            aps[bssid] = {"essid": essid or "<hidden>", "channel": ch, "encryption": enc}

    if len(sections) >= 2:
        for line in sections[1].strip().splitlines()[1:]:
            fields = [f.strip() for f in line.split(",")]
            if len(fields) < 6:
                continue
            mac = fields[0]
            if not mac_re.match(mac):
                continue
            try:
                power = int(fields[3]) if fields[3].lstrip("-").isdigit() else -100
            except (ValueError, IndexError):
                power = -100
            try:
                packets = int(fields[4]) if fields[4].isdigit() else 0
            except (ValueError, IndexError):
                packets = 0
            assoc = fields[5] if len(fields) > 5 else ""
            probes_raw = fields[6] if len(fields) > 6 else ""
            probes = [p.strip() for p in probes_raw.split(",") if p.strip()]
            clients.append({
                "mac": mac,
                "bssid": assoc,
                "power": power,
                "packets": packets,
                "probes": probes,
                "vendor": _oui_lookup(mac),
                "essid": aps.get(assoc, {}).get("essid", ""),
            })

    return clients, aps


@flint_tool
class StationScanTool(NavigationMixin):
    id = "station_scan"
    name = "Station Scan"
    category = "WiFi"
    icon = ""
    help_text = """\
Discovers associated Wi-Fi client stations.

# Controls
OK / 4  Open the selected client
5       Change sort order
▲▼      Scroll
ESC     Exit
"""

    cli_params: list[ParamDef] = []

    def __init__(self) -> None:
        self._gate = MonitorGate()
        self._clients: list[dict] = []
        self._aps: dict[str, dict] = {}
        self._status = "Idle"
        self._error: str | None = None
        self._running = False
        self._selected = 0
        self._sort_mode = "packets"
        self._detail_scroll = 0
        self._lock = threading.Lock()
        self._spawn_thread: threading.Thread | None = None
        self._csv_prefix = "/tmp/flint_stascan"
        self._mon_iface: str | None = None
        self._iface: str = ""
        self._table: ScrollableTable | None = None

    def init(self, ctx: "FlintContext") -> None:
        self._gate.check(ctx)
        self._ctx = ctx
        self._running = True
        self._error = None
        self._status = "Starting monitor..."
        self._clients = []
        self._aps = {}
        self._selected = 0
        self._nav_init("list")
        # MAC column width derived from the live font instead of a flat pixel
        # literal tuned against the old 9px font — at 12px (ADR-0020) a
        # fixed-format MAC ("00:11:22:33:44:55", 17 chars) no longer fit in
        # 110px and bled into the AP/ESSID column.
        mac_w = int(_default_font(Theme().font_size_xs).getlength("00:11:22:33:44:55")) + 8
        self._table = ScrollableTable(
            columns=["MAC", "AP/ESSID", "PWR", "PKTS"],
            col_widths=[mac_w, 108, 36, 38],
        )
        ifaces = ctx.hal.sys_net_interfaces() or []
        self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0] if ifaces else "wlan0")
        threading.Thread(target=self._worker, args=(self._iface,), daemon=True).start()

    def _worker(self, iface: str) -> None:
        import glob

        ctx = self._ctx
        try:
            if not iface:
                self._error = "No wlan interface"
                self._running = False
                return

            iface = resolve_monitor_iface(ctx, iface)
            self._mon_iface = ctx.hal.wifi_monitor_mode(iface)

            with self._lock:
                self._status = "Scanning..."

            argv = [
                "airodump-ng", self._mon_iface,
                "--write", self._csv_prefix,
                "--output-format", "csv",
                "-a",
            ]
            # airodump-ng writes to CSV files; discard stdout output via on_line=noop.
            self._spawn_thread = threading.Thread(
                target=ctx.hal.sys_spawn,
                args=(argv, lambda _: None, lambda: not self._running),
                daemon=True,
            )
            self._spawn_thread.start()

            while self._running:
                csv_files = sorted(glob.glob(self._csv_prefix + "*.csv"))
                if csv_files:
                    clients, aps = _parse_airodump_csv(csv_files[-1])
                    with self._lock:
                        self._clients = clients
                        self._aps = aps
                        self._status = f"{len(clients)} clients"
                time.sleep(3.0)

        except Exception as e:
            self._error = str(e)[:40]
        finally:
            self._running = False

    def deinit(self, ctx: "FlintContext") -> None:
        self._running = False
        if self._spawn_thread and self._spawn_thread.is_alive():
            self._spawn_thread.join(timeout=5.0)
        self._spawn_thread = None
        if self._mon_iface:
            try:
                ctx.hal.wifi_disable_monitor_mode(self._mon_iface)
            except Exception:
                pass
            self._mon_iface = None

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if self._running:
            emit({"type": "line", "text": "station scan is already running"})
            return
        if ctx.hal.wifi_monitor_iface() is None:
            emit({"type": "line", "text": "monitor mode not available"})
            return

        self._ctx = ctx
        self._running = True
        self._error = None
        self._clients = []
        self._aps = {}
        ifaces = ctx.hal.sys_net_interfaces() or []
        self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0] if ifaces else "wlan0")
        threading.Thread(target=self._worker, args=(self._iface,), daemon=True).start()
        emit({"type": "line", "text": f"station scan starting: iface={self._iface}"})

        reported = 0
        while self._running and not should_stop():
            with self._lock:
                count = len(self._clients)
            if count != reported:
                emit({"type": "line", "text": f"clients seen: {count}"})
                reported = count
            time.sleep(0.5)

        self.deinit(ctx)

        error = self._error
        if error:
            emit({"type": "line", "text": f"error: {error}"})
        with self._lock:
            clients = list(self._clients)
        emit({"type": "result", "data": {"clients": clients}})

    def _clamp_table_scroll(self, rect_h: int) -> None:
        if self._table is None:
            return
        _row_h = 14
        max_rows = max(1, (rect_h - _row_h) // _row_h)
        offset = self._table.scroll_offset
        if self._selected < offset:
            self._table.scroll_offset = self._selected
        elif self._selected >= offset + max_rows:
            self._table.scroll_offset = self._selected - max_rows + 1

    def _sorted_clients(self) -> list[dict]:
        with self._lock:
            clients = list(self._clients)
        if self._sort_mode == "packets":
            return sorted(clients, key=lambda c: c["packets"], reverse=True)
        return sorted(clients, key=lambda c: len(c["probes"]), reverse=True)

    def render(self, c: "ScaledDraw", img, theme=None) -> None:
        if self._gate.blocked:
            self._gate.render(c, img, theme or Theme())
            return
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm = _default_font(_t.font_size_sm)
        font_xs = _default_font(_t.font_size_xs)

        # Background
        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        # Header
        draw_tool_header(c, img, "STATION SCAN", title_color=_t.accent, bg_color=_t.status_bg)
        with self._lock:
            count = len(self._clients)
            status = self._status
        c.text((w - 60, 3), f"{count} clients", font=font_xs, fill=_t.muted)

        content_top = _CONTENT_TOP
        bottom_offset = _CONTENT_BOTTOM_OFFSET if self.current_view == "detail" else _ACTION_BAR_BOTTOM_OFFSET
        content_h = h - content_top - bottom_offset

        if self._error:
            c.text((_PAD_X, content_top + 4), f"ERR: {self._error}", font=font_xs, fill=ERROR)
            render_key_hints(c, img, [("ESC", "Exit")], text_color=_t.muted)
            return

        if self.current_view == "detail":
            self._render_detail(c, img, content_top, content_h, w, font_sm, font_xs, _t)
        else:
            self._render_list(c, img, content_top, content_h, w, font_sm, font_xs, status, _t)

    def _render_list(
        self,
        c: "ScaledDraw",
        img,
        content_top: int,
        content_h: int,
        w: int,
        font_sm,
        font_xs,
        status: str,
        _t: Theme,
    ) -> None:
        clients = self._sorted_clients()

        if not clients:
            c.text(
                (_PAD_X, content_top + 8),
                status if self._running else "No clients found",
                font=font_xs,
                fill=WARNING if self._running else _t.muted,
            )
        else:
            assert self._table is not None
            self._table.rows = [
                [
                    c["mac"][-8:],
                    (c["essid"] or c["bssid"][-8:])[:13],
                    str(c["power"]),
                    str(c["packets"]),
                ]
                for c in clients
            ]
            self._table.selected_index = self._selected
            self._clamp_table_scroll(content_h)
            self._table.render(
                c, img,
                rect=(0, content_top, w, content_h),
            )

        sort_label = "Pkts" if self._sort_mode == "packets" else "Probes"
        c.text((w - 40, _HEADER_H + 2), f"[{sort_label}]", font=font_xs, fill=_t.accent)

        render_action_bar(c, img, ["Detail", "Sort"], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)   # keys 4, 5

    def _render_detail(
        self,
        c: "ScaledDraw",
        img,
        content_top: int,
        content_h: int,
        w: int,
        font_sm,
        font_xs,
        _t: Theme,
    ) -> None:
        clients = self._sorted_clients()
        if not clients or self._selected >= len(clients):
            c.text((_PAD_X, content_top + 4), "No client selected", font=font_xs, fill=_t.muted)
            render_key_hints(c, img, [("OK", "Back"), ("ESC", "Exit")], text_color=_t.muted)
            return

        cli = clients[self._selected]
        y = content_top + 2

        c.text((_PAD_X, y), f"MAC: {cli['mac']}", font=font_xs, fill=_t.fg)
        y += 14
        vendor = cli["vendor"] or "Unknown"
        c.text((_PAD_X, y), f"Vendor: {vendor}", font=font_xs, fill=_t.muted)
        y += 14
        c.text((_PAD_X, y), f"Pwr: {cli['power']} dBm   Pkts: {cli['packets']}", font=font_xs, fill=_t.muted)
        y += 14

        if cli["essid"]:
            c.text((_PAD_X, y), f"AP: {cli['essid'][:20]}", font=font_xs, fill=_t.accent)
            y += 14
        if cli["bssid"]:
            c.text((_PAD_X, y), f"BSSID: {cli['bssid']}", font=font_xs, fill=_t.muted)
            y += 14

        probes = cli["probes"]
        c.text((_PAD_X, y), f"Probes ({len(probes)}):", font=font_xs, fill=_t.accent)
        y += 12
        visible = probes[self._detail_scroll: self._detail_scroll + 3]
        for probe in visible:
            c.text((_PAD_X + 4, y), probe[:30], font=font_xs, fill=WARNING)
            y += 12

        render_key_hints(c, img, [("OK", "Back"), ("▲▼", "Scroll"), ("ESC", "Exit")], text_color=_t.muted)

    def on_key(self, ctx: "FlintContext", key: str) -> str | None:
        if self._gate.blocked:
            return self._gate.on_key(ctx, key)
        clients = self._sorted_clients()
        if key == KEY1 and self.current_view == "list":   # slot 1 mirrors OK (Detail)
            key = "OK"

        if key == "OK":
            if self.current_view == "detail":
                self._nav_pop()
            elif clients and 0 <= self._selected < len(clients):
                self._nav_push("detail")
                self._detail_scroll = 0

        elif key == "BACK":
            return self._nav_pop()

        elif key == KEY2 and self.current_view == "list":
            idx = _SORT_MODES.index(self._sort_mode)
            self._sort_mode = _SORT_MODES[(idx + 1) % len(_SORT_MODES)]

        elif key == "UP":
            if self.current_view == "detail":
                self._detail_scroll = max(0, self._detail_scroll - 1)
            else:
                self._selected = max(0, self._selected - 1)

        elif key == "DOWN":
            if self.current_view == "detail":
                with self._lock:
                    cli = clients[self._selected] if self._selected < len(clients) else None
                if cli:
                    max_ds = max(0, len(cli["probes"]) - 3)
                    self._detail_scroll = min(self._detail_scroll + 1, max_ds)
            else:
                max_sel = max(0, len(clients) - 1)
                self._selected = min(self._selected + 1, max_sel)
        return None
