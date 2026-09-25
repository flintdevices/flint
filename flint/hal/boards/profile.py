"""BoardProfile — frozen dataclass describing a hardware target's capabilities and pinmap."""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from typing import TYPE_CHECKING

from flint.hal.cap_descriptor import CapOverlay

if TYPE_CHECKING:
    pass


def _readonly_field(default):
    """Marks a descriptor/strategy field as non-editable in the hw-settings form.

    Plain pin fields (GPIO numbers) stay user-editable under "External"; these
    carry cap-bus transport facts that only make sense for the "Onboard" cap.
    """
    return dataclasses.field(default=default, metadata={"editable": False})


@dataclass(frozen=True)
class IrPins:
    """GPIO pinmap for IR transmitter/receiver."""
    tx_gpio: int
    rx_gpio: int | None = None


@dataclass(frozen=True)
class GpsPins:
    """UART pinmap for GPS module."""
    uart_port: str
    uart_baud: int = 9600


@dataclass(frozen=True)
class RfPins:
    """SPI pinmap for CC1101 RF module."""
    spi_bus: int
    spi_dev: int
    cs_pin:  int    # -1 = kernel-managed CS (no manual GPIO toggling)
    sw0_pin: int
    g0_pin:  int
    spi_mode:       int = _readonly_field(0)
    spi_speed_hz:   int = _readonly_field(1_000_000)
    power_strategy: str = _readonly_field("ext5v_only")
    overlay: "CapOverlay | None" = _readonly_field(None)
    ext5v:          bool = _readonly_field(True)


@dataclass(frozen=True)
class NfcPins:
    """SPI pinmap for ST25R3916 NFC module."""
    spi_bus: int
    spi_dev: int
    cs_pin:  int    # -1 = kernel-managed CS (no manual GPIO toggling)
    irq_pin: int
    spi_mode:       int = _readonly_field(0)
    spi_speed_hz:   int = _readonly_field(1_000_000)
    power_strategy: str = _readonly_field("ext5v_only")
    overlay: "CapOverlay | None" = _readonly_field(None)
    ext5v:          bool = _readonly_field(True)


@dataclass(frozen=True)
class LoraPins:
    """SPI pinmap for SX1262 LoRa module + PI4IOE antenna switch."""
    spi_bus:  int
    spi_dev:  int
    nss_pin:  int    # -1 = kernel-managed CS (RadioLib Module(cs=NC, ...))
    rst_pin:  int
    irq_pin:  int
    busy_pin: int
    i2c_bus:  int | None    # PI4IOE I/O expander controlling SX1262 antenna switch; None if not wired
    spi_mode:       int = _readonly_field(0)
    spi_speed_hz:   int = _readonly_field(1_000_000)
    power_strategy: str = _readonly_field("lora")
    ext5v:          bool = _readonly_field(True)
    i2c_addr: int | None = _readonly_field(None)


@dataclass(frozen=True)
class BoardProfile:
    """Static description of a hardware board: capabilities and pinmaps.

    *_pins fields are None for boards where the pinmap is not yet known or
    where the hardware is not present. Sub-HAL construction is handled by
    assembly.build_real_subhals(), which falls back to mock HALs with a
    warning when pinmaps are missing.
    """
    from flint.hal.capabilities import DeviceCapabilities  # local to avoid circular

    capabilities: "DeviceCapabilities"
    ir_pins:   "IrPins   | None"
    gps_pins:  "GpsPins  | None"
    rf_pins:   "RfPins   | None"
    nfc_pins:  "NfcPins  | None"
    lora_pins: "LoraPins | None"


