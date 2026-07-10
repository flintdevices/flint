"""Tests for board profiles (Fase 2).

Verifies that select_board returns a valid BoardProfile for all targets,
that capabilities match expected values, and that the RPi3B pinmap is
correctly declared as a placeholder (not invented values).
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest

from flint.hal.boards import select_board
from flint.hal.boards.profile import BoardProfile, IrPins, GpsPins, RfPins, NfcPins, LoraPins


def test_select_board_cardputer_returns_profile():
    profile = select_board("cardputer")
    assert isinstance(profile, BoardProfile)


def test_select_board_rpi3b_returns_profile():
    profile = select_board("rpi3b")
    assert isinstance(profile, BoardProfile)


def test_select_board_emulator_returns_profile():
    profile = select_board("emulator")
    assert isinstance(profile, BoardProfile)


def test_select_board_unknown_raises():
    with pytest.raises((ValueError, KeyError)):
        select_board("unknown_board_xyz")


def test_cardputer_caps_has_keyboard():
    profile = select_board("cardputer")
    assert profile.capabilities.has_keyboard is True


def test_cardputer_caps_display_dimensions():
    profile = select_board("cardputer")
    assert profile.capabilities.display_width == 320
    assert profile.capabilities.display_height == 170


def test_rpi3b_caps_has_keyboard():
    profile = select_board("rpi3b")
    assert profile.capabilities.has_keyboard is True


def test_emulator_caps_has_keyboard():
    profile = select_board("emulator")
    assert profile.capabilities.has_keyboard is True


def test_cardputer_rf_pins_are_cardputer_values():
    # Cap-CC1101 via Cap-Bus connector (confirmed from module silkscreen)
    profile = select_board("cardputer")
    pins = profile.rf_pins
    assert isinstance(pins, RfPins)
    assert pins.cs_pin == 5    # G5 — CC1101_CS (NSS)
    assert pins.sw0_pin == 3   # G3 — CC1101_RF_SW0
    assert pins.g0_pin == 4    # G4 — CC1101_GDO0


def test_cardputer_nfc_pins_are_cardputer_values():
    # Cap-CC1101 NFC (ST25R3916) via Cap-Bus connector (confirmed from module silkscreen)
    profile = select_board("cardputer")
    pins = profile.nfc_pins
    assert isinstance(pins, NfcPins)
    assert pins.cs_pin == 8    # G8 — NFC_CS (ST25R3916)
    assert pins.irq_pin == 9   # G9 — NFC_IRQ


def test_cardputer_lora_pins_are_cardputer_values():
    # Cap-LoRa-1262 (SX1262) via Cap-Bus connector (confirmed from module silkscreen)
    profile = select_board("cardputer")
    pins = profile.lora_pins
    assert isinstance(pins, LoraPins)
    assert pins.nss_pin == 5   # G5  — SX1262 NSS
    assert pins.rst_pin == 3   # G3  — SX1262 RST
    assert pins.irq_pin == 4   # G4  — SX1262 DIO1/IRQ
    assert pins.busy_pin == 6  # G6  — SX1262 BUSY
    assert pins.i2c_bus is None  # PI4IOE bus TBD — Cap overlay DTS not yet confirmed


def test_rpi3b_pins_are_placeholders():
    """RPi3B pinmap is declared pending — no invented values."""
    profile = select_board("rpi3b")
    assert profile.rf_pins is None
    assert profile.nfc_pins is None
    assert profile.lora_pins is None


def test_assembly_falls_back_to_mock_when_pins_missing(caplog):
    """A board with no RF/NFC/LoRa pinmap yields mock sub-HALs, with a warning."""
    import logging
    from flint.hal.assembly import build_real_subhals
    from flint.hal.mock.rf import MockRfHAL
    from flint.hal.mock.nfc import MockNfcHAL
    from flint.hal.mock.lora import MockLoraHAL
    profile = select_board("rpi3b")
    with caplog.at_level(logging.WARNING):
        subhals = build_real_subhals(profile)
    assert isinstance(subhals["rf"], MockRfHAL)
    assert isinstance(subhals["nfc"], MockNfcHAL)
    assert isinstance(subhals["lora"], MockLoraHAL)
    assert "pinmap not configured" in caplog.text


def test_profile_capabilities_is_frozen():
    profile = select_board("cardputer")
    with pytest.raises((AttributeError, TypeError)):
        profile.capabilities.has_keyboard = False  # type: ignore[misc]


def test_ir_pins_dataclass():
    pins = IrPins(tx_gpio=12)
    assert pins.tx_gpio == 12
    assert pins.rx_gpio is None  # optional, defaults to None


def test_ir_pins_with_rx():
    pins = IrPins(tx_gpio=12, rx_gpio=13)
    assert pins.rx_gpio == 13


def test_gps_pins_dataclass():
    pins = GpsPins(uart_port="/dev/ttyS1")
    assert pins.uart_port == "/dev/ttyS1"
    assert pins.uart_baud == 9600  # default


def test_gps_pins_custom_baud():
    pins = GpsPins(uart_port="/dev/ttyS1", uart_baud=115200)
    assert pins.uart_baud == 115200


def test_lora_pins_has_no_gps_fields():
    import dataclasses
    field_names = {f.name for f in dataclasses.fields(LoraPins)}
    assert "gps_port" not in field_names
    assert "gps_baud" not in field_names


def test_cardputer_ir_pins():
    from flint.hal.boards.profile import IrPins
    profile = select_board("cardputer")
    assert isinstance(profile.ir_pins, IrPins)
    assert profile.ir_pins.tx_gpio == 12
    assert profile.ir_pins.rx_gpio == 13


def test_cardputer_gps_pins():
    profile = select_board("cardputer")
    assert isinstance(profile.gps_pins, GpsPins)
    assert profile.gps_pins.uart_port == "/dev/ttyS1"
    assert profile.gps_pins.uart_baud == 115200


def test_rpi3b_ir_pins_is_none():
    profile = select_board("rpi3b")
    assert profile.ir_pins is None


def test_rpi3b_gps_pins_is_none():
    profile = select_board("rpi3b")
    assert profile.gps_pins is None


def test_cardputer_lora_pins_has_no_gps():
    profile = select_board("cardputer")
    assert not hasattr(profile.lora_pins, "gps_port")
    assert not hasattr(profile.lora_pins, "gps_baud")


def test_cardputer_display_geometry():
    from flint.hal.capabilities import PixelFormat
    profile = select_board("cardputer")
    assert profile.capabilities.display_width == 320
    assert profile.capabilities.display_height == 170
    assert profile.capabilities.pixel_format == PixelFormat.RGB565
    assert profile.capabilities.display_refresh_interval_ms == 0


def test_rpi3b_display_geometry():
    from flint.hal.capabilities import PixelFormat
    profile = select_board("rpi3b")
    assert profile.capabilities.display_width == 320
    assert profile.capabilities.display_height == 170
    assert profile.capabilities.pixel_format == PixelFormat.RGB565
    assert profile.capabilities.display_refresh_interval_ms == 0


def test_emulator_display_geometry():
    from flint.hal.capabilities import PixelFormat
    profile = select_board("emulator")
    assert profile.capabilities.display_width == 320
    assert profile.capabilities.display_height == 170
    assert profile.capabilities.pixel_format == PixelFormat.RGB565


def test_profiles_do_not_share_capabilities():
    cp  = select_board("cardputer").capabilities
    rpi = select_board("rpi3b").capabilities
    assert cp is not rpi


def test_rpi3b_eink_display_geometry():
    from flint.hal.capabilities import PixelFormat
    profile = select_board("rpi3b-eink")
    assert profile.capabilities.display_width  == 250
    assert profile.capabilities.display_height == 122
    assert profile.capabilities.pixel_format   == PixelFormat.MONO1BIT
    assert profile.capabilities.display_refresh_interval_ms == 2000
