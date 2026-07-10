import time
from typing import Callable

from flint.hal.ports import Nrf24Port

_MOCK_TARGETS = [
    {"address": "AA:BB:CC:DD:EE", "channel": 62, "device_type": "logitech"},
    {"address": "11:22:33:44:55", "channel": 38, "device_type": "microsoft"},
]


class MockNrf24HAL(Nrf24Port):
    def capabilities(self) -> dict:
        return {"has_nrf24": True}

    def scan(
        self,
        on_target: "Callable[[dict], None]",
        stop_flag: "Callable[[], bool]",
    ) -> None:
        for target in _MOCK_TARGETS:
            if stop_flag():
                return
            on_target(dict(target))
            time.sleep(0.001)

    def inject(self, target: dict, text: str) -> None:
        time.sleep(0.001)
