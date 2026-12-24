from __future__ import annotations
from flint.core.i18n import N_, tr
import re
import threading
import time
from typing import Any, Callable


from flint.core.dependency import Dependency
from flint.core.nav_mixin import NavigationMixin
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import SUCCESS, ERROR, INFO
from flint.ui.key_hints import ACTION_BAR_H, render_action_bar, render_key_hints, HINT_H
from pixie.keys import KEY1
from pixie.widgets import ROW_H
from flint.ui.theme import Theme
from pixie.layout import text_row_height
from pixie.screens.param_screen import ParamScreen, ParamDef
from pixie.screens.warning_screen import WarningScreen
from tools.wifi._iface import enter_monitor_mode, exit_monitor_mode

# Custom flat header (title text at y=3, no gradient chrome); height derived
# from font metrics instead of a hand-picked literal (ADR-0020). Theme(), not
# pixie.tokens.TEXT_SIZE, is the source here — raw_color_guard bans tools/
# from importing raw tokens directly (Theme.font_size_xs == TEXT_SIZE["xs"]).
_HEADER_H = 3 + text_row_height(Theme().font_size_xs)
_PAD_X = 4
_PAD_Y = 2
_ROW_H = ROW_H  # ADR-0020: tracks pixie.widgets.scrollable_table's row height

_PIN_RE = re.compile(r"WPS PIN[:\s]+['\"]?(\d{4,8})['\"]?", re.I)
_PSK_RE = re.compile(r"WPA PSK[:\s]+['\"]?(.+?)['\"]?\s*$", re.I)


