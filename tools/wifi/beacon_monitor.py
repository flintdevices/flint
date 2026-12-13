from __future__ import annotations
import threading
import time
from typing import Any, Callable


from flint.core.prefs import PrefsStore
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import ERROR, INFO
from flint.ui.key_hints import render_key_hints
from flint.ui.monitor_source_gate import MonitorSourceGate
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from pixie.screens.param_screen import ParamDef
from pixie.widgets import ScrollableTable, ROW_H
from tools.wifi._iface import enter_monitor_mode, exit_monitor_mode, run_onboard_channel_sweep

_HEADER_H = HEADER_H  # ADR-0020: tracks the draw_tool_header strip height
_PAD_X = 4
_PAD_Y = 2
_ROW_H = ROW_H  # tracks pixie.widgets.scrollable_table's row height

_COL_HEADERS = ["SSID", "BSSID", "CH", "RSSI"]
# BSSID column width derived from the live font instead of a flat pixel
# literal tuned against the old 9px font — at 12px (ADR-0020) a fixed-format
# BSSID ("AA:BB:CC:DD:EE:FF", 17 chars) no longer fit in 110px and bled into
# the CH column.
_BSSID_W = int(_default_font(Theme().font_size_xs).getlength("AA:BB:CC:DD:EE:FF")) + 8
_COL_WIDTHS  = [110,    _BSSID_W, 24,   40]


@flint_tool
class BeaconMonitor:
    id = "beacon_monitor"
    name = "BEACON MONITOR"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    help_text = """\
Passively monitors 802.11 beacon frames and lists nearby APs.

# Controls
OK      Start / stop
▲▼      Scroll
ESC     Exit
"""

    cli_params: list[ParamDef] = []

    def __init__(self) -> None:
        self._gate = MonitorSourceGate()
        self._running = False
        self._error: str | None = None
        self._beacons: list[dict] = []
        self._scroll_offset = 0
        self._ctx: Any = None
        self._iface: str = ""
        self._stop_event = threading.Event()
        self._worker_thread: threading.Thread | None = None
        self._table: ScrollableTable | None = None

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if self._running:
            emit({"type": "line", "text": "beacon monitor is already running"})
            return

        self._ctx = ctx
        if not self._iface:
            ifaces = ctx.hal.sys_net_interfaces() or []
            self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0] if ifaces else "wlan0")
        self._error = None
        self._stop_event = threading.Event()
        self._start_scan()
        emit({"type": "line", "text": f"beacon monitor started on {self._iface}"})

        reported = 0
        while self._running and not should_stop():
            beacons = self._beacons
            for ap in beacons[reported:]:
                emit({"type": "line",
                      "text": f"beacon: {ap.get('ssid') or '<hidden>'} "
                              f"{ap.get('bssid')} ch{ap.get('channel')} {ap.get('rssi')}dBm"})
            reported = len(beacons)
            time.sleep(0.5)

        self._stop_event.set()
        self._running = False
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=8.0)
        self._worker_thread = None
        if self._error:
            emit({"type": "line", "text": f"error: {self._error}"})
        emit({"type": "result", "data": {"beacons": list(self._beacons)}})

    def init(self, ctx: Any) -> None:
        self._gate.check(ctx)
        self._ctx = ctx
        self._running = False
        self._error = None
        self._beacons = []
        self._scroll_offset = 0
        self._stop_event = threading.Event()
        self._table = None
        ifaces = ctx.hal.sys_net_interfaces() or []
        self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0] if ifaces else "wlan0")
        self._start_scan()

    def deinit(self, ctx: Any) -> None:
        self._stop_event.set()
        self._running = False
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=8.0)
        self._worker_thread = None
        self._ctx = None

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self._gate.blocked:
            return self._gate.on_key(ctx, key)
        if key == "OK":
            if self._running:
                self._stop_event.set()
                self._running = False
            else:
                if self._worker_thread and self._worker_thread.is_alive():
                    return None
                self._error = None
                self._stop_event = threading.Event()
                self._start_scan()
        elif key in ("UP", "DOWN"):
            if self._table:
                self._table.on_key(key)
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

        draw_tool_header(c, img, "BEACON MONITOR", title_color=_t.accent, bg_color=_t.status_bg)

        status_color = INFO if self._running else _t.muted
        status_text = "LIVE" if self._running else "IDLE"
        c.text((w - 30, 3), status_text, font=font_sm, fill=status_color)

        if self._error:
            c.text((_PAD_X, _HEADER_H + 8), f"ERR: {self._error[:44]}", font=font_xs, fill=ERROR)
            render_key_hints(c, img, [("OK", "Retry"), ("ESC", "Exit")], text_color=_t.muted)
            return

        content_top = _HEADER_H + _PAD_Y
        content_bottom = h - 14 - _PAD_Y
        content_h = content_bottom - content_top

        if not self._beacons:
            msg = "Scanning..." if self._running else "No beacons"
            c.text((_PAD_X, content_top + 8), msg, font=font_xs, fill=_t.muted)
        else:
            rows = [
                [
                    ap.get("ssid", "")[:14],
                    ap.get("bssid", ""),
                    str(ap.get("channel", "")),
                    str(ap.get("rssi", "")),
                ]
                for ap in self._beacons
            ]
            if self._table is None:
                self._table = ScrollableTable(
                    columns=_COL_HEADERS,
                    col_widths=_COL_WIDTHS,
                    rows=rows,
                )
            else:
                self._table.rows = rows

            table_rect = (_PAD_X, content_top, w - _PAD_X, content_h)
            self._table.render(c, img, table_rect)

        hint = [("OK", "Stop"), ("ESC", "Exit")] if self._running else [("OK", "Scan"), ("ESC", "Exit")]
        render_key_hints(c, img, hint, text_color=_t.muted)

    # ------------------------------------------------------------------

    def _start_scan(self) -> None:
        self._running = True
        self._worker_thread = threading.Thread(target=self._worker, daemon=True)
        self._worker_thread.start()

    def _worker(self) -> None:
        ctx = self._ctx
        stop_event = self._stop_event
        mon_iface = None
        seen: dict[str, dict] = {}

        def on_beacon(ap: dict) -> None:
            key = ap.get("bssid", "")
            seen[key] = ap
            self._beacons = list(seen.values())

        try:
            if not self._iface:
                self._error = "No wlan interface"
                return
            mon_iface = enter_monitor_mode(ctx, self._iface)

            def on_hop_error(exc: Exception) -> None:
                self._error = f"Channel hop: {exc}"
                stop_event.set()
                self._running = False

            if PrefsStore.load().monitor_source == "onboard":
                def sniff_window(window_stop: Callable[[], bool], timeout: float) -> None:
                    ctx.hal.wifi_sniff_beacons(
                        mon_iface,
                        on_beacon,
                        window_stop,
                        timeout=timeout,
                    )

                run_onboard_channel_sweep(ctx, sniff_window, stop_event.is_set, on_hop_error)
            else:
                ctx.hal.wifi_sniff_beacons(
                    mon_iface,
                    on_beacon,
                    stop_event.is_set,
                )
        except Exception as e:
            self._error = str(e)
        finally:
            self._running = False
            if mon_iface is not None and ctx is not None:
                try:
                    exit_monitor_mode(ctx, mon_iface)
                except Exception:
                    pass
