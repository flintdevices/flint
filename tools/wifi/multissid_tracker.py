from __future__ import annotations
from flint.core.i18n import N_, tr
import json
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable


from flint.core.nav_mixin import NavigationMixin
from flint.core.paths import flint_home
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import ERROR, INFO, SUCCESS, WARNING
from flint.ui.key_hints import render_action_bar, render_key_hints, HINT_H
from pixie.widgets import ROW_H
from flint.ui.primitives import draw_tool_header, HEADER_H
from pixie.keys import KEY1, KEY2
from flint.ui.theme import Theme
from flint.ui.monitor_source_gate import MonitorSourceGate
from pixie.screens.list_menu_screen import ListMenuScreen, ListItem
from pixie.screens.param_screen import ParamDef
from tools.wifi._chanhop import channel_hop_loop
from tools.wifi._iface import enter_monitor_mode, exit_monitor_mode

_LOOT_DIR = str(flint_home() / "loot" / "MultiSSIDTracker")

_MULTISSID_THRESHOLD = 3  # Marauder: MULTISSID_THRESHOLD = 3

_HEADER_H = HEADER_H
_FOOTER_H = HINT_H  # ADR-0020: tracks render_key_hints' footer height
_PAD_X = 4
_PAD_Y = 2
_ROW_H = ROW_H  # tracks pixie.widgets.scrollable_table's row height


