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
    # Cap-CC1101 via EXT 2.54-14P: Cap-Bus → CM0 GPIO
    profile = select_board("cardputer")
    pins = profile.rf_pins
    assert isinstance(pins, RfPins)
    assert pins.cs_pin == 14   # G14 (EXT 14R) — CC1101_CS
    assert pins.sw0_pin == 23  # G23 (EXT 3L)  — CC1101_RF_SW0
    assert pins.g0_pin == 26   # G26 (EXT 1L)  — CC1101_GDO0
    assert pins.spi_bus == 0
    assert pins.spi_dev == 0


def test_cardputer_nfc_pins_are_cardputer_values():
    # Cap-CC1101 NFC (ST25R3916) via EXT 2.54-14P
    profile = select_board("cardputer")
    pins = profile.nfc_pins
    assert isinstance(pins, NfcPins)
    assert pins.cs_pin == 3    # G3 (EXT 10R) — NFC_CS
    assert pins.irq_pin == 2   # G2 (EXT 8R)  — NFC_IRQ
    assert pins.spi_bus == 0
    assert pins.spi_dev == 1


def test_cardputer_lora_pins_are_cardputer_values():
    # Cap-LoRa-1262 (SX1262) via EXT 2.54-14P
    profile = select_board("cardputer")
    pins = profile.lora_pins
    assert isinstance(pins, LoraPins)
    assert pins.nss_pin == 14  # G14 (EXT 14R) — LoRa_NSS
    assert pins.rst_pin == 11  # G11 (EXT 7L)  — LoRa_RST
    assert pins.irq_pin == 2   # G2  (EXT 8R)  — LoRa_IRQ / DIO1
    assert pins.busy_pin == 3  # G3  (EXT 10R) — LoRa_BUSY
    assert pins.spi_bus == 0
    assert pins.spi_dev == 0
    assert pins.i2c_bus is None  # PI4IOE SDA has no GPIO on CardputerZero EXT


def test_rpi3b_rf_pins_is_placeholder():
    """RPi3B pinmap must be declared as pending — no invented values."""
    profile = select_board("rpi3b")
    assert profile.rf_pins is None or isinstance(profile.rf_pins, RfPins)
    # Building a real HAL for RPi3B must raise NotImplementedError
    with pytest.raises(NotImplementedError):
        profile.real_rf_hal()


def test_rpi3b_nfc_pins_is_placeholder():
    profile = select_board("rpi3b")
    with pytest.raises(NotImplementedError):
        profile.real_nfc_hal()


def test_rpi3b_lora_pins_is_placeholder():
    profile = select_board("rpi3b")
    with pytest.raises(NotImplementedError):
        profile.real_lora_hal()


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
