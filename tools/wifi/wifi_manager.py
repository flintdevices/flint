from __future__ import annotations

import threading
from typing import Any

from flint.core.nav_mixin import NavigationMixin
from tools.wifi.nexmon_install_screen import (
    NexmonActivateScreen,
    NexmonInstallScreen,
    NexmonRestoreScreen,
)
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import ERROR, SUCCESS, WARNING
from flint.ui.theme import Theme
from flint.ui.key_hints import render_key_hints, HINT_H
from pixie.widgets.modal import Modal
from pixie.widgets.scrollable_table import ScrollableTable
from pixie.text_entry import open_text_entry
from pixie.widgets.string_editor import StringEditor

_MONITOR_GUIDE_URL = "https://github.com/flintdevices/flint-community#hardware-prerequisites"



_MONITOR_GUIDE_LINES = [
    "MONITOR MODE",
    "Capture raw 802.11 frames without",
    "associating to a network.",
    "",
    "NEXMON (built-in chip)",
    "DKMS driver + patched firmware.",
    "BCM43430A1: RPi 3B / CardputerZero.",
    "BCM43455c0: RPi 3B+ (kernel 6.18).",
    "While active, wlan0 cannot connect.",
    "",
    "USB DONGLE (no firmware changes)",
    "Supported: MT7612U, AR9271.",
    "Plug in — detected automatically.",
    "",
    "Full install guide: scan QR code",
]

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
►       Go to Networks
TAB     Go to Monitor Setup
BACK    Exit

# Controls — Networks
▲▼      Navigate APs
OK      Connect / Disconnect
◄       Back to Status
TAB     Rescan

