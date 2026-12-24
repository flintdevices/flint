from __future__ import annotations
from flint.core.i18n import N_, tr
import threading
import time
from typing import Any, Callable


from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import ERROR, INFO
from flint.ui.key_hints import render_key_hints
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from flint.ui.monitor_source_gate import MonitorSourceGate
from pixie.screens.param_screen import ParamDef
from pixie.widgets import ScrollableTable
from tools.wifi._iface import enter_monitor_mode, exit_monitor_mode, monitor_source_ready

_HEADER_H = HEADER_H  # ADR-0020: tracks the draw_tool_header strip height
_PAD_X = 4
_PAD_Y = 2

_COL_HEADERS = [N_('Name'),  N_('Face'),   N_('Pwnd'), N_('RSSI')]
_COL_WIDTHS  = [80,      80,       48,     48]


@flint_tool
class PwnagotchiDetector:
    id = "pwnagotchi"
    name = N_('PWNAGOTCHI')
    category = N_('WiFi')
    icon = chr(0xF6E2)  # fa-ghost
    help_text = N_('AI-driven WPA handshake harvester companion integration.\n\n# Controls\nOK      Start / stop\nESC     Exit\n')

    cli_params: list[ParamDef] = [
        ParamDef(key="iface", label=tr('Iface'), type="string", default="wlan0"),
    ]

    def __init__(self) -> None:
        self._gate = MonitorSourceGate()
        self._running = False
        self._error: str | None = None
        self._iface: str = ""
        self._peers: dict[str, dict] = {}
        self._stop_event = threading.Event()
        self._table: ScrollableTable | None = None
        self._ctx: Any = None
        self._mon_iface: str | None = None

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if not monitor_source_ready(ctx):
            emit({"type": "line", "text": "monitor mode not available on this device"})
            return
        if self._running:
            emit({"type": "line", "text": "pwnagotchi detector is already running"})
            return

        self._ctx = ctx
        self._error = None
        self._peers = {}
        self._stop_event = threading.Event()
        self._iface = str(args.get("iface", "wlan0"))
        self._start_scan()
        emit({"type": "line", "text": f"pwnagotchi detector starting: iface={self._iface}"})

        while self._running and not should_stop():
            time.sleep(0.5)

        self._stop_event.set()
        self._running = False
        if self._error:
            emit({"type": "line", "text": f"error: {self._error}"})
        emit({"type": "result", "data": {"peers": list(self._peers.values())}})

    def init(self, ctx: Any) -> None:
        self._gate.check(ctx)
        self._ctx = ctx
        self._running = False
        self._error = None
        self._peers = {}
        self._stop_event = threading.Event()
        self._table = None
        ifaces = ctx.hal.sys_net_interfaces() or []
        self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0] if ifaces else "wlan0mon")
        self._start_scan()

    def deinit(self, ctx: Any) -> None:
        self._stop_event.set()
        self._running = False
        # Tear monitor mode down here, with the ctx this call was given —
        # not self._ctx, which this method is about to clear and which the
        # worker thread's own teardown (in its finally block, below) would
        # otherwise race against: nulling self._ctx first made the worker's
        # exit_monitor_mode(self._ctx, ...) call silently no-op on a None
        # ctx, permanently stranding the interface in monitor mode
        # (confirmed on hardware).
        if self._mon_iface is not None:
            try:
                exit_monitor_mode(ctx, self._mon_iface)
            except Exception:
                pass
            self._mon_iface = None
        self._ctx = None

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self._gate.blocked:
            return self._gate.on_key(ctx, key)
        if key == "OK":
            if self._running:
                self._stop_event.set()
                self._running = False
            else:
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

        draw_tool_header(c, img, tr('PWNAGOTCHI'), title_color=_t.accent, bg_color=_t.status_bg)

        status_color = INFO if self._running else _t.muted
        status_text = tr('LIVE') if self._running else tr('IDLE')
        c.text((w - 30, 3), status_text, font=font_sm, fill=status_color)

        if self._error:
            c.text((_PAD_X, _HEADER_H + 8), tr('ERR: {value_0}').format(value_0=self._error[:44]), font=font_xs, fill=ERROR)
            render_key_hints(c, img, [("OK", tr('Retry')), ("ESC", tr('Exit'))], text_color=_t.muted)
            return

        content_top = _HEADER_H + _PAD_Y
        content_bottom = h - 14 - _PAD_Y

        if not self._peers:
            msg = tr('Scanning...') if self._running else tr('No peers found')
            c.text((_PAD_X, content_top + 8), msg, font=font_xs, fill=_t.muted)
        else:
            rows = [
                [
                    p.get("name", "")[:10],
                    p.get("face", ""),
                    str(p.get("pwnd_tot", 0)),
                    str(p.get("rssi", 0)),
                ]
                for p in self._peers.values()
            ]
            if self._table is None:
                self._table = ScrollableTable(
                    columns=[tr(column) for column in _COL_HEADERS],
                    col_widths=_COL_WIDTHS,
                    rows=rows,
                )
            else:
                self._table.rows = rows

            table_rect = (_PAD_X, content_top, w - _PAD_X, content_bottom - content_top)
            self._table.render(c, img, table_rect)

        hint = [("OK", tr('Stop')), ("ESC", tr('Exit'))] if self._running else [("OK", tr('Scan')), ("ESC", tr('Exit'))]
        render_key_hints(c, img, hint, text_color=_t.muted)

    def _start_scan(self) -> None:
        self._running = True
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self) -> None:
        def on_peer(peer: dict) -> None:
            key = peer.get("bssid", "")
            self._peers[key] = peer

        try:
            self._mon_iface = enter_monitor_mode(self._ctx, self._iface)
            self._ctx.hal.wifi_sniff_pwnagotchi(
                self._mon_iface,
                on_peer,
                lambda: self._stop_event.is_set(),
            )
        except Exception as e:
            self._error = str(e)
        finally:
            self._running = False
            # deinit() may already have torn this down (and cleared ctx) —
            # self._mon_iface being None here means it won — nothing left
            # for this thread to do.
            if self._mon_iface is not None and self._ctx is not None:
                try:
                    exit_monitor_mode(self._ctx, self._mon_iface)
                except Exception:
                    pass
                self._mon_iface = None
