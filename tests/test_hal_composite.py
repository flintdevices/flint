"""Structural tests for CompositeHAL.

test_composite_implements_full_contract: permanent structural lock — every
abstract method in FlintHAL must have a concrete override in CompositeHAL.

test_composite_delegates_to_subhals: spot-check that CompositeHAL calls
the correct sub-HAL method for a representative sample of the contract.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import inspect
from unittest.mock import MagicMock

from flint.hal.base import FlintHAL
from flint.hal.composite import CompositeHAL


def _abstract_methods(cls):
    return {
        name
        for name, obj in inspect.getmembers(cls)
        if getattr(inspect.getattr_static(cls, name, None), "__isabstractmethod__", False)
    }


def _make_subhals():
    """Return a dict of MagicMock sub-HALs that satisfies CompositeHAL's constructor."""
    from flint.hal.capabilities import DeviceCapabilities
    caps = DeviceCapabilities(has_keyboard=True, display_width=320, display_height=170)
    return dict(
        wifi=MagicMock(),
        bt=MagicMock(),
        ir=MagicMock(),
        sound=MagicMock(),
        storage=MagicMock(),
        sys=MagicMock(),
        hid=MagicMock(),
        rf=MagicMock(),
        nfc=MagicMock(),
        lora=MagicMock(),
        nrf24=MagicMock(),
        caps=caps,
    )


def test_composite_implements_full_contract():
    """Every abstract method of FlintHAL must be concretely overridden in CompositeHAL."""
    abstract = _abstract_methods(FlintHAL)
    assert abstract, "FlintHAL has no abstract methods — test is vacuously true"

    not_overridden = []
    for name in abstract:
        method = inspect.getattr_static(CompositeHAL, name, None)
        if method is None or getattr(method, "__isabstractmethod__", False):
            not_overridden.append(name)

    assert not not_overridden, (
        f"CompositeHAL does not concretely implement: {sorted(not_overridden)}"
    )


def test_composite_delegates_wifi_scan():
    subhals = _make_subhals()
    subhals["wifi"].scan.return_value = [{"ssid": "test"}]
    c = CompositeHAL(**subhals)
    result = c.wifi_scan()
    subhals["wifi"].scan.assert_called_once()
    assert result == [{"ssid": "test"}]


def test_composite_delegates_sys_exec():
    subhals = _make_subhals()
    subhals["sys"].exec.return_value = (0, "ok")
    c = CompositeHAL(**subhals)
    result = c.sys_exec(["echo", "hi"])
    subhals["sys"].exec.assert_called_once_with(["echo", "hi"])
    assert result == (0, "ok")


def test_composite_delegates_sound_beep():
    subhals = _make_subhals()
    c = CompositeHAL(**subhals)
    c.sound_beep(freq_hz=440, duration_ms=200)
    subhals["sound"].beep.assert_called_once_with(440, 200)


def test_composite_delegates_sound_notify():
    subhals = _make_subhals()
    c = CompositeHAL(**subhals)
    c.sound_notify()
    subhals["sound"].notify.assert_called_once()


def test_composite_delegates_lora_send():
    subhals = _make_subhals()
    c = CompositeHAL(**subhals)
    c.lora_send(b"hello")
    subhals["lora"].send.assert_called_once_with(b"hello")


def test_composite_delegates_rf_receive():
    subhals = _make_subhals()
    subhals["rf"].receive.return_value = None
    c = CompositeHAL(**subhals)
    result = c.rf_receive(433.92, timeout_s=1.0)
    subhals["rf"].receive.assert_called_once_with(433.92, 1.0, "ook")
    assert result is None


def test_composite_capabilities_returns_injected():
    from flint.hal.capabilities import DeviceCapabilities
    caps = DeviceCapabilities(has_keyboard=False, display_width=320, display_height=170)
    subhals = _make_subhals()
    subhals["caps"] = caps
    c = CompositeHAL(**subhals)
    assert c.capabilities() is caps
    assert c.capabilities().has_keyboard is False


def test_composite_delegates_storage_get():
    subhals = _make_subhals()
    subhals["storage"].get.return_value = "val"
    c = CompositeHAL(**subhals)
    result = c.storage_get(None, "my_tool", "key1")
    subhals["storage"].get.assert_called_once_with(None, "my_tool", "key1")
    assert result == "val"


def test_composite_delegates_wifi_interfaces():
    subhals = _make_subhals()
    subhals["wifi"].interfaces.return_value = [{"name": "wlan1", "mode": "managed", "usb": True}]
    c = CompositeHAL(**subhals)
    assert c.wifi_interfaces() == [{"name": "wlan1", "mode": "managed", "usb": True}]
    subhals["wifi"].interfaces.assert_called_once()
