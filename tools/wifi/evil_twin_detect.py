from __future__ import annotations
import json
import threading
import time
from pathlib import Path
from typing import Any, Callable


from flint.core.prefs import PrefsStore
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import WARNING, ERROR
from flint.ui.key_hints import render_key_hints
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from flint.ui.monitor_source_gate import MonitorSourceGate
from pixie.screens.param_screen import ParamDef
from pixie.widgets import ScrollableTable, ROW_H
from tools.wifi._iface import (
    enter_monitor_mode,
    exit_monitor_mode,
    monitor_source_ready,
    run_onboard_channel_sweep,
)

_ASSETS = Path(__file__).parent / "assets"

_HEADER_H = HEADER_H  # ADR-0020: tracks the draw_tool_header strip height
_PAD_X = 4
_PAD_Y = 2
_ROW_H = ROW_H  # ADR-0020: tracks pixie.widgets.scrollable_table's row height

_COL_HEADERS = ["TYPE", "SSID", "BSSID", "CH"]
# BSSID column width derived from the live font instead of a flat pixel
# literal tuned against the old 9px font — at 12px (ADR-0020) a fixed-format
# BSSID ("AA:BB:CC:DD:EE:FF", 17 chars) no longer fit in 104px and bled into
# the CH column.
_BSSID_W = int(_default_font(Theme().font_size_xs).getlength("AA:BB:CC:DD:EE:FF")) + 8
_COL_WIDTHS  = [72,     90,     _BSSID_W, 24]

# Pre-load OUI table: {normalized_oui_str: {"vendor": str, "flags": str}}
def _load_oui_table() -> dict[str, dict]:
    try:
        entries = json.loads((_ASSETS / "suspicious_ouis.json").read_text())
        return {e["oui"].upper().replace("-", ":"): e for e in entries}
    except Exception:
        return {}

_OUI_TABLE: dict[str, dict] = _load_oui_table()


def _bssid_oui(bssid: str) -> str:
    """Return the OUI portion of a BSSID in 00:11:22 form."""
    parts = bssid.upper().replace("-", ":").split(":")
    return ":".join(parts[:3]) if len(parts) >= 3 else ""


