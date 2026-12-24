from __future__ import annotations
from flint.core.i18n import N_, tr
import threading
import time
from datetime import datetime
from typing import Any, Callable


from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import ERROR, SUCCESS, WARNING
from flint.ui.key_hints import HINT_H, render_key_hints
from flint.ui.theme import Theme
from pixie.layout import text_row_height
from flint.ui.monitor_source_gate import MonitorSourceGate
from pixie.screens.param_screen import ParamDef
from pixie.widgets import ScrollableTable, ROW_H
from tools.wifi._iface import enter_monitor_mode, exit_monitor_mode, monitor_source_ready

# Custom flat header (title text at y=3, no gradient chrome); height derived
# from font metrics instead of a hand-picked literal (ADR-0020). Theme(), not
# pixie.tokens.TEXT_SIZE, is the source here — raw_color_guard bans tools/
# from importing raw tokens directly (Theme.font_size_xs == TEXT_SIZE["xs"]).
_HEADER_H = 3 + text_row_height(Theme().font_size_xs)
_PAD_X = 4
_PAD_Y = 2
_ROW_H = ROW_H  # ADR-0020: tracks pixie.widgets.scrollable_table's row height

@flint_tool
class MACTracker:
    id = "mac_tracker"
    name = N_('MAC TRACKER')
    category = N_('WiFi')
    icon = chr(0xF05B)  # fa-crosshairs
    help_text = N_('Tracks device presence by monitoring 802.11 probe frames.\n\n# Controls\nOK      Start / stop\n▲▼      Scroll list\nESC     Exit\n')

    cli_params: list[ParamDef] = []

    def __init__(self) -> None:
        self._gate = MonitorSourceGate()
        self._lock = threading.Lock()
        self._seen: dict[str, dict] = {}
        self._target_mac: str = ""
        self._running = False
        self._error: str | None = None
        self._ctx: Any = None
        self._iface: str = ""
        self._mon_iface: str | None = None
        self._worker_thread: threading.Thread | None = None
        # Column widths derived from the live font instead of flat pixel
        # literals tuned against the old 9px font — at 12px (ADR-0020) a
        # fixed-format MAC ("00:11:22:33:44:55", 17 chars) no longer fit in
        # 96px and bled into the "Last Seen" column. Each width covers
        # whichever is wider, the header label or the data ("Last Seen" the
        # header is itself a char longer than "00:00:00" the data).
        xs_font = _default_font(Theme().font_size_xs)
        mac_w = int(xs_font.getlength(max("MAC", "00:11:22:33:44:55", key=len))) + 8
        seen_w = int(xs_font.getlength(max("Last Seen", "00:00:00", key=len))) + 8
        self._table = ScrollableTable(
            columns=[tr('MAC'), tr('Last Seen'), tr('RSSI'), tr('Frames')],
            col_widths=[mac_w, seen_w, 40, 40],
        )

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if self._running:
            emit({"type": "line", "text": "mac tracker already running"})
            return
        if not monitor_source_ready(ctx):
            emit({"type": "line", "text": "monitor mode not available on this device"})
            emit({"type": "result", "data": {"error": "monitor mode not available"}})
            return

        self._ctx = ctx
        self._error = None
        ifaces = ctx.hal.sys_net_interfaces() or []
        self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0] if ifaces else "wlan0")
        self._running = True
        t = threading.Thread(target=self._worker, args=(self._iface,), daemon=True)
        t.start()
        emit({"type": "line", "text": f"mac tracker starting on {self._iface}"})

        while self._running and not should_stop():
            time.sleep(0.5)

        self._running = False
        t.join(timeout=2.0)

        with self._lock:
            error = self._error
            seen = {
                mac: {
                    "first_seen": entry["first_seen"].isoformat(),
                    "last_seen": entry["last_seen"].isoformat(),
                    "rssi": entry["rssi"],
                    "frames": entry["frames"],
                }
                for mac, entry in self._seen.items()
            }
        if error:
            emit({"type": "line", "text": f"error: {error}"})
        emit({"type": "result", "data": {"seen": seen, "error": error}})

    def init(self, ctx: Any) -> None:
        self._gate.check(ctx)
        self._ctx = ctx
        self._error = None
        ifaces = ctx.hal.sys_net_interfaces() or []
        self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0] if ifaces else "wlan0")
        self._running = True
        self._worker_thread = threading.Thread(target=self._worker, args=(self._iface,), daemon=True)
        self._worker_thread.start()

    def _worker(self, iface: str) -> None:
        try:
            mon_iface = enter_monitor_mode(self._ctx, iface)
            self._mon_iface = mon_iface
            self._ctx.hal.wifi_sniff_probes(mon_iface, self._on_frame, lambda: not self._running)
        except Exception as e:
            with self._lock:
                self._error = str(e)
        finally:
            self._running = False
            if self._mon_iface is not None:
                try:
                    exit_monitor_mode(self._ctx, self._mon_iface)
                except Exception:
                    pass
                self._mon_iface = None

    def _on_frame(self, mac: str, ssid: str, rssi: "int | None") -> None:
        now = datetime.now()
        rssi_val = rssi if rssi is not None else 0
        with self._lock:
            if mac in self._seen:
                self._seen[mac]["last_seen"] = now
                self._seen[mac]["rssi"] = rssi_val
                self._seen[mac]["frames"] += 1
            else:
                self._seen[mac] = {
                    "first_seen": now,
                    "last_seen": now,
                    "rssi": rssi_val,
                    "frames": 1,
                }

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
        font_sm = _default_font(_t.font_size_sm)
        font_xs = _default_font(_t.font_size_xs)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        c.rectangle([(0, 0), (w, _HEADER_H)], fill=_t.status_bg)
        title = tr('MAC TRACKER')
        with self._lock:
            count = len(self._seen)
        status_color = WARNING if self._running else (SUCCESS if not self._error else ERROR)
        status_text = tr('SCANNING') if self._running else (tr('ERROR') if self._error else tr('IDLE'))
        c.text((_PAD_X, 3), title, font=font_sm, fill=_t.fg)
        c.text((w - 80, 3), tr('{status_text} ({count})').format(status_text=status_text, count=count), font=font_sm, fill=status_color)
        c.line([(0, _HEADER_H), (w, _HEADER_H)], fill=_t.muted)

        if self._error:
            c.text((_PAD_X, _HEADER_H + _PAD_Y + 4), tr('ERR: {value_0}').format(value_0=self._error[:42]), font=font_xs, fill=ERROR)
            render_key_hints(c, img, hints=[("OK", tr('Retry')), ("ESC", tr('Exit'))], text_color=_t.muted)
            return

        content_top = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y

        with self._lock:
            rows = [
                [
                    mac,
                    entry["last_seen"].strftime("%H:%M:%S"),
                    str(entry["rssi"]),
                    str(entry["frames"]),
                ]
                for mac, entry in self._seen.items()
            ]

        if self._target_mac:
            highlighted = [r for r in rows if r[0] == self._target_mac]
            others = [r for r in rows if r[0] != self._target_mac]
            rows = highlighted + others

        self._table.rows = rows
        self._table.render(
            # 4th element is a height, not content_bottom's absolute y — the
            # table's own max_rows math (h // _ROW_H) was overestimating how
            # many rows fit by content_top's worth of pixels, which could
            # walk rows into the footer once there were enough of them.
            c, img,
            rect=(0, content_top, w, content_bottom - content_top),
        )

        hints: list[tuple[str, str]] = []
        if not self._running:
            hints.append(("OK", tr("Scan")))
        else:
            hints.append(("OK", tr("Stop")))
        hints += [("▲▼", tr("Scroll")), ("ESC", tr("Exit"))]
        render_key_hints(c, img, hints=hints, text_color=_t.muted)

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self._gate.blocked:
            return self._gate.on_key(ctx, key)
        if key == "OK":
            if not self._running:
                self._error = None
                self._running = True
                self._worker_thread = threading.Thread(target=self._worker, args=(self._iface,), daemon=True)
                self._worker_thread.start()
            else:
                self._running = False
        elif key in ("UP", "DOWN"):
            self._table.on_key(key)
        elif key == "BACK":
            self._running = False
            return "BACK"
        return None
