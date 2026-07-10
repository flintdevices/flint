import random
import time
from typing import Any

from flint.hal.ports import BtPort

_MOCK_DEVICES: list[dict[str, Any]] = [
    {"name": "AirPods Pro",        "addr": "11:22:33:44:55:01", "rssi": -52, "type": "BLE"},
    {"name": "Mi Band 7",          "addr": "11:22:33:44:55:02", "rssi": -63, "type": "BLE"},
    {"name": "Galaxy Buds2",       "addr": "11:22:33:44:55:03", "rssi": -70, "type": "BLE"},
    {"name": "Logitech MX Master", "addr": "11:22:33:44:55:04", "rssi": -58, "type": "BLE"},
    {"name": "iPhone 14 Pro",      "addr": "11:22:33:44:55:05", "rssi": -75, "type": "CLASSIC"},
]


class MockBtHAL(BtPort):
    def scan(self) -> list[dict]:
        time.sleep(0.05)
        return [
            {**d, "rssi": d["rssi"] + random.randint(-3, 3)}
            for d in _MOCK_DEVICES
        ]

    def advertise(self, name: str) -> None:
        pass

    def stop_advertise(self) -> None:
        pass

    def findmy_advertise(self, payload: bytes, mac: str, interval_ms: int = 2000) -> None:
        pass

    def findmy_stop(self) -> None:
        pass

    def adv_once(self, adv_bytes: bytes, connectable: bool = False) -> None:
        pass
