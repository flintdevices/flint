import os
os.environ["FLINT_MOCK_HAL"] = "1"

import inspect
import threading

import pytest

from flint.hal.factory import get_hal
from flint.hal.base import FlintHAL


def test_sniff_packets_on_base_is_abstract():
    assert hasattr(FlintHAL, "wifi_sniff_packets")
    assert getattr(
        inspect.getattr_static(FlintHAL, "wifi_sniff_packets"),
        "__isabstractmethod__",
        False,
    )


def test_mock_sniff_packets_calls_callback_with_channel_and_count():
    hal = get_hal()
    results: list[dict] = []
    stop = threading.Event()

    def _cb(channel: int, count: int) -> None:
        results.append({"channel": channel, "count": count})
        stop.set()

    t = threading.Thread(target=hal.wifi_sniff_packets, args=("wlan0mon", _cb, lambda: stop.is_set()))
    t.start()
    t.join(timeout=2.0)

    assert len(results) >= 1
    assert isinstance(results[0]["channel"], int)
    assert isinstance(results[0]["count"], int)
    assert results[0]["count"] >= 0
