"""Tests for device capability model."""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from flint.hal.factory import get_hal


@pytest.fixture
def hal():
    return get_hal()


def test_capabilities_returns_correct_type(hal):
    from flint.hal.capabilities import DeviceCapabilities
    caps = hal.capabilities()
    assert isinstance(caps, DeviceCapabilities)


def test_capabilities_is_immutable(hal):
    caps = hal.capabilities()
    with pytest.raises((AttributeError, TypeError)):
        caps.has_keyboard = False  # type: ignore[misc]


def test_capabilities_display_dimensions(hal):
    caps = hal.capabilities()
    assert caps.display_width == 320
    assert caps.display_height == 170


def test_capabilities_has_keyboard_emulator(hal):
    caps = hal.capabilities()
    assert caps.has_keyboard is True


def test_context_capabilities_property(hal):
    from flint.core.context import FlintContext
    ctx = FlintContext(hal=hal)
    caps = ctx.capabilities
    assert caps.display_width == 320
    assert caps.has_keyboard is True


def test_capabilities_has_monitor_mode_default_false():
    from flint.hal.capabilities import DeviceCapabilities
    from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
    caps = DeviceCapabilities(
        has_keyboard=False,
        display_width=DISPLAY_WIDTH,
        display_height=DISPLAY_HEIGHT,
    )
    assert caps.has_monitor_mode is False


def test_capabilities_has_csi_default_false():
    from flint.hal.capabilities import DeviceCapabilities
    from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
    caps = DeviceCapabilities(
        has_keyboard=False,
        display_width=DISPLAY_WIDTH,
        display_height=DISPLAY_HEIGHT,
    )
    assert caps.has_csi is False


def test_capabilities_monitor_mode_can_be_set():
    from flint.hal.capabilities import DeviceCapabilities
    from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
    caps = DeviceCapabilities(
        has_keyboard=False,
        display_width=DISPLAY_WIDTH,
        display_height=DISPLAY_HEIGHT,
        has_monitor_mode=True,
        has_csi=True,
    )
    assert caps.has_monitor_mode is True
    assert caps.has_csi is True


def test_capabilities_flipperone_no_keyboard(monkeypatch):
    import flint.config as cfg
    import flint.hal.factory as factory
    monkeypatch.setattr(cfg, "FLINT_TARGET", cfg.TARGET_FLIPPERONE)
    monkeypatch.setattr(factory, "FLINT_TARGET", cfg.TARGET_FLIPPERONE)
    from flint.hal.assembly import build_mock_subhals, mock_caps
    from flint.hal.composite import CompositeHAL
    hal = CompositeHAL(**build_mock_subhals(), caps=mock_caps(cfg.TARGET_FLIPPERONE))
    caps = hal.capabilities()
    assert caps.has_keyboard is False


def test_capabilities_has_pixel_format(hal):
    from flint.hal.capabilities import PixelFormat
    caps = hal.capabilities()
    assert caps.pixel_format == PixelFormat.RGB565


def test_capabilities_has_display_refresh_interval(hal):
    caps = hal.capabilities()
    assert caps.display_refresh_interval_ms == 0


def test_pixel_format_enum_values():
    from flint.hal.capabilities import PixelFormat
    assert PixelFormat.RGB565.value == "rgb565"
    assert PixelFormat.MONO1BIT.value == "mono1bit"
    assert PixelFormat.GREY4BIT.value == "grey4bit"
