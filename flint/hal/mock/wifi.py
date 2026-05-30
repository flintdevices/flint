import random
import time
from typing import Any, Callable


_MOCK_APS: list[dict[str, Any]] = [
    {"ssid": "FlintLab",      "bssid": "AA:BB:CC:DD:EE:01", "rssi": -45, "channel": 6,  "security": "WPA2"},
    {"ssid": "GuestNetwork",  "bssid": "AA:BB:CC:DD:EE:02", "rssi": -62, "channel": 1,  "security": "WPA2"},
    {"ssid": "NETGEAR-5G",    "bssid": "AA:BB:CC:DD:EE:03", "rssi": -71, "channel": 36, "security": "WPA3"},
    {"ssid": "xfinitywifi",   "bssid": "AA:BB:CC:DD:EE:04", "rssi": -80, "channel": 11, "security": "OPEN"},
    {"ssid": "TP-Link_2EF0",  "bssid": "AA:BB:CC:DD:EE:05", "rssi": -55, "channel": 6,  "security": "WPA2"},
    {"ssid": "Linksys00435",  "bssid": "AA:BB:CC:DD:EE:06", "rssi": -68, "channel": 11, "security": "WPA"},
    {"ssid": "FBI_Surveillance_Van_4", "bssid": "AA:BB:CC:DD:EE:07", "rssi": -72, "channel": 3, "security": "WPA2"},
    {"ssid": "HiddenNet",     "bssid": "AA:BB:CC:DD:EE:08", "rssi": -88, "channel": 9,  "security": "WEP"},
]


class MockWifiHAL:
    def __init__(self) -> None:
        self._enabled: bool = True
        self._connected_ssid: str | None = None

    def scan(self) -> list[dict]:
        time.sleep(0.1)
        aps = []
        for ap in _MOCK_APS:
            entry = dict(ap)
            entry["rssi"] = ap["rssi"] + random.randint(-3, 3)
            aps.append(entry)
        return aps

    def connect(self, ssid: str, password: str) -> None:
        time.sleep(0.05)
        self._connected_ssid = ssid

    def disconnect(self) -> None:
        self._connected_ssid = None

    def enable(self) -> None:
        self._enabled = True

    def disable(self) -> None:
        self._enabled = False
        self._connected_ssid = None

    def status(self) -> dict:
        ip = "192.168.1.42" if self._connected_ssid else None
        return {
            "enabled": self._enabled,
            "connected_ssid": self._connected_ssid,
            "ip": ip,
        }

    def monitor_mode(self, interface: str) -> None:
        from flint.core.errors import FlintHWLimitationError
        raise FlintHWLimitationError(
            f"Monitor mode not supported on {interface} (CYW43438 limitation)"
        )

    def disable_monitor_mode(self, interface: str) -> None:
        pass

    def rssi_poll(self, bssid: str) -> int | None:
        for ap in _MOCK_APS:
            if ap["bssid"].lower() == bssid.lower():
                return ap["rssi"] + random.randint(-5, 5)
        return None

    def sniff_beacons(
        self,
        interface: str,
        on_beacon: "Callable[[dict], None]",
        stop_flag: "Callable[[], bool]",
    ) -> None:
        for ap in _MOCK_APS:
            if stop_flag():
                return
            on_beacon({
                "ssid": ap["ssid"],
                "bssid": ap["bssid"],
                "channel": ap["channel"],
                "rssi": ap["rssi"] + random.randint(-5, 5),
            })
