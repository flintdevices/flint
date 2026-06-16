import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image

from flint.core.nav_mixin import NavigationMixin
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.display.theme import (
    BG_SECONDARY, CYAN_500, ERROR, INFO, STONE_700,
    SUCCESS, TEXT_MUTED, TEXT_PRIMARY, TEXT_SECONDARY, VOID, WARNING,
    load_font,
)
from flint.ui.key_hints import render_key_hints
from flint.ui.widgets import ScrollableTable
from tools.wifi._chanhop import channel_hop_loop

_LOOT_DIR = str(Path.home() / "flint" / "loot" / "MultiSSIDTracker")

_MULTISSID_THRESHOLD = 3  # Marauder: MULTISSID_THRESHOLD = 3

_HEADER_H = 18
_FOOTER_H = 14
_PAD_X = 4
_PAD_Y = 2
_ROW_H = 14

_COL_HEADERS = ["MAC", "SSIDs", "!"]
_COL_WIDTHS = [88, 188, 20]


@flint_tool
class MultiSSIDTracker(NavigationMixin):
    id = "multissid_tracker"
    name = "MULTI-SSID"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._probes: dict[str, set[str]] = {}    # mac → set of SSIDs
        self._signal: dict[str, int] = {}          # mac → last rssi
        self._confirmed: set[str] = set()          # MACs at threshold
        self._running = False
        self._error: str | None = None
        self._ctx: Any = None
        self._mon_iface: str | None = None
        self._selected_idx = 0
        self._detail_scroll = 0
        self._export_msg: str | None = None
        self._table = ScrollableTable(
            columns=_COL_HEADERS,
            col_widths=_COL_WIDTHS,
        )

    # ------------------------------------------------------------------
    # Tool contract
    # ------------------------------------------------------------------

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._running = False
        self._error = None
        self._export_msg = None
        self._nav_init("devices")

    def deinit(self, ctx: Any) -> None:
        self._running = False
        if self._mon_iface is not None:
            try:
                ctx.hal.wifi_disable_monitor_mode(self._mon_iface)
            except Exception:
                pass
            self._mon_iface = None

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        w, h = img.width, img.height
        draw.rectangle([(0, 0), (w, h)], fill=VOID)
        self._render_header(draw, w)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)

        if self.current_view == "detail":
            self._render_detail(draw, img)
        else:
            self._render_devices(draw, img)

        if self._export_msg:
            font = load_font("xs")
            draw.text((_PAD_X, _HEADER_H + _PAD_Y), self._export_msg[:40],
                      fill=SUCCESS, font=font)

    def on_key(self, ctx: Any, key: str) -> str | None:
        if key in ("KEY1", "TAB"):
            self._toggle_capture()
        elif key in ("KEY2", "F2"):
            self._do_export()
        elif key in ("OK", "RIGHT") and self.current_view == "devices":
            self._nav_push("detail")
            self._detail_scroll = 0
        elif key == "LEFT" and self.current_view == "detail":
            self._nav_pop()
        elif key == "BACK":
            return self._nav_pop()
        elif self.current_view == "devices":
            if key == "UP":
                self._selected_idx = max(0, self._selected_idx - 1)
                self._table.on_key("UP")
            elif key == "DOWN":
                with self._lock:
                    max_idx = max(0, len(self._probes) - 1)
                self._selected_idx = min(self._selected_idx + 1, max_idx)
                self._table.on_key("DOWN")
        elif self.current_view == "detail":
            if key == "UP":
                self._detail_scroll = max(0, self._detail_scroll - 1)
            elif key == "DOWN":
                self._detail_scroll += 1
        return None

    # ------------------------------------------------------------------
    # Capture
    # ------------------------------------------------------------------

    def _toggle_capture(self) -> None:
        if self._running:
            self._running = False
        else:
            self._running = True
            self._error = None
            ifaces = self._ctx.hal.sys_net_interfaces() or []
            wlan = next((i for i in ifaces if i.startswith("wlan")), None)
            if not wlan:
                self._error = "No wlan interface"
                self._running = False
                return
            threading.Thread(target=self._sniff_worker, args=(wlan,), daemon=True).start()

    def _sniff_worker(self, iface: str) -> None:
        self._mon_iface = None
        try:
            self._mon_iface = self._ctx.hal.wifi_monitor_mode(iface)
            threading.Thread(
                target=channel_hop_loop,
                args=(self._ctx, self._mon_iface, lambda: self._running),
                daemon=True,
            ).start()
            self._ctx.hal.wifi_sniff_probes(self._mon_iface, self._on_probe, lambda: not self._running)
        except Exception as e:
            self._error = str(e)[:48]
        finally:
            self._running = False
            if self._mon_iface is not None:
                try:
                    self._ctx.hal.wifi_disable_monitor_mode(self._mon_iface)
                except Exception:
                    pass
                self._mon_iface = None

    def _on_probe(self, mac: str, ssid: str, rssi: "int | None") -> None:
        with self._lock:
            if mac not in self._probes:
                self._probes[mac] = set()
            if ssid:
                self._probes[mac].add(ssid)
            if rssi is not None:
                self._signal[mac] = rssi
            if len(self._probes[mac]) >= _MULTISSID_THRESHOLD:
                self._confirmed.add(mac)
        self._refresh_table()

    def _refresh_table(self) -> None:
        with self._lock:
            rows = sorted(
                self._probes.items(),
                key=lambda kv: len(kv[1]),
                reverse=True,
            )
            confirmed = self._confirmed
        self._table.rows = [
            [
                mac[-8:],
                ", ".join(sorted(ssids))[:24] or "<hidden>",
                "!" if mac in confirmed else "",
            ]
            for mac, ssids in rows
        ]

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def _export_loot(self) -> str:
        import os
        os.makedirs(_LOOT_DIR, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        fname = f"multissid_{ts}.json"
        with self._lock:
            devices = [
                {
                    "mac": mac,
                    "ssids": sorted(ssids),
                    "ssid_count": len(ssids),
                    "rssi": self._signal.get(mac),
                    "confirmed": mac in self._confirmed,
                }
                for mac, ssids in sorted(
                    self._probes.items(), key=lambda kv: len(kv[1]), reverse=True
                )
            ]
        data = {
            "timestamp": ts,
            "total_devices": len(devices),
            "confirmed_devices": sum(1 for d in devices if d["confirmed"]),
            "threshold": _MULTISSID_THRESHOLD,
            "devices": devices,
        }
        with open(str(Path(_LOOT_DIR) / fname), "w") as fh:
            json.dump(data, fh, indent=2)
        return fname

    def _do_export(self) -> None:
        try:
            fname = self._export_loot()
            self._export_msg = f"Saved: {fname[:30]}"
        except Exception as e:
            self._export_msg = f"ERR: {str(e)[:36]}"

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def _render_header(self, draw: ScaledDraw, w: int) -> None:
        font = load_font("sm")
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        draw.text((_PAD_X, 4), "MULTI-SSID", fill=CYAN_500, font=font)
        with self._lock:
            total = len(self._probes)
            confirmed = len(self._confirmed)
        status_color = INFO if self._running else TEXT_MUTED
        status = "RUN" if self._running else "IDLE"
        summary = f"{total} dev  {confirmed}!  {status}"
        draw.text((w - 100, 4), summary, fill=status_color, font=font)

    def _render_devices(self, draw: ScaledDraw, img: Image.Image) -> None:
        font = load_font("xs")
        content_top = _HEADER_H + _PAD_Y
        content_bottom = img.height - _FOOTER_H - _PAD_Y

        if self._error:
            draw.text((_PAD_X, content_top + 4), f"ERR: {self._error}", fill=ERROR, font=font)
            render_key_hints(draw, img, [("TAB", "Retry"), ("BACK", "Exit")])
            return

        if not self._table.rows:
            msg = "TAB: start capture" if not self._running else "Scanning probes..."
            color = TEXT_MUTED if not self._running else WARNING
            draw.text((_PAD_X, content_top + 20), msg, fill=color, font=font)
            draw.text((_PAD_X, content_top + 36),
                      f"Alert at {_MULTISSID_THRESHOLD}+ SSIDs", fill=TEXT_MUTED, font=font)
            render_key_hints(draw, img, [("TAB", "Start"), ("F2", "Export")])
            return

        rect = (0, content_top, img.width, content_bottom)
        self._table.render(draw, img, rect)

        hints = [
            ("TAB", "Stop" if self._running else "Start"),
            ("F2", "Export"),
            ("▶", "Detail"),
        ]
        render_key_hints(draw, img, hints)

    def _render_detail(self, draw: ScaledDraw, img: Image.Image) -> None:
        font_sm = load_font("sm")
        font_xs = load_font("xs")
        content_top = _HEADER_H + _PAD_Y

        with self._lock:
            rows = sorted(
                self._probes.items(), key=lambda kv: len(kv[1]), reverse=True
            )
            confirmed = self._confirmed

        if not rows or self._selected_idx >= len(rows):
            draw.text((_PAD_X, content_top + 8), "No device selected",
                      fill=TEXT_MUTED, font=font_xs)
            render_key_hints(draw, img, [("◀", "Back")])
            return

        mac, ssids = rows[self._selected_idx]
        rssi = self._signal.get(mac)
        rssi_str = f"{rssi} dBm" if rssi is not None else "n/a"
        is_confirmed = mac in confirmed
        ssid_list = sorted(ssids)

        y = content_top + 2
        mac_color = WARNING if is_confirmed else CYAN_500
        draw.text((_PAD_X, y), mac, fill=mac_color, font=font_sm)
        y += _ROW_H

        status_str = f"RSSI:{rssi_str}  SSIDs:{len(ssid_list)}"
        if is_confirmed:
            status_str += "  [ALERT]"
        draw.text((_PAD_X, y), status_str, fill=TEXT_SECONDARY, font=font_xs)
        y += _ROW_H
        draw.line([(_PAD_X, y), (img.width - _PAD_X, y)], fill=STONE_700)
        y += 4

        rows_avail = (img.height - _FOOTER_H - y) // _ROW_H
        visible = ssid_list[self._detail_scroll:self._detail_scroll + rows_avail]
        for ssid in visible:
            label = ssid if ssid else "<hidden>"
            draw.text((_PAD_X + 4, y), label[:36], fill=TEXT_PRIMARY, font=font_xs)
            y += _ROW_H

        render_key_hints(draw, img, [("◀", "Back"), ("▲▼", "Scroll")])