@flint_tool
class EvilTwinDetect:
    id = "evil_twin_detect"
    name = "EVIL TWIN DETECT"
    category = "WiFi"
    icon = chr(0xF071)  # fa-triangle-exclamation
    help_text = """\
Detects rogue APs impersonating known networks.

# Controls
OK      Start / stop scan
ESC     Exit
"""

    cli_params: list[ParamDef] = []

    def __init__(self) -> None:
        self._gate = MonitorSourceGate()
        self._running = False
        self._error: str | None = None
        self._threats: list[dict] = []
        # ssid -> set of bssids seen
        self._seen_ssids: dict[str, set[str]] = {}
        self._stop_event = threading.Event()
        self._table: ScrollableTable | None = None
        self._ctx: Any = None
        self._worker_thread: threading.Thread | None = None

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if self._running:
            emit({"type": "line", "text": "evil twin detect already running"})
            return
        if not monitor_source_ready(ctx):
            emit({"type": "line", "text": "monitor mode not available on this device"})
            emit({"type": "result", "data": {"error": "monitor mode not available"}})
            return

        self._ctx = ctx
        self._error = None
        self._threats = []
        self._seen_ssids = {}
        self._table = None
        self._stop_event = threading.Event()
        ifaces = ctx.hal.sys_net_interfaces() or ["wlan0mon"]
        self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0])
        self._running = True
        self._worker_thread = threading.Thread(target=self._worker, daemon=True)
        self._worker_thread.start()
        emit({"type": "line", "text": f"evil twin detect starting on {self._iface}"})

        reported = 0
        while self._running and not should_stop():
            if len(self._threats) > reported:
                for threat in self._threats[reported:]:
                    emit({"type": "line",
                          "text": f"{threat['type']} ssid={threat['ssid']} bssid={threat['bssid']}"})
                reported = len(self._threats)
            time.sleep(0.5)

        self._stop_event.set()
        self._running = False
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=8.0)
        self._worker_thread = None

        if self._error:
            emit({"type": "line", "text": f"error: {self._error}"})
        emit({"type": "result", "data": {"threats": self._threats}})

    def init(self, ctx: Any) -> None:
        self._gate.check(ctx)
        self._ctx = ctx
        self._running = True
        self._error = None
        self._threats = []
        self._seen_ssids = {}
        self._table = None
        self._stop_event = threading.Event()
        ifaces = ctx.hal.sys_net_interfaces() or ["wlan0mon"]
        self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0])
        self._worker_thread = threading.Thread(target=self._worker, daemon=True)
        self._worker_thread.start()

    def deinit(self, ctx: Any) -> None:
        self._stop_event.set()
        self._running = False
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=8.0)
        self._worker_thread = None
        self._ctx = None

    def _worker(self) -> None:
        ctx = self._ctx
        stop_event = self._stop_event
        try:
            self._iface = enter_monitor_mode(ctx, self._iface)

            def on_hop_error(exc: Exception) -> None:
                self._error = f"Channel hop: {exc}"
                stop_event.set()
                self._running = False

            if PrefsStore.load().monitor_source == "onboard":
                def sniff_window(window_stop: Callable[[], bool], timeout: float) -> None:
                    ctx.hal.wifi_sniff_beacons(
                        self._iface,
                        self._process_beacon,
                        window_stop,
                        timeout=timeout,
                    )

                run_onboard_channel_sweep(ctx, sniff_window, stop_event.is_set, on_hop_error)
            else:
                ctx.hal.wifi_sniff_beacons(
                    self._iface,
                    self._process_beacon,
                    stop_event.is_set,
                )
        except Exception as e:
            self._error = str(e)
        finally:
            try:
                exit_monitor_mode(ctx, self._iface)
            except Exception:
                pass
            self._running = False

    def _process_beacon(self, beacon: dict) -> None:
        ssid = beacon.get("ssid") or "[hidden]"
        bssid = (beacon.get("bssid") or "").upper()
        channel = beacon.get("channel", 0)
        rssi = beacon.get("rssi", -99)

        # Evil Twin: same SSID seen from a different BSSID
        if ssid != "[hidden]":
            known = self._seen_ssids.setdefault(ssid, set())
            if known and bssid not in known:
                # Only add a threat entry once per new BSSID for this SSID
                already = any(
                    t["type"] == "EVIL_TWIN" and t["ssid"] == ssid and t["bssid"] == bssid
                    for t in self._threats
                )
                if not already:
                    self._threats.append({
                        "type": "EVIL_TWIN",
                        "ssid": ssid,
                        "bssid": bssid,
                        "channel": channel,
                        "rssi": rssi,
                    })
                    self._table = None  # invalidate cached table
            known.add(bssid)

        # Pineapple / suspicious device: OUI match
        oui = _bssid_oui(bssid)
        if oui in _OUI_TABLE:
            entry = _OUI_TABLE[oui]
            flags = entry.get("flags", "always")
            already = any(
                t["type"] == "PINEAPPLE" and t["bssid"] == bssid
                for t in self._threats
            )
            if not already and flags == "always":
                self._threats.append({
                    "type": "PINEAPPLE",
                    "ssid": ssid,
                    "bssid": bssid,
                    "channel": channel,
                    "rssi": rssi,
                })
                self._table = None

    def _build_table(self) -> ScrollableTable:
        rows = [
            [t["type"], t["ssid"][:12], t["bssid"][:17], str(t["channel"])]
            for t in self._threats
        ]
        return ScrollableTable(
            columns=_COL_HEADERS,
            col_widths=_COL_WIDTHS,
            rows=rows,
        )

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self._gate.blocked:
            return self._gate.on_key(ctx, key)
        if key == "OK":
            if not self._running:
                self._running = True
                self._error = None
                self._threats = []
                self._seen_ssids = {}
                self._table = None
                self._stop_event = threading.Event()
                ifaces = ctx.hal.sys_net_interfaces() or ["wlan0mon"]
                self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0])
                threading.Thread(target=self._worker, daemon=True).start()
            else:
                self._stop_event.set()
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

        draw_tool_header(c, img, "EVIL TWIN DETECT", title_color=_t.accent, bg_color=_t.status_bg)

        # Status indicator
        count = len(self._threats)
        if self._running:
            status = "SCANNING..."
            status_color = _t.muted
        elif self._error:
            status = f"ERR: {self._error[:18]}"
            status_color = ERROR
        elif count:
            status = f"{count} THREAT{'S' if count != 1 else ''}"
            status_color = WARNING
        else:
            status = "CLEAN"
            status_color = _t.muted

        c.text((w - 80, 3), status, font=font_xs, fill=status_color)

        content_top = _HEADER_H + _PAD_Y

        if not self._threats:
            msg = "Scanning for threats..." if self._running else "No threats detected"
            c.text((_PAD_X, content_top + 20), msg, font=font_sm, fill=_t.muted)
        else:
            # Build or reuse table; rebuild when threats list changes
            if self._table is None:
                self._table = self._build_table()
            else:
                self._table.rows = [
                    [t["type"], t["ssid"][:12], t["bssid"][:17], str(t["channel"])]
                    for t in self._threats
                ]

            table_rect = (_PAD_X, content_top, w - _PAD_X, h - _ROW_H - _PAD_Y)
            self._table.render(c, img, table_rect)

        if self._running:
            hints = [("OK", "Stop"), ("ESC", "Exit")]
        else:
            hints = [("OK", "Rescan"), ("▲▼", "Scroll"), ("ESC", "Exit")]
        render_key_hints(c, img, hints=hints, text_color=_t.muted)