@flint_tool
class WpsAttackTool(NavigationMixin):
    id = "wps_attack"
    name = N_('WPS Attack')
    category = N_('WiFi')
    icon = chr(0xF1EB)  # fa-wifi
    help_text = N_('Brute-forces WPS PINs to recover WPA passphrases.\n\n# Controls\n▲▼      Select target AP\nOK      Start attack / stop\n4       Retry after it finishes\nESC     Exit\n')
    dependencies = [Dependency(name="reaver", required=True)]

    cli_params: list[ParamDef] = [
        ParamDef(key="iface", label=tr('Interface'), type="string", default="wlan0mon",
                 description=tr('Monitor-mode interface')),
        ParamDef(key="bssid", label=tr('Target BSSID'), type="string", default="", required=True,
                 description=tr('Target AP BSSID')),
        ParamDef(key="channel", label=tr('Channel'), type="int", default=1, min=1, max=165,
                 description=tr('AP channel')),
        ParamDef(key="mode", label=tr('Mode'), type="enum", default="pixie", choices=["pixie", "brute"],
                 description=tr('pixie=Pixie Dust, brute=online brute-force')),
    ]

    def __init__(self) -> None:
        self._running = False
        self._param_screen: ParamScreen | None = None
        self._ctx: Any = None
        self._found_pin = ""
        self._found_psk = ""
        self._error: str | None = None
        self._log_lines: list[str] = []
        self._lock = threading.Lock()
        self._warning = WarningScreen()
        self._mon_iface: str | None = None

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if self._running:
            emit({"type": "line", "text": "wps attack is already running"})
            return

        bssid = str(args.get("bssid", "")).strip()
        if not bssid:
            emit({"type": "line", "text": "error: bssid is required"})
            return

        self._ctx = ctx
        self._enter_config(ctx)
        assert self._param_screen is not None
        self._param_screen.values["iface"] = str(args.get("iface", "wlan0mon"))
        self._param_screen.values["bssid"] = bssid
        self._param_screen.values["channel"] = int(args.get("channel", 1))
        self._param_screen.values["mode"] = str(args.get("mode", "pixie"))

        self._found_pin = ""
        self._found_psk = ""
        self._error = None
        self._log_lines = []
        self._running = True
        emit({"type": "line", "text": f"wps attack starting: bssid={bssid} "
                                       f"mode={self._param_screen.values['mode']}"})
        threading.Thread(target=self._attack_worker, daemon=True).start()

        reported = 0
        while self._running and not should_stop():
            with self._lock:
                lines = list(self._log_lines)
            for line in lines[reported:]:
                emit({"type": "line", "text": line})
            reported = len(lines)
            time.sleep(0.5)

        self._running = False
        if self._error:
            emit({"type": "line", "text": f"error: {self._error}"})
        emit({"type": "result", "data": {
            "pin": self._found_pin,
            "psk": self._found_psk,
            "log": list(self._log_lines),
        }})

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._warning = WarningScreen()
        self._nav_init("CONFIG")
        self._running = False
        self._param_screen = None
        self._found_pin = ""
        self._found_psk = ""
        self._error = None
        self._log_lines = []
        self._mon_iface = None

    def deinit(self, ctx: Any) -> None:
        self._running = False
        self._stop_monitor_mode(ctx)

    # ------------------------------------------------------------------
    # State transitions
    # ------------------------------------------------------------------

    def _enter_config(self, ctx: Any) -> None:
        ifaces = ctx.hal.sys_net_interfaces() or ["wlan0mon"]
        default_iface = ifaces[0] if ifaces else "wlan0mon"
        self._param_screen = ParamScreen(
            title=tr('WPS Attack'),
            params=[
                ParamDef(
                    key="iface", label=tr('Interface'), type="iface",
                    default=default_iface, choices=ifaces,
                    description=tr('Monitor-mode interface'),
                ),
                ParamDef(
                    key="bssid", label=tr('Target BSSID'), type="string",
                    default="",
                    description=tr('Target AP BSSID (required)'),
                ),
                ParamDef(
                    key="channel", label=tr('Channel'), type="int",
                    default=1, min=1, max=165,
                    description=tr('AP channel'),
                ),
                ParamDef(
                    key="mode", label=tr('Mode'), type="enum",
                    default="pixie", choices=["pixie", "brute"],
                    description=tr('pixie=Pixie Dust, brute=online brute-force'),
                ),
            ],
        )

    def _on_key_config(self, ctx: Any, key: str) -> str | None:
        if self._param_screen is None:
            return None
        if key == "BACK":
            return "BACK"
        result = self._param_screen.on_key(key)
        if result == "RUN":
            self._found_pin = ""
            self._found_psk = ""
            self._error = None
            self._log_lines = []
            self._running = True
            self._nav_push("STATUS")
            threading.Thread(target=self._attack_worker, daemon=True).start()
        return None

    def _on_key_status(self, ctx: Any, key: str) -> None:
        if key == "OK":
            self._running = False
        elif key == KEY1 and not self._running:
            self._found_pin = ""
            self._found_psk = ""
            self._error = None
            self._log_lines = []
            self._running = True
            threading.Thread(target=self._attack_worker, daemon=True).start()
        elif key == "BACK" and not self._running:
            self._nav_pop()

    # ------------------------------------------------------------------
    # Attack worker (all blocking I/O here)
    # ------------------------------------------------------------------

    def _build_argv(self) -> list[str]:
        if self._param_screen is None:
            return []
        v = self._param_screen.values
        iface = self._mon_iface or str(v.get("iface", "wlan0mon"))
        bssid = str(v.get("bssid", "")).strip()
        channel = str(v.get("channel", 1))
        mode = str(v.get("mode", "pixie"))

        argv = ["reaver", "-i", iface, "-b", bssid, "-c", channel, "-vv"]
        if mode == "pixie":
            argv += ["-K", "1"]
        return argv

    def _stop_monitor_mode(self, ctx: Any) -> None:
        """Hand the dongle back to managed mode. reaver needs an interface
        already in monitor mode — handing it a managed-mode interface races
        NetworkManager for ownership (confirmed on hardware for the identical
        bug in wifi_deauth.py). Mirrors device_finder.py / station_scan.py's
        enter_monitor_mode() use."""
        if self._mon_iface is not None and ctx is not None:
            try:
                exit_monitor_mode(ctx, self._mon_iface)
            except Exception:
                pass
            self._mon_iface = None

    def _parse_reaver_line(self, line: str) -> None:
        pin_m = _PIN_RE.search(line)
        if pin_m:
            self._found_pin = pin_m.group(1)
        psk_m = _PSK_RE.search(line)
        if psk_m:
            self._found_psk = psk_m.group(1)

    def _display_parser(self, line: str) -> str | None:
        if not line.strip():
            return None
        return line

    def _attack_worker(self) -> None:
        if self._param_screen is None:
            self._error = "No parameters configured"
            self._running = False
            return
        iface = str(self._param_screen.values.get("iface", "wlan0mon"))
        try:
            self._mon_iface = enter_monitor_mode(self._ctx, iface)
        except Exception as e:
            self._error = str(e)
            self._running = False
            return

        argv = self._build_argv()
        if not argv:
            self._error = "No parameters configured"
            self._running = False
            self._stop_monitor_mode(self._ctx)
            return
        try:
            def _on_line(line: str) -> None:
                line = line.rstrip()
                if not line:
                    return
                self._parse_reaver_line(line)
                parsed = self._display_parser(line)
                if parsed:
                    with self._lock:
                        self._log_lines.append(parsed)
                        if len(self._log_lines) > 50:
                            self._log_lines = self._log_lines[-50:]
                if self._found_pin or self._found_psk:
                    self._running = False

            code = self._ctx.hal.sys_spawn(argv, _on_line, lambda: not self._running)
            if code != 0 and not self._found_pin and not self._found_psk:
                self._error = f"reaver exited {code}"
        except Exception as exc:
            self._error = str(exc)
        finally:
            self._running = False
            self._stop_monitor_mode(self._ctx)

    # ------------------------------------------------------------------
    # Render
    # ------------------------------------------------------------------

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        _t = theme or Theme()
        c.rectangle([(0, 0), (img.width, img.height)], fill=_t.bg)
        if not self._warning.acknowledged:
            self._warning.render(c, img, _t)
            return
        if self.current_view == "CONFIG":
            self._render_config(c, img, _t)
        else:
            self._render_status(c, img, _t)

    def on_key(self, ctx: Any, key: str) -> str | None:
        if not self._warning.acknowledged:
            result = self._warning.on_key(key)
            if result == "BACK":
                return "BACK"
            if self._warning.acknowledged:
                self._enter_config(ctx)
            return None
        if self.current_view == "CONFIG":
            return self._on_key_config(ctx, key)
        else:
            self._on_key_status(ctx, key)
        return None

    # ------------------------------------------------------------------
    # Render helpers
    # ------------------------------------------------------------------

    def _render_header(self, c: ScaledDraw, img, title: str, _t) -> None:
        font = _default_font(_t.font_size_sm)
        c.rectangle([(0, 0), (img.width, _HEADER_H)], fill=_t.status_bg)
        c.line([(0, _HEADER_H), (img.width, _HEADER_H)], fill=_t.muted)
        c.text((_PAD_X, 3), title, fill=_t.accent, font=font)

    def _render_config(self, c: ScaledDraw, img, _t) -> None:
        self._render_header(c, img, tr('WPS ATTACK'), _t)
        if self._param_screen is not None:
            self._param_screen.render(c, img, _t)

    def _render_status(self, c: ScaledDraw, img, _t) -> None:
        font = _default_font(_t.font_size_sm)
        self._render_header(c, img, tr('WPS ATTACK'), _t)

        y = _HEADER_H + _PAD_Y + 4
        # ADR-0023: matches the footer branch below (action bar only when stopped).
        content_bottom = img.height - (HINT_H + _PAD_Y if self._running else ACTION_BAR_H + 1)

        # Status line
        if self._running:
            status_text, status_color = "RUNNING", INFO
        elif self._found_pin or self._found_psk:
            status_text, status_color = "SUCCESS", SUCCESS
        elif self._error:
            status_text, status_color = "FAILED", ERROR
        else:
            status_text, status_color = "STOPPED", _t.muted

        c.text((_PAD_X, y), tr('Status: {status_text}').format(status_text=status_text), fill=status_color, font=font)
        y += _ROW_H + 2

        # Credentials
        if self._found_pin:
            c.text((_PAD_X, y), tr('PIN: {value_0}').format(value_0=self._found_pin), fill=SUCCESS, font=font)
            y += _ROW_H
        if self._found_psk:
            c.text((_PAD_X, y), tr('PSK: {value_0}').format(value_0=self._found_psk[:30]), fill=SUCCESS, font=font)
            y += _ROW_H

        if self._error:
            c.text((_PAD_X, y), tr('ERR: {value_0}').format(value_0=self._error[:44]), fill=ERROR, font=font)
            y += _ROW_H

        # Live log — fill remaining space
        c.line([(0, y), (img.width, y)], fill=_t.muted)
        y += 2
        with self._lock:
            lines = list(self._log_lines)
        rows_avail = max(0, (content_bottom - y) // _ROW_H)
        for line in lines[-rows_avail:]:
            if y + _ROW_H > content_bottom:
                break
            c.text((_PAD_X, y), line[:52], fill=_t.muted, font=font)
            y += _ROW_H

        # Footer hints
        if self._running:
            render_key_hints(c, img, [("OK", tr('Stop'))], text_color=_t.muted)
        else:
            render_action_bar(c, img, [tr('Retry')], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)   # key 4
