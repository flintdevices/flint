import os
os.environ["FLINT_MOCK_HAL"] = "1"

import inspect
import pytest
from flint.hal.factory import get_hal
from flint.hal.base import FlintHAL


def test_nrf24_capabilities_on_base():
    assert hasattr(FlintHAL, "nrf24_capabilities")
    assert getattr(
        inspect.getattr_static(FlintHAL, "nrf24_capabilities"),
        "__isabstractmethod__",
        False,
    )


def test_nrf24_scan_on_base():
    assert hasattr(FlintHAL, "nrf24_scan")
    assert getattr(
        inspect.getattr_static(FlintHAL, "nrf24_scan"),
        "__isabstractmethod__",
        False,
    )


def test_nrf24_inject_on_base():
    assert hasattr(FlintHAL, "nrf24_inject")
    assert getattr(
        inspect.getattr_static(FlintHAL, "nrf24_inject"),
        "__isabstractmethod__",
        False,
    )


def test_mock_nrf24_capabilities_schema():
    hal = get_hal()
    caps = hal.nrf24_capabilities()
    assert isinstance(caps, dict)
    assert "has_nrf24" in caps
    assert isinstance(caps["has_nrf24"], bool)


def test_mock_nrf24_scan_returns_targets():
    hal = get_hal()
    targets: list[dict] = []

    stop_calls = [0]

    def on_target(t: dict) -> None:
        targets.append(t)

    def stop_flag() -> bool:
        stop_calls[0] += 1
        return stop_calls[0] > 1  # stop after first tick

    hal.nrf24_scan(on_target=on_target, stop_flag=stop_flag)

    assert len(targets) > 0
    first = targets[0]
    assert "address" in first       # e.g. "AA:BB:CC:DD:EE"
    assert "channel" in first       # int 2-84
    assert "device_type" in first   # "microsoft" | "logitech" | "unknown"


def test_mock_nrf24_inject_does_not_raise():
    hal = get_hal()
    target = {
        "address": "AA:BB:CC:DD:EE",
        "channel": 42,
        "device_type": "logitech",
    }
    hal.nrf24_inject(target=target, text="hello")
