from __future__ import annotations

import threading
from typing import Any

from flint.core.nav_mixin import NavigationMixin
from flint.core.prefs import PrefsStore
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import ERROR, SUCCESS, WARNING
from flint.ui.theme import Theme
from flint.ui.key_hints import ACTION_BAR_H, render_action_bar, render_key_hints
from pixie.keys import KEY1, KEY2, KEY3, KEY4
from pixie.widgets.modal import Modal
from pixie.widgets.scrollable_table import ScrollableTable
from pixie.text_entry import open_text_entry
from pixie.widgets.string_editor import StringEditor
from tools.wifi._firmware_view import FirmwareView
from tools.wifi._monitor_view import MonitorView

# AP table columns and widths (px) for _render_networks
_AP_COLUMNS  = ["SSID", "dBm", "SEC"]
_AP_COL_WIDTHS = [132, 50, 44]


@flint_tool
class WifiManagerTool(NavigationMixin):
    id = "wifi_manager"
    name = "Settings"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    help_text = """\
Connect to, disconnect from, and manage Wi-Fi networks.

# Controls — Status
OK      Toggle radio on/off
4       Radio on/off (same as OK)
5       Networks: join and scan
6       Monitor: source and adapters
7       Firmware: activate/restore nexmon
ESC     Exit

# Controls — Networks
▲▼      Navigate APs
OK      Connect / Disconnect
4       Join the selected network
5       Rescan
ESC     Back to Status

# Controls — Monitor
4       Toggle source: USB Dongle / Onboard (nexmon)
▲▼      Select an adapter
OK      Toggle monitor / managed
5       Detect adapters again
6       Firmware
ESC     Back to Status

# Controls — Firmware
OK      Activate nexmon firmware
4       Restore stock firmware (when active)
ESC     Back to Status

Turning the radio off also turns off onboard monitor mode.
"""

    _STATUS_ICON = chr(0xF1EB)  # fa-wifi

    def __init__(self) -> None:
        self._status: dict = {"enabled": False, "connected_ssid": None, "ip": None}
        self._aps: list[dict] = []
        self._ap_table: ScrollableTable | None = None
        self._scanning: bool = False
        self._scan_lock = threading.Lock()
        self._connecting: bool = False
        self._error: str | None = None
        self._cursor: int = 0
        self._editor: StringEditor | None = None
        self._modal: Modal | None = None
        self._pending_ap: dict | None = None
        self._ctx: Any = None
        self._icon_lock = threading.Lock()
        # Monitor/Firmware state — guarded by _monitor_lock
        self._monitor_lock = threading.Lock()
        self._monitor_source: str = ""
        self._monitor_iface: str = ""
        self._monitor_error: str | None = None
        self._monitor_source_pref: str = "dongle"
        self._fw_active: bool = False
        self._pending_reboot: bool = False
        self._monitor_on: bool = False
        self._interfaces: list[dict] = []
        self._probed: bool = False
        self._monitor_view = MonitorView()
        self._firmware_view = FirmwareView()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._scanning = False
        self._nav_init("status")
        self._monitor_view.reset()
        self._firmware_view.reset()
        with self._monitor_lock:
            self._probed = False
        self._start_probe(ctx)

    def _start_probe(self, ctx) -> None:
        if self._ctx is None or self._scanning:
            return
        self._scanning = True
        threading.Thread(target=self._probe_all, args=(ctx,), daemon=True).start()

    def _probe_all(self, ctx) -> None:
        try:
            status = ctx.hal.wifi_status()
            source = PrefsStore.load().monitor_source
            fw_active = bool(ctx.hal.wifi_nexmon_fw_active())
            pending = (
                False
                if fw_active
                else bool(ctx.hal.wifi_nexmon_activation_pending_reboot())
            )
            monitor_on = (
                bool(ctx.hal.wifi_nexmon_active())
                if (source == "onboard" and fw_active and status.get("enabled"))
                else False
            )
            if source == "onboard":
                monitor_iface = "wlan0" if fw_active else ""
                monitor_source = "Onboard (nexmon)" if fw_active else "UNAVAILABLE"
            else:
                iface = ctx.hal.wifi_monitor_iface()
                monitor_iface = iface or ""
                monitor_source = "USB Dongle" if iface else "UNAVAILABLE"
            interfaces = ctx.hal.wifi_interfaces()
            with self._monitor_lock:
                self._status = status
                self._monitor_source_pref = source
                self._fw_active = fw_active
                self._pending_reboot = pending
                self._monitor_on = monitor_on
                self._monitor_iface = monitor_iface
                self._monitor_source = monitor_source
                self._monitor_error = None
                self._interfaces = interfaces
                self._probed = True
        except Exception as e:
            with self._monitor_lock:
                self._monitor_error = str(e)
                self._probed = True
        finally:
            self._scanning = False
            self._sync_icon(ctx)

    def _snapshot(self) -> dict:
        with self._monitor_lock:
            return {
                "status": self._status,
                "source_pref": self._monitor_source_pref,
                "fw_active": self._fw_active,
                "pending_reboot": self._pending_reboot,
                "monitor_on": self._monitor_on,
                "monitor_iface": self._monitor_iface,
                "interfaces": list(self._interfaces),
                "error": self._monitor_error,
                "probed": self._probed,
                "slot_centers": (
                    self._ctx.capabilities.action_slot_centers if self._ctx else None
                ),
                "slot_key_labels": (
                    self._ctx.capabilities.action_slot_key_labels if self._ctx else None
                ),
            }

    def deinit(self, ctx) -> None:
        self._scanning = False
        self._connecting = False
        self._editor = None
        self._modal = None
        self._pending_ap = None
        self._ctx = None
        self._status = {"enabled": False, "connected_ssid": None, "ip": None}
        self._aps = []
        self._ap_table = None
        self._cursor = 0
        self._error = None
        self._monitor_view.close()
        self._firmware_view.reset()
        with self._monitor_lock:
            self._monitor_iface = ""
            self._monitor_source = ""
            self._monitor_source_pref = "dongle"
            self._fw_active = False
            self._pending_reboot = False
            self._monitor_on = False
            self._interfaces = []
            self._monitor_error = None
            self._probed = False

    def _sync_icon(self, ctx) -> None:
        if ctx is None:
            return
        connected = bool(self._status.get("connected_ssid"))
        with self._icon_lock:
            icons = ctx.status_icons
            if connected and self._STATUS_ICON not in icons:
                icons.append(self._STATUS_ICON)
            elif not connected and self._STATUS_ICON in icons:
                icons.remove(self._STATUS_ICON)

    # ------------------------------------------------------------------
    # Render
    # ------------------------------------------------------------------

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        t = theme or Theme()
        y = t.status_bar_h + t.padding_y

        font_sm = _default_font(t.font_size_sm)
        font_xs = _default_font(t.font_size_xs if hasattr(t, "font_size_xs") else t.font_size_sm - 2)

        if self.current_view == "status":
            self._render_status(c, img, t, y, font_sm, font_xs)
        elif self.current_view == "networks":
            self._render_networks(c, img, t, y, font_sm, font_xs)
        elif self.current_view == "monitor":
            self._monitor_view.render(c, img, t, self._snapshot())
        elif self.current_view == "firmware":
            self._firmware_view.render(c, img, t, self._snapshot())

        if self._error and self.current_view in ("status", "networks"):
            # ADR-0023: every view draws the action bar now; reserve its
            # footprint so this line never lands under it.
            footer_h = ACTION_BAR_H
            c.text(
                (t.padding_x, img.height - footer_h - 14),
                self._error[:50],
                fill=ERROR,
                font=font_xs,
            )

        if self._modal and self._modal.active:
            self._modal.render(c, img)

    @staticmethod
    def _channel_band(channel: int | None) -> str:
        if channel is None:
            return ""
        return "5GHz" if channel >= 36 else "2.4GHz"

    def _render_status(self, c, img, t, y, font_sm, font_xs) -> None:
        x = t.padding_x

        # ── MANAGED ──────────────────────────────────────────────────────────
        c.text((x, y), "MANAGED", fill=t.accent, font=font_xs)
        y += 12
        if not self._status.get("enabled"):
            c.text((x + 4, y), "RADIO OFF", fill=ERROR, font=font_xs)
        elif self._status.get("connected_ssid"):
            ssid = self._status["connected_ssid"]
            ip = self._status.get("ip") or ""
            ssid_label = f"● {ssid}"
            c.text((x + 4, y), ssid_label, fill=SUCCESS, font=font_xs)
            try:
                ssid_w = int(c.textlength(ssid_label, font=font_xs))
            except Exception:
                ssid_w = len(ssid_label) * 6
            c.text((x + 4 + ssid_w + 6, y), ip, fill=t.muted, font=font_xs)
        else:
            c.text((x + 4, y), "NOT CONNECTED", fill=t.muted, font=font_xs)
        y += 12

        c.line([(x, y), (img.width - x, y)], fill=t.muted, width=1)
        y += 4

        # ── MONITOR ──────────────────────────────────────────────────────────
        c.text((x, y), "MONITOR", fill=t.accent, font=font_xs)
        y += 12
        with self._monitor_lock:
            monitor_source = self._monitor_source
            monitor_iface = self._monitor_iface

        if monitor_iface:
            c.text((x + 4, y), monitor_iface, fill=t.fg, font=font_xs)
            try:
                iface_w = int(c.textlength(monitor_iface, font=font_xs))
            except Exception:
                iface_w = len(monitor_iface) * 6
            c.text((x + 4 + iface_w + 6, y), monitor_source, fill=t.muted, font=font_xs)
        else:
            c.text((x + 4, y), "UNAVAILABLE", fill=ERROR, font=font_xs)
        y += 12

        c.line([(x, y), (img.width - x, y)], fill=t.muted, width=1)
        y += 4

        # ── RADIO ─────────────────────────────────────────────────────────────
        c.text((x, y), "RADIO", fill=t.accent, font=font_xs)
        y += 12
        if self._status.get("enabled"):
            ch = self._status.get("channel")
            rssi = self._status.get("rssi")
            band = self._channel_band(ch)
            parts = ["ON"]
            if ch is not None:
                parts.append(f"ch{ch}")
            if band:
                parts.append(band)
            if rssi is not None:
                parts.append(f"{rssi}dBm")
            c.text((x + 4, y), " · ".join(parts), fill=SUCCESS, font=font_xs)
        else:
            c.text((x + 4, y), "OFF", fill=ERROR, font=font_xs)

        render_action_bar(c, img, ["Radio", "Nets", "Setup", "Firm"], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)   # keys 4, 5, 6, 7

    def _render_networks(self, c, img, t, y, font_sm, font_xs) -> None:
        x = t.padding_x

        if not self._status.get("enabled"):
            c.text((x, y), "RADIO IS OFF", fill=WARNING, font=font_sm)
            render_key_hints(c, img, [("◀", "Status")], text_color=t.muted)
            return

        if self._connecting:
            c.text((x, y), "CONNECTING...", fill=WARNING, font=font_sm)
            render_key_hints(c, img, [("◀", "Status")], text_color=t.muted)
            return

        if self._scanning:
            c.text((x, y), "SCANNING...", fill=WARNING, font=font_sm)
            render_key_hints(c, img, [("◀", "Status")], text_color=t.muted)
            return

        if self._editor:
            c.text((x, y), "PASSWORD", fill=t.muted, font=font_xs)
            y += 14
            ap = self._pending_ap
            ssid = ap["ssid"] if ap else ""
            c.text((x, y), ssid, fill=t.fg, font=font_sm)
            y += 18
            c.text((x, y), self._editor.display, fill=t.fg, font=font_sm)
            return

        if self._ap_table is not None:
            rect = (x, y, img.width - x * 2, img.height - y - ACTION_BAR_H - 1)  # ADR-0023: always draws the action bar below
            self._ap_table.render(c, img, rect)

        render_action_bar(c, img, ["Join", "Scan"], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)   # keys 4, 5

    # ------------------------------------------------------------------
    # Input
    # ------------------------------------------------------------------

    def is_text_editing(self, ctx) -> bool:
        return self._editor is not None

    def on_key(self, ctx, key: str) -> str | tuple | None:
        if self._modal and self._modal.active:
            self._modal.on_key(key)
            return None

        if self._editor:
            result = self._editor.on_key(key)
            if result is True:
                if self._pending_ap is not None:
                    self._start_connect(ctx, self._pending_ap, self._editor.value)
                self._editor = None
                self._pending_ap = None
            elif result is False:
                self._editor = None
                self._pending_ap = None
            return None

        if self.current_view == "status":
            return self._on_key_status(ctx, key)
        elif self.current_view == "networks":
            return self._on_key_networks(ctx, key)
        elif self.current_view == "monitor":
            return self._on_key_monitor(ctx, key)
        elif self.current_view == "firmware":
            return self._on_key_firmware(ctx, key)
        return None

    def _on_key_status(self, ctx, key: str) -> str | None:
        if key == "BACK":
            return self._nav_pop()
        # Slots (ADR-0022): 4 mirrors OK (Radio), 5 opens Networks,
        # 6 opens Monitor setup, 7 opens Firmware.
        if key == KEY1:
            key = "OK"
        elif key == KEY2:
            self._open_networks(ctx)
            return None
        elif key == KEY3:
            self._nav_push("monitor")
            self._start_probe(ctx)
            return None
        elif key == KEY4:
            self._nav_push("firmware")
            self._start_probe(ctx)
            return None
        if key == "OK":
            self._error = None
            if self._status.get("enabled"):
                threading.Thread(target=self._do_disable, args=(ctx,), daemon=True).start()
            else:
                threading.Thread(target=self._do_enable, args=(ctx,), daemon=True).start()
        return None

    def _open_networks(self, ctx) -> None:
        self._nav_push("networks")
        if self._status.get("enabled"):
            with self._scan_lock:
                if not self._scanning:
                    self._scanning = True
                    should_scan = True
                else:
                    should_scan = False
            if should_scan:
                self._error = None
                threading.Thread(target=self._do_scan, args=(ctx,), daemon=True).start()

    def _on_key_networks(self, ctx, key: str) -> str | tuple | None:
        if key in ("BACK", "LEFT"):
            return self._nav_pop()
        if key == KEY1:                 # slot 1 mirrors OK (Connect) — ADR-0022
            key = "OK"
        if key == KEY2:
            with self._scan_lock:
                if self._scanning or not self._status.get("enabled"):
                    return None
                self._scanning = True
            self._error = None
            threading.Thread(target=self._do_scan, args=(ctx,), daemon=True).start()
            return None
        if not self._aps or not self._status.get("enabled"):
            return None
        if key == "UP":
            self._cursor = max(0, self._cursor - 1)
            self._clamp_ap_scroll()
        elif key == "DOWN":
            self._cursor = min(len(self._aps) - 1, self._cursor + 1)
            self._clamp_ap_scroll()
        elif key == "OK":
            return self._handle_ok_networks(ctx)
        return None

    def _clamp_ap_scroll(self) -> None:
        if self._ap_table is None:
            return
        t = self._ap_table
        # Mirror the visible-row calculation used by ScrollableTable.render():
        # rect height = img.height - y - ACTION_BAR_H - 1 (ADR-0023), header
        # row = 14 px, row height = 14 px. Use a conservative estimate; scroll
        # only when cursor leaves the window.
        _row_h = 14
        # rect height mirrors _render_networks: img.height(170) - y(22) - ACTION_BAR_H(28) - 1
        rect_h = 119
        max_rows = max(1, (rect_h - _row_h) // _row_h)
        offset = t.scroll_offset
        if self._cursor < offset:
            t.scroll_offset = self._cursor
        elif self._cursor >= offset + max_rows:
            t.scroll_offset = self._cursor - max_rows + 1
        t.selected_index = self._cursor

    def _on_key_monitor(self, ctx, key: str) -> str | tuple | None:
        action = self._monitor_view.on_key(
            ctx, key, self._snapshot(), lambda: self._start_probe(ctx)
        )
        if action == "POP":
            return self._nav_pop()
        if action == "FIRM":
            self._nav_push("firmware")
            self._start_probe(ctx)
        return None

    def _on_key_firmware(self, ctx, key: str) -> str | tuple | None:
        action = self._firmware_view.on_key(
            ctx, key, self._snapshot(), lambda: self._start_probe(ctx)
        )
        if action == "POP":
            return self._nav_pop()
        return None

    def _handle_ok_networks(self, ctx) -> tuple | None:
        if not self._aps:
            return None
        ap = self._aps[self._cursor]
        connected_ssid = self._status.get("connected_ssid")
        if ap.get("ssid") == connected_ssid:
            self._modal = Modal(
                "Disconnect?",
                ap["ssid"],
                on_result=lambda yes: self._on_disconnect_modal(ctx, yes),
            )
            return None
        elif ap.get("security", "OPEN") == "OPEN":
            self._start_connect(ctx, ap, "")
            return None
        else:
            self._pending_ap = dict(ap)
            _ap_copy = dict(ap)

            def _on_pw(pw: str) -> None:
                self._start_connect(ctx, _ap_copy, pw)

            push = open_text_entry(
                "Password", "", _on_pw, ctx.capabilities.has_keyboard, context="WiFi Manager",
            )
            if push is None:
                self._editor = StringEditor(initial="")
            return push

    def _on_disconnect_modal(self, ctx, yes: bool) -> None:
        if yes:
            threading.Thread(target=self._do_disconnect, args=(ctx,), daemon=True).start()

    # ------------------------------------------------------------------
    # Background workers
    # ------------------------------------------------------------------

    def _do_enable(self, ctx) -> None:
        self._scanning = True
        try:
            ctx.hal.wifi_enable()
            self._status = ctx.hal.wifi_status()
        except Exception as e:
            self._error = str(e)
        finally:
            self._scanning = False
            self._sync_icon(ctx)

    def _do_disable(self, ctx) -> None:
        self._scanning = True
        try:
            ctx.hal.wifi_disable()
            self._status = ctx.hal.wifi_status()
            self._aps = []
            self._ap_table = None
        except Exception as e:
            self._error = str(e)
        finally:
            self._scanning = False
            self._sync_icon(ctx)

    def _do_scan(self, ctx) -> None:
        try:
            aps = ctx.hal.wifi_scan()
            self._status = ctx.hal.wifi_status()
            connected_ssid = self._status.get("connected_ssid")
            if connected_ssid:
                aps = sorted(aps, key=lambda a: (a.get("ssid") != connected_ssid))
            ap_table = self._build_ap_table(aps, connected_ssid)
            self._aps = aps
            self._ap_table = ap_table
            self._cursor = 0
        except Exception as e:
            self._error = str(e)
        finally:
            self._scanning = False
            self._sync_icon(ctx)

    def _build_ap_table(self, aps: list[dict], connected_ssid: str | None) -> ScrollableTable:
        rows = []
        for ap in aps:
            ssid = ap.get("ssid", "?")[:16]
            rssi = str(ap.get("rssi", 0))
            sec = ap.get("security", "?")[:4]
            if ap.get("ssid") == connected_ssid:
                ssid = f"*{ssid}"
            rows.append([ssid, rssi, sec])
        table = ScrollableTable(
            columns=_AP_COLUMNS,
            col_widths=_AP_COL_WIDTHS,
            rows=rows,
            selected_index=self._cursor,
        )
        return table

    def _do_disconnect(self, ctx) -> None:
        try:
            ctx.hal.wifi_disconnect()
            self._status = ctx.hal.wifi_status()
        except Exception as e:
            self._error = str(e)
        finally:
            self._sync_icon(ctx)

    def _start_connect(self, ctx, ap: dict, password: str) -> None:
        self._connecting = True
        self._error = None
        threading.Thread(
            target=self._do_connect,
            args=(ctx, ap["ssid"], password),
            daemon=True,
        ).start()

    def _do_connect(self, ctx, ssid: str, password: str) -> None:
        try:
            ctx.hal.wifi_connect(ssid, password)
            self._status = ctx.hal.wifi_status()
        except Exception as e:
            self._error = str(e)
        finally:
            self._connecting = False
            self._sync_icon(ctx)
