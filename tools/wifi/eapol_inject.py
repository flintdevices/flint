from __future__ import annotations
from flint.core.i18n import N_, tr
import threading
import time
from typing import Any, Callable


from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import ERROR, INFO
from flint.ui.key_hints import ACTION_BAR_H, render_action_bar, render_key_hints
from pixie.keys import KEY1, KEY2
from flint.ui.primitives import draw_tool_header, draw_badge, HEADER_H
from flint.ui.theme import Theme
from flint.ui.monitor_unavailable import MonitorGate
from pixie.screens.param_screen import ParamDef
from pixie.widgets import ScrollableTable
from tools.wifi._iface import enter_monitor_mode, exit_monitor_mode

_PAD_X    = 4
_PAD_Y    = 2

_MODES = ("passive", "active")


@flint_tool
class EapolInjectTool:
    id = "eapol_inject"
    name = N_('EAPOL Inject')
    category = N_('WiFi')
    icon = chr(0xF1EB)  # fa-wifi
    help_text = N_('Injects EAPOL deauthentication frames to force handshakes.\n\n# Controls\nOK / 4  Start / stop\n5       Switch mode\nESC     Exit\n')

    cli_params: list[ParamDef] = [
        ParamDef(key="iface", label=tr('Iface'), type="string", default="wlan0mon"),
        ParamDef(key="mode", label=tr('Mode'), type="enum", default="passive", choices=list(_MODES)),
    ]

    def __init__(self) -> None:
        self._gate = MonitorGate()
        self._mode: str = "passive"
        self._running: bool = False
        self._error: str | None = None
        self._stop_flag: bool = False
        self._total_frames: int = 0
        self._complete_hs: int = 0
        self._scroll_offset: int = 0
        # bssid -> {"msg1": bool, "msg2": bool, "msg3": bool, "msg4": bool, "client": str, "ch": int}
        self._aps: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._ctx: Any = None
        self._iface: str = "wlan0mon"
        self._mon_iface: str | None = None

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if ctx.hal.wifi_monitor_iface() is None:
            emit({"type": "line", "text": "monitor mode not available on this device"})
            return
        if self._running:
            emit({"type": "line", "text": "eapol inject is already running"})
            return

        self._ctx = ctx
        self._error = None
        self._stop_flag = False
        self._total_frames = 0
        self._complete_hs = 0
        self._aps = {}
        self._iface = str(args.get("iface", "wlan0mon"))
        mode = str(args.get("mode", "passive"))
        self._mode = mode if mode in _MODES else "passive"
        self._running = True
        threading.Thread(target=self._sniff_worker, daemon=True).start()
        emit({"type": "line", "text": f"eapol inject starting: iface={self._iface} "
                                       f"mode={self._mode}"})

        while self._running and not should_stop():
            time.sleep(0.5)

        self._stop_flag = True
        self._running = False
        if self._error:
            emit({"type": "line", "text": f"error: {self._error}"})
        with self._lock:
            aps_snapshot = dict(self._aps)
        emit({"type": "result", "data": {
            "total_frames": self._total_frames,
            "complete_handshakes": self._complete_hs,
            "aps": aps_snapshot,
        }})

    def init(self, ctx: Any) -> None:
        self._gate.check(ctx)
        self._ctx = ctx
        self._error = None
        self._stop_flag = False
        self._total_frames = 0
        self._complete_hs = 0
        self._scroll_offset = 0
        self._aps = {}
        ifaces = ctx.hal.sys_net_interfaces() or []
        self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0] if ifaces else "wlan0mon")
        self._running = True
        threading.Thread(target=self._sniff_worker, daemon=True).start()

    def deinit(self, ctx: Any) -> None:
        self._stop_flag = True
        self._running = False
        self._stop_monitor_mode()
        self._ctx = None

    def render(self, c: ScaledDraw, img, theme: Any = None) -> None:
        if self._gate.blocked:
            self._gate.render(c, img, theme or Theme())
            return
        _t = theme or Theme()
        w, h = img.width, img.height

        font_xs = _default_font(_t.font_size_xs)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        draw_tool_header(c, img, tr('EAPOL INJECT'), title_color=_t.accent, bg_color=_t.status_bg)

        content_top = HEADER_H + _PAD_Y + 2
        content_bottom = h - ACTION_BAR_H - 1  # ADR-0023: only reached by the always-action-bar path

        # Drawn in the content area (y >= content_top), not the header:
        # AppShell paints the global status bar over y < theme.status_bar_h
        # *after* the tool renders (pixie/app_shell.py), so a badge inside
        # draw_tool_header's own HEADER_H strip is clipped to a sliver. The
        # stats row below is short and left-aligned, leaving the top-right
        # corner free — draw=c is required for correct scaling under the
        # emulator's HiDPI scale (flint/config.py, EMULATOR_SCALE=2).
        mode_badge = tr('ACTIVE') if self._mode == "active" else tr('PASSIVE')
        badge_variant = "warning" if self._mode == "active" else "cyan"
        # draw_badge defaults to font_size_xs internally — measure with the
        # same font instead of a flat "6px per char" guess (ADR-0020).
        badge_w = int(font_xs.getlength(mode_badge)) + 8
        draw_badge(img, (w - badge_w - 4, content_top, w - 4, content_top + 14),
                   mode_badge, draw=c, variant=badge_variant)

        with self._lock:
            total = self._total_frames
            complete = self._complete_hs
            rows = list(self._aps.items())
            running = self._running
            error = self._error

        # Stats row
        status_color = INFO if running else _t.muted
        indicator = "● " if running else "■ "
        c.text(
            (_PAD_X, content_top),
            tr('{indicator}Frames: {total}  Complete: {complete}').format(indicator=indicator, total=total, complete=complete),
            font=font_xs,
            fill=status_color,
        )
        content_top += 12

        if error:
            c.text((_PAD_X, content_top), tr('ERR: {value_0}').format(value_0=error[:42]), font=font_xs, fill=ERROR)
            render_key_hints(c, img, hints=[("OK", tr('Restart')), ("ESC", tr('Exit'))], text_color=_t.muted)
            return

        c.line([(0, content_top), (w, content_top)], fill=_t.muted)
        content_top += 2

        if not rows:
            msg = tr('Sniffing...') if running else tr('No frames captured')
            c.text((_PAD_X, content_top + 8), msg, font=font_xs, fill=_t.muted)
        else:
            # Build table: BSSID | Client | M1 M2 M3 M4
            col_w = [100, 100, 16, 16, 16, 16]
            headers = [tr('BSSID'), tr('Client'), tr('1'), tr('2'), tr('3'), tr('4')]
            table_rows: list[list[str]] = []
            visible_rows = rows[self._scroll_offset:]
            for bssid, info in visible_rows:
                short_bssid = bssid[-8:]
                short_client = str(info["client"])[-8:] if info["client"] else "?"
                m = [
                    "✓" if info["msg1"] else "·",
                    "✓" if info["msg2"] else "·",
                    "✓" if info["msg3"] else "·",
                    "✓" if info["msg4"] else "·",
                ]
                table_rows.append([short_bssid, short_client] + m)

            table = ScrollableTable(
                columns=headers,
                rows=table_rows,
                col_widths=col_w,
                scroll_offset=self._scroll_offset,
            )
            table_rect = (
                _PAD_X,
                content_top,
                w - _PAD_X * 2,
                content_bottom - content_top,
            )
            table.render(c, img, table_rect)

        render_action_bar(c, img, [tr('Start') if not running else tr('Stop'), tr('Mode')], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)   # keys 4, 5

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self._gate.blocked:
            return self._gate.on_key(ctx, key)
        if key == KEY1:                 # slot 1 mirrors OK (Start/Stop) — ADR-0022
            key = "OK"
        if key == "OK":
            if self._running:
                self._stop_flag = True
                self._running = False
            else:
                self._stop_flag = False
                self._running = True
                threading.Thread(target=self._sniff_worker, daemon=True).start()
        elif key == KEY2:
            idx = _MODES.index(self._mode)
            self._mode = _MODES[(idx + 1) % len(_MODES)]
        elif key == "DOWN":
            with self._lock:
                max_offset = max(0, len(self._aps) - 5)
            self._scroll_offset = min(self._scroll_offset + 1, max_offset)
        elif key == "UP":
            self._scroll_offset = max(0, self._scroll_offset - 1)
        elif key == "BACK":
            self._stop_flag = True
            self._running = False
            return "BACK"
        return None

    def _sniff_worker(self) -> None:
        try:
            self._mon_iface = enter_monitor_mode(self._ctx, self._iface)
            self._iface = self._mon_iface
            self._ctx.hal.wifi_sniff_eapol(
                self._iface,
                self._on_eapol_frame,
                self._should_stop,
            )
        except Exception as e:
            with self._lock:
                self._error = str(e)
        finally:
            self._running = False
            self._stop_monitor_mode()

    def _stop_monitor_mode(self) -> None:
        """Hand the dongle back to managed mode. scapy's sniff()/sendp() need
        an interface already in monitor mode to see/inject raw 802.11 frames
        — handing them a managed-mode interface silently captures/sends
        nothing useful (no RadioTap, no raw 802.11 header) rather than
        failing loudly, same bug class fixed in wifi_deauth.py. Mirrors
        device_finder.py / station_scan.py's enter_monitor_mode() use."""
        if self._mon_iface is not None and self._ctx is not None:
            try:
                exit_monitor_mode(self._ctx, self._mon_iface)
            except Exception:
                pass
            self._mon_iface = None

    def _should_stop(self) -> bool:
        return self._stop_flag

    def _on_eapol_frame(self, frame: dict) -> None:
        bssid = frame.get("bssid", "")
        client = frame.get("client_mac", "")
        msg_num = frame.get("msg_num", 0)
        channel = frame.get("channel", 0)

        with self._lock:
            self._total_frames += 1
            if bssid not in self._aps:
                self._aps[bssid] = {
                    "msg1": False, "msg2": False, "msg3": False, "msg4": False,
                    "client": client, "ch": channel,
                }
            ap = self._aps[bssid]
            if client:
                ap["client"] = client
            if msg_num == 1:
                ap["msg1"] = True
            elif msg_num == 2:
                ap["msg2"] = True
            elif msg_num == 3:
                ap["msg3"] = True
            elif msg_num == 4:
                ap["msg4"] = True

            # Count complete handshakes
            self._complete_hs = sum(
                1 for v in self._aps.values()
                if v["msg1"] and v["msg2"] and v["msg3"] and v["msg4"]
            )

        # Active mode: inject Msg1 back toward client after we see Msg2
        if self._mode == "active" and msg_num == 2 and client and bssid:
            threading.Thread(
                target=self._inject_msg1,
                args=(bssid, client, channel),
                daemon=True,
            ).start()

    def _inject_msg1(self, bssid: str, client_mac: str, channel: int) -> None:
        try:
            self._ctx.hal.wifi_inject_eapol_msg1(
                interface=self._iface,
                bssid=bssid,
                client_mac=client_mac,
                channel=channel,
            )
        except Exception:
            pass  # best-effort; injection failures are non-fatal
