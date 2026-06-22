from __future__ import annotations
import threading
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import SUCCESS, WARNING, ERROR
from flint.ui.theme import Theme
from flint.ui.key_hints import render_key_hints


@flint_tool
class WifiScan:
    id = "wifi_scan"
    name = "Scan"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    help_text = """\
# Wi-Fi Scan
Scans for nearby Wi-Fi access points and displays their details.

# Controls
OK      Scan
▲▼      Scroll results
BACK    Exit
"""

    def __init__(self):
        self._aps: list[dict] = []
        self._scanning = False
        self._error: str | None = None

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._aps = []
        self._scanning = True
        self._error = None
        t = threading.Thread(target=self._scan_worker, daemon=True)
        t.start()

    def _scan_worker(self) -> None:
        try:
            self._aps = self._ctx.hal.wifi_scan()
        except Exception as e:
            self._error = str(e)
        finally:
            self._scanning = False

    def deinit(self, ctx) -> None:
        self._scanning = False
        self._aps = []

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        t = theme or Theme()
        # Content starts below header (AppShell handles header)
        y_start = t.status_bar_h + t.padding_y + 4
        font_base = _default_font(t.font_size_sm)
        font_mono = _default_font(t.font_size_xs)

        if self._scanning:
            c.text((t.padding_x, y_start), "SCANNING NETWORKS...", fill=WARNING, font=font_base)
            return

        if self._error:
            c.text((t.padding_x, y_start), f"ERROR: {self._error[:40]}", fill=ERROR, font=font_base)
            return

        if not self._aps:
            c.text((t.padding_x, y_start), "NO NETWORKS FOUND.", fill=t.muted, font=font_base)
            render_key_hints(c, img, [("OK", "Rescan")], text_color=t.muted)
            return

        c.text((t.padding_x, y_start), f"FOUND {len(self._aps)} NETWORKS:", fill=SUCCESS, font=font_base)

        y = y_start + 18
        for i, ap in enumerate(self._aps[:7]):
            ssid = ap.get("ssid", "?")[:16]
            rssi = ap.get("rssi", 0)
            sec  = ap.get("security", "?")[:4]
            c.text((t.padding_x, y), f"{ssid:<16} {rssi:>4}dBm {sec}", fill=t.fg, font=font_mono)
            y += t.font_size_xs + 4

        render_key_hints(c, img, [("OK", "Rescan")], text_color=t.muted)

    def on_key(self, ctx, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        if key == "OK" and not self._scanning:
            self._scanning = True
            self._error = None
            t = threading.Thread(target=self._scan_worker, daemon=True)
            t.start()
        return None
