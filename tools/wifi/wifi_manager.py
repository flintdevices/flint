from __future__ import annotations

import threading
from typing import Any


from flint.core.nav_mixin import NavigationMixin
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import BG_ELEVATED, ERROR, SUCCESS, WARNING
from flint.ui.theme import Theme
from flint.ui.key_hints import render_key_hints, HINT_H
from pixie.widgets.modal import Modal
from pixie.text_entry import open_text_entry
from pixie.widgets.string_editor import StringEditor

_MONITOR_GUIDE_LINES = [
    "WHAT IS NEXMON",
    "nexmon patches the CYW43438 firmware",
    "to unlock monitor mode and limited",
    "packet injection on the native chip.",
    "",
    "LIMITATION",
    "While nexmon is active, wlan0 cannot",
    "connect to networks or act as an AP.",
    "A USB dongle has no such limitation.",
    "",
    "INSTALL (RPi 3B / CardputerZero)",
    "sudo apt update",
    "sudo apt install raspberrypi-kernel-headers",
    "git clone https://github.com/seemoo-lab/nexmon",
    "cd nexmon && source setup_env.sh",
    "cd patches/bcm43430a1/7_45_41_26/nexmon",
    "make && make backup-firmware",
    "make install-firmware && reboot",
    "",
    "NEXMON CSI (optional)",
    "cd utils/makecsiparams",
    "make && sudo make install",
    "Enables CSI capture for motion",
    "detection (future feature).",
    "",
    "USB DONGLE (no firmware changes)",
    "Supported: MT7612U, AR9271",
    "Plug in - detected automatically.",
    "Drivers: mt76x2u, ath9k_htc",
]


