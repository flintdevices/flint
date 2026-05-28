import threading
from PIL import Image
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import THEME, SUCCESS, WARNING, ERROR, TEXT_MUTED


@flint_tool
class WifiScan:
    id = "wifi_scan"
    name = "Wi-Fi Scan"
    category = "WiFi"
    icon = None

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

    def render(self, draw: ScaledDraw, img: Image.Image) -> None:
        t = THEME
        # Content starts below header (AppShell handles header)
        y_start = t.status_bar_h + t.padding_y + 4
        font_base = _default_font(t.font_size_sm)
        font_mono = _default_font(t.font_size_xs)

        if self._scanning:
            draw.text((t.padding_x, y_start), "SCANNING NETWORKS...", fill=WARNING, font=font_base)
            return

        if self._error:
            draw.text((t.padding_x, y_start), f"ERROR: {self._error[:40]}", fill=ERROR, font=font_base)
            return

        if not self._aps:
            draw.text((t.padding_x, y_start), "NO NETWORKS FOUND.", fill=TEXT_MUTED, font=font_base)
            draw.text((t.padding_x, y_start + 20), "PRESS [OK] TO RESCAN", fill=t.accent, font=font_base)
            return

        draw.text((t.padding_x, y_start), f"FOUND {len(self._aps)} NETWORKS:", fill=SUCCESS, font=font_base)
        
        y = y_start + 18
        for i, ap in enumerate(self._aps[:7]):
            ssid = ap.get("ssid", "?")[:16]
            rssi = ap.get("rssi", 0)
            sec  = ap.get("security", "?")[:4]
            draw.text((t.padding_x, y), f"{ssid:<16} {rssi:>4}dBm {sec}", fill=t.fg, font=font_mono)
            y += t.font_size_xs + 4

        # Footer Actions
        back_text = "[OK] RESCAN"
        tw = draw._draw.textlength(back_text, font=font_mono)
        draw.text(
            (DISPLAY_WIDTH - tw - t.padding_x, img.height - t.font_size_xs - 6), 
            back_text, 
            fill=t.accent, 
            font=font_mono
        )

    def on_key(self, ctx, key: str) -> None:
        if key == "OK" and not self._scanning:
            self._scanning = True
            self._error = None
            t = threading.Thread(target=self._scan_worker, daemon=True)
            t.start()

# For DISPLAY_WIDTH used in footer
from flint.display.config import DISPLAY_WIDTH
