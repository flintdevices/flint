import threading
from datetime import datetime
from typing import Any

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.display.theme import (
    BG_SECONDARY, ERROR, STONE_700, SUCCESS,
    TEXT_PRIMARY, VOID, WARNING,
    load_font,
)
from flint.ui.key_hints import HINT_H, render_key_hints
from flint.ui.widgets import ScrollableTable

_HEADER_H = 18
_PAD_X = 4
_PAD_Y = 2
_ROW_H = 14

@flint_tool
class MACTracker:
    id = "mac_tracker"
    name = "MAC TRACKER"
    category = "WiFi"
    icon = chr(0xF05B)  # fa-crosshairs

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seen: dict[str, dict] = {}
        self._target_mac: str = ""
        self._running = False
        self._error: str | None = None
        self._ctx: Any = None
        self._table = ScrollableTable(
            columns=["MAC", "Last Seen", "RSSI", "Frames"],
            col_widths=[96, 80, 40, 40],
        )

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._error = None
        self._running = True
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self) -> None:
        try:
            ifaces = self._ctx.hal.sys_net_interfaces()
            wlan = next((i for i in ifaces if i.startswith("wlan")), "wlan0")
            mon_iface = self._ctx.hal.wifi_monitor_mode(wlan)
            self._ctx.hal.wifi_sniff_probes(mon_iface, self._on_frame, lambda: not self._running)
        except Exception as e:
            with self._lock:
                self._error = str(e)
        finally:
            self._running = False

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

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        w, h = img.width, img.height
        font_sm = load_font("sm")
        font_xs = load_font("xs")

        draw.rectangle([(0, 0), (w, h)], fill=VOID)

        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        title = "MAC TRACKER"
        with self._lock:
            count = len(self._seen)
        status_color = WARNING if self._running else (SUCCESS if not self._error else ERROR)
        status_text = "SCANNING" if self._running else ("ERROR" if self._error else "IDLE")
        draw.text((_PAD_X, 3), title, font=font_sm, fill=TEXT_PRIMARY)
        draw.text((w - 80, 3), f"{status_text} ({count})", font=font_sm, fill=status_color)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)

        if self._error:
            draw.text((_PAD_X, _HEADER_H + _PAD_Y + 4), f"ERR: {self._error[:42]}", font=font_xs, fill=ERROR)
            render_key_hints(draw, img, hints=[("OK", "Retry"), ("BACK", "Exit")])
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
            draw, img,
            rect=(0, content_top, w, content_bottom),
        )

        hints: list[tuple[str, str]] = []
        if not self._running:
            hints.append(("OK", "Scan"))
        else:
            hints.append(("OK", "Stop"))
        hints += [("▲▼", "Scroll"), ("BACK", "Exit")]
        render_key_hints(draw, img, hints=hints)

    def on_key(self, ctx: Any, key: str) -> str | None:
        if key == "OK":
            if not self._running:
                self._error = None
                self._running = True
                threading.Thread(target=self._worker, daemon=True).start()
            else:
                self._running = False
        elif key in ("UP", "DOWN"):
            self._table.on_key(key)
        elif key == "BACK":
            self._running = False
            return "BACK"
        return None