@flint_tool
class MultiSSIDTracker(NavigationMixin):
    id = "multissid_tracker"
    name = N_('MULTI-SSID')
    category = N_('WiFi')
    icon = chr(0xF1EB)  # fa-wifi
    help_text = N_('Tracks clients across multiple SSIDs simultaneously.\n\n# Controls\nOK / 4  Start / stop\n5       Export to CSV\n▲▼      Scroll\nESC     Exit\n')

    cli_params: list[ParamDef] = []

    def __init__(self) -> None:
        self._gate = MonitorSourceGate()
        self._lock = threading.Lock()
        self._probes: dict[str, set[str]] = {}    # mac → set of SSIDs
        self._signal: dict[str, int] = {}          # mac → last rssi
        self._confirmed: set[str] = set()          # MACs at threshold
        self._running = False
        self._error: str | None = None
        self._ctx: Any = None
        self._mon_iface: str | None = None
        self._worker_thread: threading.Thread | None = None
        self._iface: str = ""
        self._selected_idx = 0
        self._detail_scroll = 0
        self._export_msg: str | None = None
        self._list_screen: ListMenuScreen = ListMenuScreen(items=[], on_select=self._on_device_select)

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if self._running:
            emit({"type": "line", "text": "multissid tracker is already running"})
            return

        self._ctx = ctx
        if not self._iface:
            ifaces = ctx.hal.sys_net_interfaces() or []
            self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0] if ifaces else "wlan0")

        self._toggle_capture()
        if self._error:
            emit({"type": "line", "text": f"error: {self._error}"})
            return
        emit({"type": "line", "text": f"multissid tracker started on {self._iface}"})

        reported_confirmed: set[str] = set()
        while self._running and not should_stop():
            with self._lock:
                confirmed_now = set(self._confirmed)
            for mac in confirmed_now - reported_confirmed:
                emit({"type": "line", "text": f"confirmed multi-ssid client: {mac}"})
            reported_confirmed = confirmed_now
            time.sleep(0.5)

        if self._running:
            self._toggle_capture()
        if self._error:
            emit({"type": "line", "text": f"error: {self._error}"})

        with self._lock:
            devices = [
                {
                    "mac": mac,
                    "ssids": sorted(ssids),
                    "ssid_count": len(ssids),
                    "rssi": self._signal.get(mac),
                    "confirmed": mac in self._confirmed,
                }
                for mac, ssids in self._probes.items()
            ]
        emit({"type": "result", "data": {"devices": devices}})

    # ------------------------------------------------------------------
    # Tool contract
    # ------------------------------------------------------------------

    def init(self, ctx: Any) -> None:
        self._gate.check(ctx)
        self._ctx = ctx
        self._running = False
        self._error = None
        self._export_msg = None
        self._nav_init("devices")
        ifaces = ctx.hal.sys_net_interfaces() or []
        self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0] if ifaces else "wlan0")

    def deinit(self, ctx: Any) -> None:
        self._running = False
        if self._worker_thread is not None and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=8.0)
        self._worker_thread = None
        if self._mon_iface is not None:
            try:
                exit_monitor_mode(ctx, self._mon_iface)
            except Exception:
                pass
            self._mon_iface = None
        self._ctx = None

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        if self._gate.blocked:
            self._gate.render(c, img, theme or Theme())
            return
        _t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        self._render_header(c, img, w, _t)

        if self.current_view == "detail":
            self._render_detail(c, img, _t)
        else:
            self._render_devices(c, img, _t)

        if self._export_msg:
            font = _default_font(_t.font_size_xs)
            c.text((_PAD_X, _HEADER_H + _PAD_Y), self._export_msg[:40],
                      fill=SUCCESS, font=font)

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self._gate.blocked:
            return self._gate.on_key(ctx, key)
        if key == "OK" and self.current_view == "devices" and self._list_screen._items:
            self._list_screen.on_key(key)
            return None
        # Slot 1 mirrors OK (Start/Stop) so the primary action stays visible
        # in the positional footer; slot 2 exports (ADR-0022).
        if key in ("OK", KEY1):
            self._toggle_capture()
        elif key == KEY2:
            self._do_export()
        elif key == "LEFT" and self.current_view == "detail":
            self._nav_pop()
        elif key == "BACK":
            return self._nav_pop()
        elif self.current_view == "devices":
            self._list_screen.on_key(key)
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
            if not self._iface:
                self._error = "No wlan interface"
                self._running = False
                return
            self._worker_thread = threading.Thread(target=self._sniff_worker, args=(self._iface,), daemon=True)
            self._worker_thread.start()

    def _sniff_worker(self, iface: str) -> None:
        self._mon_iface = None
        try:
            self._mon_iface = enter_monitor_mode(self._ctx, iface)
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
                    exit_monitor_mode(self._ctx, self._mon_iface)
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
        self._rebuild_list()

    def _on_device_select(self, idx: int) -> None:
        self._selected_idx = idx
        self._nav_push("detail")
        self._detail_scroll = 0

    def _rebuild_list(self) -> None:
        with self._lock:
            rows = sorted(
                self._probes.items(),
                key=lambda kv: len(kv[1]),
                reverse=True,
            )
            confirmed = set(self._confirmed)
        self._list_screen = ListMenuScreen(
            items=[
                ListItem(
                    label=mac[-11:],
                    sublabel=(", ".join(sorted(ssids))[:32] or tr('<hidden>')),
                    badge="!" if mac in confirmed else None,
                )
                for mac, ssids in rows
            ],
            on_select=self._on_device_select,
        )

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
            self._export_msg = tr("Saved: {filename}").format(filename=fname[:30])
        except Exception as e:
            self._export_msg = tr("ERR: {error}").format(error=str(e)[:36])

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def _render_header(self, c: ScaledDraw, img, w: int, _t: Theme) -> None:
        draw_tool_header(c, img, tr('MULTI-SSID'), title_color=_t.accent, bg_color=_t.status_bg)
        font = _default_font(_t.font_size_sm)
        with self._lock:
            total = len(self._probes)
            confirmed = len(self._confirmed)
        status_color = INFO if self._running else _t.muted
        status = tr('RUN') if self._running else tr('IDLE')
        summary = f"{total} dev  {confirmed}!  {status}"
        c.text((w - 100, 4), summary, fill=status_color, font=font)

    def _render_devices(self, c: ScaledDraw, img, _t: Theme) -> None:
        font = _default_font(_t.font_size_xs)
        content_top = _HEADER_H + _PAD_Y

        if self._error:
            c.text((_PAD_X, content_top + 4), tr('ERR: {value_0}').format(value_0=self._error), fill=ERROR, font=font)
            render_key_hints(c, img, [("OK", tr('Retry')), ("ESC", tr('Exit'))], text_color=_t.muted)
            return

        if not self._list_screen._items:
            msg = tr('OK: start capture') if not self._running else tr('Scanning probes...')
            color = _t.muted if not self._running else WARNING
            c.text((_PAD_X, content_top + 20), msg, fill=color, font=font)
            c.text((_PAD_X, content_top + 36),
                      tr('Alert at {_MULTISSID_THRESHOLD}+ SSIDs').format(_MULTISSID_THRESHOLD=_MULTISSID_THRESHOLD), fill=_t.muted, font=font)
            render_action_bar(c, img, [tr('Start'), tr('Export')], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)
            return

        # Same slots as the empty state, so Export stays visible (ADR-0022).
        self._list_screen.actions = ["Stop" if self._running else "Start", "Export"]
        self._list_screen.render(c, img, _t)

    def _render_detail(self, c: ScaledDraw, img, _t: Theme) -> None:
        font_sm = _default_font(_t.font_size_sm)
        font_xs = _default_font(_t.font_size_xs)
        content_top = _HEADER_H + _PAD_Y

        with self._lock:
            rows = sorted(
                self._probes.items(), key=lambda kv: len(kv[1]), reverse=True
            )
            confirmed = self._confirmed

        if not rows or self._selected_idx >= len(rows):
            c.text((_PAD_X, content_top + 8), tr('No device selected'),
                      fill=_t.muted, font=font_xs)
            render_key_hints(c, img, [("◀", tr('Back'))], text_color=_t.muted)
            return

        mac, ssids = rows[self._selected_idx]
        rssi = self._signal.get(mac)
        rssi_str = f"{rssi} dBm" if rssi is not None else "n/a"
        is_confirmed = mac in confirmed
        ssid_list = sorted(ssids)

        y = content_top + 2
        mac_color = WARNING if is_confirmed else _t.accent
        c.text((_PAD_X, y), mac, fill=mac_color, font=font_sm)
        y += _ROW_H

        status_str = f"RSSI:{rssi_str}  SSIDs:{len(ssid_list)}"
        if is_confirmed:
            status_str += "  [ALERT]"
        c.text((_PAD_X, y), status_str, fill=_t.muted, font=font_xs)
        y += _ROW_H
        c.line([(_PAD_X, y), (img.width - _PAD_X, y)], fill=_t.muted)
        y += 4

        rows_avail = (img.height - _FOOTER_H - y) // _ROW_H
        visible = ssid_list[self._detail_scroll:self._detail_scroll + rows_avail]
        for ssid in visible:
            label = ssid if ssid else tr('<hidden>')
            c.text((_PAD_X + 4, y), label[:36], fill=_t.fg, font=font_xs)
            y += _ROW_H

        render_key_hints(c, img, [("◀", tr('Back')), ("▲▼", tr('Scroll'))], text_color=_t.muted)
