from __future__ import annotations
from flint.core.i18n import N_, tr
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable


from flint.core.dependency import Dependency
from flint.core.nav_mixin import NavigationMixin
from flint.core.paths import flint_home
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import SUCCESS, ERROR, INFO
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.theme import Theme
from pixie.layout import text_row_height
from flint.ui.monitor_unavailable import MonitorGate
from pixie.screens.param_screen import ParamScreen, ParamDef
from pixie.screens.warning_screen import WarningScreen
from tools.wifi._iface import enter_monitor_mode, exit_monitor_mode, resolve_monitor_iface

# Custom flat header (title text at y=3, no gradient chrome); height derived
# from font metrics instead of a hand-picked literal (ADR-0020). Theme(), not
# pixie.tokens.TEXT_SIZE, is the source here — raw_color_guard bans tools/
# from importing raw tokens directly (Theme.font_size_xs == TEXT_SIZE["xs"]).
_HEADER_H = 3 + text_row_height(Theme().font_size_xs)
_PAD_X = 4
_PAD_Y = 2
_FOOTER_H = HINT_H  # ADR-0020: tracks render_key_hints' footer height

# Canonical loot directory (ADR-0034). The former hardcoded /root/loot path
# (with a ~/loot fallback for the non-root dev/emulator case) is gone: using
# flint_home(), which is already Path.home()-relative, makes root vs.
# non-root resolve to the right writable directory on its own.
_LOOT_DIR = flint_home() / "loot" / "Handshakes"


def _writable_loot_dir() -> Path:
    _LOOT_DIR.mkdir(parents=True, exist_ok=True)
    return _LOOT_DIR