@flint_tool
class WifiManagerTool(NavigationMixin):
    id = "wifi_manager"
    name = "Settings"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    help_text = """\
Connect to, disconnect from, and manage Wi-Fi networks.

# Controls
▲▼      Navigate networks
OK      Connect / disconnect
BACK    Exit
"""

    _STATUS_ICON = chr(0xF1EB)  # fa-wifi

    def __init__(self) -> None:
        self._status: dict = {"enabled": False, "connected_ssid": None, "ip": None}
        self._aps: list[dict] = []
        self._scanning: bool = False
        self._connecting: bool = False
        self._error: str | None = None
        self._cursor: int = 0
        self._editor: StringEditor | None = None
        self._pending_push: tuple | None = None
        self._modal: Modal | None = None
        self._pending_ap: dict | None = None
        self._ctx: Any = None
        self._monitor_source: str = ""
        self._monitor_iface: str = ""
        self._nexmon_installed: bool = False
        self._nexmon_active: bool = False
        self._monitor_toggling: bool = False
        self._monitor_scroll: int = 0
        self._monitor_error: str | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._scanning = True
        self._nav_init("status")
        threading.Thread(target=self._fetch_status, daemon=True).start()
        threading.Thread(target=self._fetch_monitor_state, daemon=True).start()

    def _fetch_status(self) -> None:
        try:
            self._status = self._ctx.hal.wifi_status()
        except Exception as e:
            self._error = str(e)
        finally:
            self._scanning = False
            self._sync_icon()

    def _fetch_monitor_state(self) -> None:
        try:
            iface = self._ctx.hal.wifi_monitor_iface()
            self._nexmon_installed = self._ctx.hal.wifi_nexmon_installed()
            self._nexmon_active = self._ctx.hal.wifi_nexmon_active()
            if iface:
                self._monitor_iface = iface
                # Determine source type
                if self._nexmon_installed and not self._nexmon_active:
                    self._monitor_source = "NEXMON"
                elif self._nexmon_active:
                    self._monitor_source = "NEXMON"
                else:
                    self._monitor_source = "USB Dongle"
            else:
                self._monitor_iface = ""
                self._monitor_source = "UNAVAILABLE"
        except Exception as e:
            self._monitor_error = str(e)

    def deinit(self, ctx) -> None:
        self._scanning = False
        self._connecting = False
        self._editor = None
        self._pending_push = None
        self._modal = None

    def _sync_icon(self) -> None:
        if self._ctx is None:
            return
        icons = self._ctx.status_icons
        connected = bool(self._status.get("connected_ssid"))
        if connected and self._STATUS_ICON not in icons:
            icons.append(self._STATUS_ICON)
        elif not connected:
            try:
                icons.remove(self._STATUS_ICON)
            except ValueError:
                pass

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

    def _render_status(self, c, img, t, y, font_sm, font_xs) -> None:
        x = t.padding_x

        radio_label = "ON " if self._status.get("enabled") else "OFF"
        radio_color = SUCCESS if self._status.get("enabled") else ERROR
        c.text((x, y), "RADIO", fill=t.muted, font=font_xs)
        c.text((x + 60, y), f"[ {radio_label} ]", fill=radio_color, font=font_xs)
        y += 20

        ssid = self._status.get("connected_ssid")
        if ssid:
            c.text((x, y), "CONNECTED TO", fill=t.muted, font=font_xs)
            y += 14
            c.text((x, y), ssid, fill=SUCCESS, font=font_sm)
            y += 18
            ip = self._status.get("ip") or ""
            c.text((x, y), ip, fill=t.muted, font=font_xs)
        else:
            c.text((x, y), "NOT CONNECTED", fill=t.muted, font=font_sm)

        render_key_hints(c, img, [("OK", "Toggle"), ("▶", "Networks"), ("TAB", "Monitor"), ("BACK", "Back")], text_color=t.muted)

    def _render_networks(self, c, img, t, y, font_sm, font_xs) -> None:
        x = t.padding_x

        if not self._status.get("enabled"):
            c.text((x, y), "RADIO IS OFF", fill=WARNING, font=font_sm)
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

        aps = list(self._aps)
        connected_ssid = self._status.get("connected_ssid")
        if connected_ssid:
            aps = sorted(aps, key=lambda a: (a.get("ssid") != connected_ssid))

        row_h = 14
        max_rows = max(1, (img.height - y - HINT_H - 4) // row_h)
        visible = aps[:max_rows]

        for i, ap in enumerate(visible):
            ssid = ap.get("ssid", "?")[:16]
            rssi = ap.get("rssi", 0)
            sec = ap.get("security", "?")[:4]
            is_conn = ap.get("ssid") == connected_ssid
            is_selected = i == self._cursor

            if is_selected:
                c.rectangle(
                    [x - 2, y - 1, img.width - x + 2, y + row_h - 1],
                    fill=BG_ELEVATED,
                )
                c.text((x, y), "▶", fill=t.accent, font=font_xs)
            color = SUCCESS if is_conn else t.fg
            badge = " [CONN]" if is_conn else f" {sec}"
            c.text((x + 10, y), f"{ssid:<16} {rssi:>4}dBm{badge}", fill=color, font=font_xs)
            y += row_h

        render_key_hints(c, img, [("OK", "Connect"), ("◀", "Status"), ("TAB", "Scan")], text_color=t.muted)

    def _render_monitor(self, c, img, t, y, font_sm, font_xs) -> None:
        x = t.padding_x
        from flint.display.theme import SUCCESS, WARNING, ERROR

        # Source line
        src_color = SUCCESS if self._monitor_source not in ("UNAVAILABLE", "") else ERROR
        c.text((x, y), "SOURCE", fill=t.muted, font=font_xs)
        src_text = self._monitor_source or "UNAVAILABLE"
        c.text((x + 56, y), src_text, fill=src_color, font=font_xs)
        y += 14

        if self._monitor_iface:
            c.text((x, y), "IFACE", fill=t.muted, font=font_xs)
            c.text((x + 56, y), self._monitor_iface, fill=t.fg, font=font_xs)
            y += 14

        # Nexmon section
        c.text((x, y), "NEXMON", fill=t.accent, font=font_xs)
        y += 12
        if self._nexmon_installed:
            status_parts = []
            status_parts.append("installed")
            status_parts.append("active" if self._nexmon_active else "inactive")
            nx_color = SUCCESS if self._nexmon_active else t.muted
            c.text((x + 4, y), " · ".join(status_parts), fill=nx_color, font=font_xs)
        else:
            c.text((x + 4, y), "not installed", fill=t.muted, font=font_xs)
        y += 12

        if self._nexmon_installed:
            if self._monitor_toggling:
                c.text((x + 4, y), "TOGGLING...", fill=WARNING, font=font_xs)
            else:
                action = "Disable nexmon" if self._nexmon_active else "Enable nexmon"
                c.text((x + 4, y), f"[OK] {action}", fill=t.fg, font=font_xs)
        y += 14

        # Guide scroll
        separator_y = y
        c.line([(x, separator_y), (img.width - x, separator_y)], fill=t.muted, width=1)
        y += 4

        visible_lines = _MONITOR_GUIDE_LINES[self._monitor_scroll:self._monitor_scroll + 6]
        for line in visible_lines:
            color = t.accent if line and line[0].isupper() and len(line) > 4 and not line.startswith(" ") and not line.startswith("sudo") and not line.startswith("cd") and not line.startswith("make") and not line.startswith("git") else t.muted
            c.text((x, y), line, fill=color, font=font_xs)
            y += 11

        hints = []
        if self._nexmon_installed:
            hints.append(("OK", "Toggle"))
        hints += [("▲▼", "Scroll"), ("BACK", "Back")]
        render_key_hints(c, img, hints, text_color=t.muted)

    # ------------------------------------------------------------------
    # Input
    # ------------------------------------------------------------------

    def is_text_editing(self, ctx) -> bool:
        return self._editor is not None

    def on_key(self, ctx, key: str) -> str | tuple | None:
        if self._pending_push is not None:
            push = self._pending_push
            self._pending_push = None
            return push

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

        if key == "BACK":
            if self.current_view == "monitor":
                self._on_key_monitor(ctx, key)
                return None
            return "BACK"

        if self.current_view == "status":
            self._on_key_status(ctx, key)
        elif self.current_view == "networks":
            self._on_key_networks(ctx, key)
        elif self.current_view == "monitor":
            self._on_key_monitor(ctx, key)
        return None

    def _on_key_status(self, ctx, key: str) -> None:
        if key == "OK":
            self._error = None
            if self._status.get("enabled"):
                threading.Thread(target=self._do_disable, args=(ctx,), daemon=True).start()
            else:
                threading.Thread(target=self._do_enable, args=(ctx,), daemon=True).start()
        elif key == "RIGHT":
            self._nav_init("networks")
            if self._status.get("enabled") and not self._scanning:
                self._error = None
                self._scanning = True
                threading.Thread(target=self._do_scan, args=(ctx,), daemon=True).start()
        elif key == "TAB":
            self._nav_init("monitor")
            self._monitor_scroll = 0

    def _on_key_networks(self, ctx, key: str) -> None:
        if key == "LEFT":
            self._nav_init("status")
            return
        if key == "TAB":
            self._error = None
            self._scanning = True
            threading.Thread(target=self._do_scan, args=(ctx,), daemon=True).start()
            return
        if not self._aps or not self._status.get("enabled"):
            return
        if key == "UP":
            self._cursor = max(0, self._cursor - 1)
        elif key == "DOWN":
            self._cursor = min(len(self._aps) - 1, self._cursor + 1)
        elif key == "OK":
            self._handle_ok_networks(ctx)

    def _on_key_monitor(self, ctx, key: str) -> None:
        if key == "BACK":
            self._nav_init("status")
        elif key == "UP":
            self._monitor_scroll = max(0, self._monitor_scroll - 1)
        elif key == "DOWN":
            self._monitor_scroll = min(
                max(0, len(_MONITOR_GUIDE_LINES) - 6),
                self._monitor_scroll + 1,
            )
        elif key == "OK" and self._nexmon_installed and not self._monitor_toggling:
            self._monitor_toggling = True
            enable = not self._nexmon_active
            threading.Thread(
                target=self._do_nexmon_toggle, args=(ctx, enable), daemon=True
            ).start()

    def _do_nexmon_toggle(self, ctx, enable: bool) -> None:
        try:
            ctx.hal.wifi_nexmon_swap(enable)
            self._nexmon_active = ctx.hal.wifi_nexmon_active()
            iface = ctx.hal.wifi_monitor_iface()
            self._monitor_iface = iface or ""
            self._monitor_source = "NEXMON" if self._nexmon_active else "NEXMON"
        except Exception as e:
            self._monitor_error = str(e)
        finally:
            self._monitor_toggling = False

    def _handle_ok_networks(self, ctx) -> None:
        if not self._aps:
            return
        ap = self._aps[self._cursor]
        connected_ssid = self._status.get("connected_ssid")
        if ap.get("ssid") == connected_ssid:
            self._modal = Modal(
                "Disconnect?",
                ap["ssid"],
                on_result=lambda yes: self._on_disconnect_modal(ctx, yes),
            )
        elif ap.get("security", "OPEN") == "OPEN":
            self._start_connect(ctx, ap, "")
        else:
            self._pending_ap = dict(ap)
            _ap_copy = dict(ap)

            def _on_pw(pw: str) -> None:
                self._start_connect(ctx, _ap_copy, pw)

            self._pending_push = open_text_entry(
                "Password", "", _on_pw, ctx.capabilities.has_keyboard, context="WiFi Manager",
            )
            if self._pending_push is None:
                self._editor = StringEditor(initial="")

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
            self._sync_icon()

    def _do_disable(self, ctx) -> None:
        self._scanning = True
        try:
            ctx.hal.wifi_disable()
            self._status = ctx.hal.wifi_status()
            self._aps = []
        except Exception as e:
            self._error = str(e)
        finally:
            self._scanning = False
            self._sync_icon()

    def _do_scan(self, ctx) -> None:
        try:
            self._aps = ctx.hal.wifi_scan()
            self._status = ctx.hal.wifi_status()
        except Exception as e:
            self._error = str(e)
        finally:
            self._scanning = False
            self._sync_icon()

    def _do_disconnect(self, ctx) -> None:
        try:
            ctx.hal.wifi_disconnect()
            self._status = ctx.hal.wifi_status()
        except Exception as e:
            self._error = str(e)
        finally:
            self._sync_icon()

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
            self._sync_icon()
