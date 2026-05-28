import threading
from PIL import Image, ImageDraw
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw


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
        draw.rectangle([0, 0, img.width, img.height], fill=(5, 5, 20))
        draw.text((4, 4), "Wi-Fi Scan", fill=(100, 200, 255))

        if self._scanning:
            draw.text((4, 24), "Scanning...", fill=(200, 200, 100))
            return

        if self._error:
            draw.text((4, 24), f"Error: {self._error[:40]}", fill=(255, 80, 80))
            return

        if not self._aps:
            draw.text((4, 24), "No APs found. Press OK to rescan.", fill=(180, 180, 180))
            return

        draw.text((4, 24), f"Found {len(self._aps)} networks:", fill=(180, 255, 180))
        for i, ap in enumerate(self._aps[:7]):
            y = 40 + i * 18
            ssid = ap.get("ssid", "?")[:16]
            rssi = ap.get("rssi", 0)
            sec  = ap.get("security", "?")[:4]
            draw.text((4, y), f"{ssid:<16} {rssi:>4}dBm {sec}", fill=(200, 200, 200))

    def on_key(self, ctx, key: str) -> None:
        if key == "OK" and not self._scanning:
            self._scanning = True
            self._error = None
            t = threading.Thread(target=self._scan_worker, daemon=True)
            t.start()