@flint_tool
class HandshakeCapture(NavigationMixin):
    id = "handshake_capture"
    name = N_('Handshake Capture')
    category = N_('WiFi')
    icon = chr(0xF1EB)  # fa-wifi
    help_text = N_('Captures WPA/WPA2 4-way handshakes via deauth + sniff.\n\n# Controls\n▲▼      Select target AP\nOK      Start / stop capture\nESC     Exit\n')
    dependencies = [
        Dependency(name="airodump-ng", required=True),
        Dependency(name="aireplay-ng", required=False),
    ]

    cli_params: list[ParamDef] = [
        ParamDef(key="bssid", label=tr('AP BSSID'), type="string", default=""),
        ParamDef(key="channel", label=tr('Channel'), type="int", default=0, min=0, max=14),
        ParamDef(key="deauth", label=tr('Deauth'), type="bool", default=True),
        ParamDef(key="iface", label=tr('Iface'), type="string", default="wlan0mon"),
        ParamDef(key="write_prefix", label=tr('Save As'), type="string", default=""),
    ]

    def __init__(self) -> None:
        self._gate = MonitorGate()
        self._running = False
        self._error: str | None = None
        self._param_screen: ParamScreen | None = None
        self._ctx: Any = None
        self._status = ""
        self._eapol_count = 0
        self._cap_file: str | None = None
        self._stop_event = threading.Event()
        self._warning = WarningScreen()
        self._mon_iface: str | None = None
        self._capture_thread: threading.Thread | None = None

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if self._running:
            emit({"type": "line", "text": "handshake capture already running"})
            return
        monitor_iface = ctx.hal.wifi_monitor_iface()
        if monitor_iface is None:
            emit({"type": "line", "text": "monitor mode not available on this device"})
            emit({"type": "result", "data": {"error": "monitor mode not available"}})
            return

        write_prefix = str(args.get("write_prefix", "")).strip()
        if not write_prefix:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            write_prefix = str(_writable_loot_dir() / f"hs_{ts}")

        self._ctx = ctx
        self._param_screen = ParamScreen(
            title=tr('Handshake'),
            params=[
                ParamDef(key="bssid", label=tr('AP BSSID'), type="string",
                         default=str(args.get("bssid", ""))),
                ParamDef(key="channel", label=tr('Channel'), type="int",
                         default=int(args.get("channel", 0) or 0)),
                ParamDef(key="deauth", label=tr('Deauth'), type="bool",
                         default=bool(args.get("deauth", True))),
                ParamDef(key="iface", label=tr('Iface'), type="string",
                         default=str(args.get("iface", monitor_iface))),
                ParamDef(key="write_prefix", label=tr('Save As'), type="string",
                         default=write_prefix),
            ],
        )
        self._start_capture(ctx)
        emit({"type": "line",
              "text": f"handshake capture starting on {self._param_screen.values['iface']}"})

        reported = 0
        while self._running and not should_stop():
            if self._eapol_count > reported:
                emit({"type": "line", "text": f"handshake captured (eapol={self._eapol_count})"})
                reported = self._eapol_count
            time.sleep(0.5)

        self._stop_event.set()
        self._running = False
        if self._error:
            emit({"type": "line", "text": f"error: {self._error}"})
        emit({"type": "result", "data": {
            "eapol_count": self._eapol_count,
            "cap_file": self._cap_file,
            "error": self._error,
        }})

    def init(self, ctx: Any) -> None:
        self._gate.check(ctx)
        self._ctx = ctx
        self._warning = WarningScreen()
        self._nav_init("CONFIG")
        self._running = False
        self._error = None
        self._status = ""
        self._eapol_count = 0
        self._cap_file = None
        self._stop_event.clear()
        self._mon_iface = None

    def deinit(self, ctx: Any) -> None:
        self._running = False
        self._stop_event.set()
        # Join first: _capture_worker's own finally already calls
        # _stop_monitor_mode once sys_spawn() actually returns. Calling it
        # here first (as this used to) could hand the interface back to
        # managed mode while airodump-ng/aireplay-ng were still using it —
        # the exact NetworkManager-ownership race _stop_monitor_mode's own
        # docstring warns about, just reintroduced from this path. No
        # timeout: that race is worse than deinit() taking a moment longer.
        if self._capture_thread and self._capture_thread.is_alive():
            self._capture_thread.join()
        self._capture_thread = None
        self._stop_monitor_mode(ctx)
        self._ctx = None

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        if self._gate.blocked:
            self._gate.render(c, img, theme or Theme())
            return
        _t = theme or Theme()
        c.rectangle([(0, 0), (img.width, img.height)], fill=_t.bg)
        if not self._warning.acknowledged:
            self._warning.render(c, img, _t)
            return
        if self.current_view == "CONFIG":
            self._render_config(c, img, _t)
        else:
            self._render_capture(c, img, _t)

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self._gate.blocked:
            return self._gate.on_key(ctx, key)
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
            return self._on_key_capture(ctx, key)

    # ------------------------------------------------------------------
    # argv construction (testable without running threads)
    # ------------------------------------------------------------------

    def _build_airodump_argv(self) -> list[str]:
        if self._param_screen is None:
            return []
        v = self._param_screen.values
        iface = self._mon_iface or str(v.get("iface", "wlan0mon"))
        bssid = str(v.get("bssid", "")).strip()
        channel = v.get("channel", 0)
        prefix = str(v.get("write_prefix", "")).strip()

        argv = ["airodump-ng", "--output-format", "cap"]
        if bssid:
            argv += ["--bssid", bssid]
        if channel and int(channel) > 0:
            argv += ["-c", str(int(channel))]
        if prefix:
            argv += ["-w", prefix]
        argv.append(iface)
        return argv

    def _build_deauth_argv(self) -> list[str]:
        if self._param_screen is None:
            return []
        v = self._param_screen.values
        iface = self._mon_iface or str(v.get("iface", "wlan0mon"))
        bssid = str(v.get("bssid", "")).strip()

        argv = ["aireplay-ng", "--deauth", "5", "-a", bssid or "FF:FF:FF:FF:FF:FF", iface]
        return argv

    def _stop_monitor_mode(self, ctx: Any) -> None:
        """Hand the dongle back to managed mode. airodump-ng/aireplay-ng need
        an interface already in monitor mode — handing them a managed-mode
        interface races NetworkManager for ownership (confirmed on hardware
        for the identical bug in wifi_deauth.py). Mirrors device_finder.py /
        station_scan.py's enter_monitor_mode() use."""
        if self._mon_iface is not None and ctx is not None:
            try:
                exit_monitor_mode(ctx, self._mon_iface)
            except Exception:
                pass
            self._mon_iface = None

    # ------------------------------------------------------------------
    # State transitions
    # ------------------------------------------------------------------

    def _enter_config(self, ctx: Any) -> None:
        ifaces = ctx.hal.sys_net_interfaces() or ["wlan0mon"]
        fallback_iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0] if ifaces else "wlan0mon")
        default_iface = resolve_monitor_iface(ctx, fallback_iface)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_prefix = str(_writable_loot_dir() / f"hs_{ts}")

        self._param_screen = ParamScreen(
            title=tr('Handshake'),
            params=[
                ParamDef(
                    key="bssid", label=tr('AP BSSID'), type="string", default="",
                    description=tr('Target AP BSSID (required)'),
                ),
                ParamDef(
                    key="channel", label=tr('Channel'), type="int", default=0,
                    min=0, max=14,
                    description=tr('AP channel (0 = all)'),
                ),
                ParamDef(
                    key="deauth", label=tr('Deauth'), type="bool", default=True,
                    description=tr('Send deauth to force re-association'),
                ),
                ParamDef(
                    key="iface", label=tr('Iface'), type="iface",
                    default=default_iface, choices=ifaces,
                    description=tr('Monitor-mode interface'),
                ),
                ParamDef(
                    key="write_prefix", label=tr('Save As'), type="string",
                    default=default_prefix,
                    description=tr('Output .cap file prefix'),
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
            self._start_capture(ctx)
        return None

    def _on_key_capture(self, ctx: Any, key: str) -> str | None:
        if key in ("OK", "BACK"):
            self._running = False
            self._stop_event.set()
            return self._nav_pop()
        return None

    # ------------------------------------------------------------------
    # Worker
    # ------------------------------------------------------------------

    def _start_capture(self, ctx: Any) -> None:
        self._nav_push("CAPTURE")
        self._running = True
        self._error = None
        self._status = tr("Starting airodump-ng...")
        self._eapol_count = 0
        self._stop_event.clear()
        self._capture_thread = threading.Thread(target=self._capture_worker, daemon=True)
        self._capture_thread.start()

    def _capture_worker(self) -> None:
        try:
            if self._param_screen is None:
                self._error = "No parameters set"
                self._running = False
                return
            iface = str(self._param_screen.values.get("iface", "wlan0mon"))
            try:
                self._mon_iface = enter_monitor_mode(self._ctx, iface)
            except Exception as e:
                self._error = str(e)
                self._running = False
                return

            argv = self._build_airodump_argv()
            if not argv:
                self._error = "No parameters set"
                self._running = False
                return

            v = self._param_screen.values if self._param_screen else {}
            send_deauth = bool(v.get("deauth", False))
            bssid = str(v.get("bssid", "")).strip()

            self._status = tr("Capturing...")

            # Optional deauth burst
            if send_deauth and bssid:
                threading.Thread(
                    target=self._deauth_worker, args=(bssid,), daemon=True
                ).start()

            def _on_capture_line(line: str) -> None:
                if "EAPOL" in line or "WPA handshake" in line:
                    self._eapol_count += 1
                    self._status = tr("Handshake! ({count})").format(
                        count=self._eapol_count
                    )

            self._ctx.hal.sys_spawn(argv, _on_capture_line, self._stop_event.is_set)

            prefix = str(v.get("write_prefix", "")).strip()
            if prefix:
                self._cap_file = f"{prefix}-01.cap"
                self._status = tr("Saved: {filename}").format(
                    filename=Path(self._cap_file).name
                )
            else:
                self._status = tr("Done")

        except Exception as e:
            self._error = str(e)
        finally:
            self._running = False
            self._stop_monitor_mode(self._ctx)

    def _deauth_worker(self, bssid: str) -> None:
        import time
        time.sleep(2)  # let airodump-ng settle
        if self._stop_event.is_set():
            return
        argv = self._build_deauth_argv()
        try:
            self._ctx.hal.sys_exec(argv)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def _render_header(self, c: ScaledDraw, img, title: str, _t: Theme) -> None:
        font = _default_font(_t.font_size_xs)
        c.rectangle([(0, 0), (img.width, _HEADER_H)], fill=_t.status_bg)
        c.text((_PAD_X, 3), title, fill=_t.accent, font=font)

    def _render_config(self, c: ScaledDraw, img, _t: Theme) -> None:
        self._render_header(c, img, tr('HANDSHAKE CAPTURE'), _t)
        if self._param_screen is not None:
            self._param_screen.render(c, img, _t)

    def _render_capture(self, c: ScaledDraw, img, _t: Theme) -> None:
        font = _default_font(_t.font_size_xs)
        self._render_header(c, img, tr('HANDSHAKE CAPTURE'), _t)

        y = _HEADER_H + _PAD_Y + 4

        status_color = INFO if self._running else _t.muted
        indicator = "● " if self._running else "■ "
        c.text((_PAD_X, y), tr('{indicator}{value_1}').format(indicator=indicator, value_1=self._status[:38]), fill=status_color, font=font)
        y += 14

        c.line([(_PAD_X, y), (img.width - _PAD_X, y)], fill=_t.muted)
        y += 4

        if self._param_screen:
            v = self._param_screen.values
            bssid = str(v.get("bssid", "")).strip()
            iface = str(v.get("iface", ""))
            channel = v.get("channel", 0)
            c.text((_PAD_X, y), tr('AP:    {value_0}').format(value_0=bssid or '(any)'), fill=_t.fg, font=font)
            y += 12
            c.text((_PAD_X, y), tr('Iface: {iface}').format(iface=iface), fill=_t.muted, font=font)
            y += 12
            if channel and int(channel) > 0:
                c.text((_PAD_X, y), tr('Chan:  {channel}').format(channel=channel), fill=_t.muted, font=font)
                y += 12

        c.text(
            (_PAD_X, y),
            tr('EAPOL: {value_0}').format(value_0=self._eapol_count),
            fill=SUCCESS if self._eapol_count > 0 else _t.muted,
            font=font,
        )
        y += 12

        if self._cap_file:
            c.text((_PAD_X, y), tr('File: {value_0}').format(value_0=Path(self._cap_file).name[:32]), fill=SUCCESS, font=font)
            y += 12

        if self._error:
            c.text((_PAD_X, y), tr('ERR: {value_0}').format(value_0=self._error[:40]), fill=ERROR, font=font)

        hint_label = tr('Stop') if self._running else tr('Back')
        render_key_hints(c, img, [("OK", hint_label)], text_color=_t.muted)