# Controls — Monitor Setup
OK      Toggle nexmon / Activate firmware (first use) / Install (if missing)
TAB     Restore stock firmware (if nexmon installed)
▲▼      Scroll guide
BACK    Back to Status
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
        # Monitor state — guarded by _monitor_lock
        self._monitor_lock = threading.Lock()
        self._monitor_source: str = ""
        self._monitor_iface: str = ""
        self._nexmon_installed: bool = False
        self._nexmon_active: bool = False
        self._nexmon_fw_active: bool = False
        self._monitor_toggling: bool = False
        self._monitor_scroll: int = 0
        self._monitor_error: str | None = None
        self._monitor_qr: Any = None  # cached QR PIL Image

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._scanning = True
        self._nav_init("status")
        threading.Thread(target=self._fetch_status, args=(ctx,), daemon=True).start()
        threading.Thread(target=self._fetch_monitor_state, args=(ctx,), daemon=True).start()

    def _fetch_status(self, ctx) -> None:
        try:
            self._status = ctx.hal.wifi_status()
        except Exception as e:
            self._error = str(e)
        finally:
            self._scanning = False
            self._sync_icon(ctx)

    def _fetch_monitor_state(self, ctx) -> None:
        try:
            iface = ctx.hal.wifi_monitor_iface()
            nexmon_installed = ctx.hal.wifi_nexmon_installed()
            nexmon_active = ctx.hal.wifi_nexmon_active()
            nexmon_fw_active = ctx.hal.wifi_nexmon_firmware_active() if nexmon_installed else False
            if iface:
                monitor_iface = iface
                # monitor_iface() prefers USB dongles over nexmon, but a
                # nexmon-provided iface is not "active" (in monitor type)
                # until toggled — check the actual driver instead of
                # inferring source from nexmon_active, which mislabels an
                # idle nexmon iface as "USB Dongle" when no dongle exists.
                monitor_source = (
                    "USB Dongle" if ctx.hal.wifi_is_usb_dongle_iface(iface) else "NEXMON"
                )
            else:
                monitor_iface = ""
                monitor_source = "UNAVAILABLE"
            with self._monitor_lock:
                self._nexmon_installed = nexmon_installed
                self._nexmon_active = nexmon_active
                self._nexmon_fw_active = nexmon_fw_active
                self._monitor_iface = monitor_iface
                self._monitor_source = monitor_source
        except Exception as e:
            with self._monitor_lock:
                self._monitor_error = str(e)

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
        with self._monitor_lock:
            self._monitor_toggling = False
        self._monitor_qr = None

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
            self._render_monitor(c, img, t, y, font_sm, font_xs)

        if self._error:
            c.text(
                (t.padding_x, img.height - HINT_H - 14),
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
            c.text((x + 4, y), f"● {ssid}", fill=SUCCESS, font=font_xs)
            c.text((x + 4 + len(f"● {ssid}") * 6 + 6, y), ip, fill=t.muted, font=font_xs)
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
            nexmon_active = self._nexmon_active

        if monitor_iface:
            c.text((x + 4, y), monitor_iface, fill=t.fg, font=font_xs)
            c.text((x + 4 + len(monitor_iface) * 6 + 6, y), monitor_source, fill=t.muted, font=font_xs)
            y += 11
            nx_label = "nexmon: active" if nexmon_active else "nexmon: inactive"
            nx_color = SUCCESS if nexmon_active else t.muted
            c.text((x + 4, y), nx_label, fill=nx_color, font=font_xs)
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

        render_key_hints(
            c, img,
            [("OK", "Radio"), ("►", "Networks"), ("TAB", "Monitor"), ("BACK", "Back")],
            text_color=t.muted,
        )

    def _render_networks(self, c, img, t, y, font_sm, font_xs) -> None:
        x = t.padding_x

        if not self._status.get("enabled"):
            c.text((x, y), "RADIO IS OFF", fill=WARNING, font=font_sm)
            render_key_hints(c, img, [("◀", "Status")], text_color=t.muted)
            return

        with self._monitor_lock:
            nexmon_active = self._nexmon_active

        if nexmon_active:
            c.text((x, y), "MONITOR MODE ACTIVE", fill=WARNING, font=font_sm)
            y += 16
            c.text((x, y), "Disable monitor to connect", fill=t.muted, font=font_xs)
            render_key_hints(c, img, [("◀", "Status"), ("TAB", "Monitor")], text_color=t.muted)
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
            rect = (x, y, img.width - x * 2, img.height - y - HINT_H - 4)
            self._ap_table.render(c, img, rect)

        render_key_hints(c, img, [("OK", "Connect"), ("◀", "Status"), ("TAB", "Scan")], text_color=t.muted)

    def _render_monitor(self, c, img, t, y, font_sm, font_xs) -> None:
        x = t.padding_x

        with self._monitor_lock:
            nexmon_installed = self._nexmon_installed
            nexmon_active = self._nexmon_active
            nexmon_fw_active = self._nexmon_fw_active
            monitor_toggling = self._monitor_toggling
            monitor_error = self._monitor_error
            monitor_scroll = self._monitor_scroll

        # ── NEXMON header block ───────────────────────────────────────────────
        c.text((x, y), "NEXMON", fill=t.accent, font=font_xs)

        if monitor_toggling:
            badge = "TOGGLING..."
            badge_color = WARNING
        elif nexmon_active:
            badge = "active"
            badge_color = SUCCESS
        else:
            badge = "inactive"
            badge_color = t.muted

        badge_x = x + 56
        c.text((badge_x, y), f"[ {badge} ]", fill=badge_color, font=font_xs)

        y += 11

        if monitor_error:
            c.text((x + 4, y), monitor_error[:48], fill=ERROR, font=font_xs)
        elif nexmon_installed and not nexmon_fw_active:
            c.text((x + 4, y), "fw inactive — OK to activate + reboot", fill=WARNING, font=font_xs)
        elif nexmon_installed and not nexmon_active:
            # fw_active means the nexmon alternative is selected on disk —
            # this stays True whether or not the reboot to actually load it
            # has happened yet. Either way, wlan0 can't do normal WiFi while
            # it's selected, so surface that persistently instead of the
            # ambiguous "installed · inactive" (easy to read as "safe idle").
            c.text((x + 4, y), "fw active — WiFi disabled (TAB=Restore)", fill=WARNING, font=font_xs)
        elif nexmon_installed:
            c.text((x + 4, y), "installed · monitor active", fill=t.muted, font=font_xs)
        else:
            c.text((x + 4, y), "not installed — OK to install", fill=t.muted, font=font_xs)
        y += 12

        # ── Guide + QR ────────────────────────────────────────────────────────
        c.line([(x, y), (img.width - x, y)], fill=t.muted, width=1)
        y += 4

        qr_size = 60
        text_area_w = img.width - x * 2 - qr_size - 6
        visible_lines = _MONITOR_GUIDE_LINES[monitor_scroll:monitor_scroll + 6]
        for line in visible_lines:
            is_heading = line and line[0].isupper() and len(line) > 4
            c.text((x, y), line[:text_area_w // 6], fill=t.accent if is_heading else t.muted, font=font_xs)
            y += 11

        # QR code — generated once, cached
        qr_img = self._get_monitor_qr()
        if qr_img is not None:
            qr_x = img.width - x - qr_size
            qr_y_base = t.status_bar_h + t.padding_y + 28
            img.paste(qr_img, (qr_x, qr_y_base))

        hints = []
        if nexmon_installed and not nexmon_fw_active:
            hints.append(("OK", "Activate"))
            hints.append(("TAB", "Restore"))
        elif nexmon_installed:
            hints.append(("OK", "Toggle"))
            hints.append(("TAB", "Restore"))
        else:
            hints.append(("OK", "Install"))
        hints += [("▲▼", "Scroll"), ("BACK", "Back")]
        render_key_hints(c, img, hints, text_color=t.muted)

    def _get_monitor_qr(self):
        if self._monitor_qr is not None:
            return self._monitor_qr
        try:
            import qrcode  # type: ignore[import]
            qr = qrcode.QRCode(box_size=2, border=1)
            qr.add_data(_MONITOR_GUIDE_URL)
            qr.make(fit=True)
            raw = qr.make_image(fill_color="white", back_color="black").convert("RGB")
            self._monitor_qr = raw.resize((60, 60), 0)  # 0 = NEAREST resampling
        except Exception:
            self._monitor_qr = False  # mark as unavailable so we don't retry
        return self._monitor_qr if self._monitor_qr is not False else None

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
        return None

    def _on_key_status(self, ctx, key: str) -> str | None:
        if key == "BACK":
            return self._nav_pop()
        if key == "OK":
            self._error = None
            if self._status.get("enabled"):
                threading.Thread(target=self._do_disable, args=(ctx,), daemon=True).start()
            else:
                threading.Thread(target=self._do_enable, args=(ctx,), daemon=True).start()
        elif key == "RIGHT":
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
        elif key == "TAB":
            self._nav_push("monitor")
            with self._monitor_lock:
                self._monitor_scroll = 0
            threading.Thread(target=self._fetch_monitor_state, args=(ctx,), daemon=True).start()
        return None

    def _on_key_networks(self, ctx, key: str) -> str | tuple | None:
        if key in ("BACK", "LEFT"):
            return self._nav_pop()
        with self._monitor_lock:
            nexmon_active = self._nexmon_active
        if nexmon_active:
            # wlan0 is in monitor mode — cannot scan or connect
            if key == "TAB":
                self._nav_pop()
                self._nav_push("monitor")
            return None
        if key == "TAB":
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
        # rect height = img.height - y - HINT_H - 4, header row = 14 px, row height = 14 px.
        # Use a conservative estimate; scroll only when cursor leaves the window.
        _row_h = 14
        # rect height mirrors _render_networks: img.height(170) - y(22) - HINT_H(13) - 4
        rect_h = 131
        max_rows = max(1, (rect_h - _row_h) // _row_h)
        offset = t.scroll_offset
        if self._cursor < offset:
            t.scroll_offset = self._cursor
        elif self._cursor >= offset + max_rows:
            t.scroll_offset = self._cursor - max_rows + 1
        t.selected_index = self._cursor

    def _on_key_monitor(self, ctx, key: str) -> str | tuple | None:
        if key == "BACK":
            threading.Thread(target=self._fetch_monitor_state, args=(ctx,), daemon=True).start()
            return self._nav_pop()
        with self._monitor_lock:
            nexmon_installed = self._nexmon_installed
            nexmon_active = self._nexmon_active
            nexmon_fw_active = self._nexmon_fw_active
            toggling = self._monitor_toggling
        if key == "UP":
            with self._monitor_lock:
                self._monitor_scroll = max(0, self._monitor_scroll - 1)
        elif key == "DOWN":
            with self._monitor_lock:
                self._monitor_scroll = min(
                    max(0, len(_MONITOR_GUIDE_LINES) - 6),
                    self._monitor_scroll + 1,
                )
        elif key == "OK" and not toggling:
            if not nexmon_installed:
                return ("PUSH", NexmonInstallScreen(ctx))
            elif not nexmon_fw_active:
                # Enabling monitor mode against stock firmware hangs the SDIO
                # bus on this hardware — firmware must be switched + the
                # device rebooted first.
                return ("PUSH", NexmonActivateScreen(ctx))
            else:
                with self._monitor_lock:
                    self._monitor_toggling = True
                    self._monitor_error = None
                enable = not nexmon_active
                threading.Thread(
                    target=self._do_nexmon_toggle, args=(ctx, enable), daemon=True
                ).start()
        elif key == "TAB" and nexmon_installed and not toggling:
            # Revert the onboard chip from nexmon back to stock firmware.
            return ("PUSH", NexmonRestoreScreen(ctx))
        return None

    def _do_nexmon_toggle(self, ctx, enable: bool) -> None:
        try:
            ctx.hal.wifi_nexmon_swap(enable)
        except Exception as e:
            with self._monitor_lock:
                self._monitor_error = str(e)
                self._monitor_toggling = False
            return
        try:
            nexmon_active = ctx.hal.wifi_nexmon_active()
            iface = ctx.hal.wifi_monitor_iface()
            with self._monitor_lock:
                self._nexmon_active = nexmon_active
                self._monitor_iface = iface or ""
                if not iface:
                    monitor_source = "UNAVAILABLE"
                elif ctx.hal.wifi_is_usb_dongle_iface(iface):
                    monitor_source = "USB Dongle"
                else:
                    monitor_source = "NEXMON"
                self._monitor_source = monitor_source
        except Exception:
            pass
        finally:
            with self._monitor_lock:
                self._monitor_toggling = False
        # Refresh managed status — toggling nexmon changes wlan0's mode and
        # may drop or restore the managed connection.
        try:
            self._status = ctx.hal.wifi_status()
            self._sync_icon(ctx)
        except Exception:
            pass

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
