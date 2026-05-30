import os
os.environ["FLINT_MOCK_HAL"] = "1"

import inspect
import pytest
from flint.hal.factory import get_hal
from flint.hal.base import FlintHAL


def test_wifi_rssi_poll_on_base_is_abstract():
    assert hasattr(FlintHAL, "wifi_rssi_poll")
    assert getattr(
        inspect.getattr_static(FlintHAL, "wifi_rssi_poll"),
        "__isabstractmethod__",
        False,
    )


def test_mock_wifi_rssi_poll_known_bssid_returns_int():
    hal = get_hal()
    result = hal.wifi_rssi_poll("AA:BB:CC:DD:EE:01")
    assert isinstance(result, int)
    assert -100 <= result <= 0


def test_mock_wifi_rssi_poll_unknown_bssid_returns_none():
    hal = get_hal()
    result = hal.wifi_rssi_poll("00:00:00:00:00:00")
    assert result is None
