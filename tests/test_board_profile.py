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
from flint.hal.cap_descriptor import CapOverlay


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


def test_cardputer_rf_pins_are_zero_values():
    # CC1101 on the Zero cap: spidev0.1, kernel CS (no manual CS gpio),
    # GDO0=line15, RF_SW0=line14. Confirmed on real hardware 2026-09-25
    # (SP3 Passo 1 spike): VERSION=0x14 read via this exact descriptor.
    profile = select_board("cardputer")
    pins = profile.rf_pins
    assert isinstance(pins, RfPins)
    assert pins.spi_bus == 0
    assert pins.spi_dev == 1        # /dev/spidev0.1
    assert pins.cs_pin == -1        # kernel-managed CS, no manual GPIO
    assert pins.sw0_pin == 14       # RF_SW0 = gpiochip0 line 14
    assert pins.g0_pin == 15        # GDO0 = gpiochip0 line 15


def test_cardputer_rf_pins_spi_descriptor():
    profile = select_board("cardputer")
    pins = profile.rf_pins
    assert pins.spi_mode == 0
    assert pins.spi_speed_hz == 500_000
    assert pins.power_strategy == "cc1101_nfc"
    assert pins.overlay is None   # CC1101 needs no overlay (spidev0.1 always present)
    assert pins.ext5v is True


def test_cardputer_nfc_pins_are_zero_values():
    # ST25R3916 on the Zero cap: spidev0.2 (needs the overlay), kernel CS2
    # (GPIO22), IRQ=line23. Confirmed on real hardware 2026-09-25
    # (SP3 Passo 1 spike): identity=0x2A read via this exact descriptor.
    profile = select_board("cardputer")
    pins = profile.nfc_pins
    assert isinstance(pins, NfcPins)
    assert pins.spi_bus == 0
    assert pins.spi_dev == 2        # /dev/spidev0.2
    assert pins.cs_pin == -1        # kernel-managed CS2, no manual GPIO
    assert pins.irq_pin == 23       # IRQ = gpiochip0 line 23


def test_cardputer_nfc_pins_spi_descriptor():
    profile = select_board("cardputer")
    pins = profile.nfc_pins
    assert pins.spi_mode == 1
    assert pins.spi_speed_hz == 5_000_000
    assert pins.power_strategy == "cc1101_nfc"
    assert isinstance(pins.overlay, CapOverlay)
    assert pins.overlay.name == "spi0-spidev2-gpio22-overlay"
    assert pins.ext5v is True


def test_cardputer_lora_pins_are_zero_values():
    # SX1262 on the Zero cap: spidev0.1 (RadioLib Module(cs=NC, ...) — kernel
    # CS, not user-controlled), RST=26, IRQ/DIO1=23, BUSY=22.
    profile = select_board("cardputer")
    pins = profile.lora_pins
    assert isinstance(pins, LoraPins)
    assert pins.spi_bus == 0
    assert pins.spi_dev == 1        # /dev/spidev0.1
    assert pins.nss_pin == -1       # kernel-managed CS (RadioLib cs=NC)
    assert pins.rst_pin == 26
    assert pins.irq_pin == 23
    assert pins.busy_pin == 22


def test_cardputer_lora_pins_spi_descriptor():
    profile = select_board("cardputer")
    pins = profile.lora_pins
    assert pins.spi_mode == 0
    assert pins.power_strategy == "lora"
    assert pins.i2c_bus == 1
    assert pins.i2c_addr == 0x43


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
