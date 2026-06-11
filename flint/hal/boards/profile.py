"""BoardProfile — frozen dataclass describing a hardware target's capabilities and pinmap."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass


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
    cs_pin:  int
    sw0_pin: int
    g0_pin:  int


@dataclass(frozen=True)
class NfcPins:
    """SPI pinmap for ST25R3916 NFC module."""
    spi_bus: int
    spi_dev: int
    cs_pin:  int
    irq_pin: int


@dataclass(frozen=True)
class LoraPins:
    """SPI pinmap for SX1262 LoRa module + PI4IOE antenna switch."""
    spi_bus:  int
    spi_dev:  int
    nss_pin:  int
    rst_pin:  int
    irq_pin:  int
    busy_pin: int
    i2c_bus:  int | None    # PI4IOE I/O expander controlling SX1262 antenna switch; None if not wired


@dataclass(frozen=True)
class BoardProfile:
    """Static description of a hardware board: capabilities and pinmaps.

    *_pins fields are None for boards where the pinmap is not yet known or
    where the hardware is not present. Attempting real_*_hal() on those
    boards raises NotImplementedError with an explicit message.
    """
    from flint.hal.capabilities import DeviceCapabilities  # local to avoid circular

    capabilities: "DeviceCapabilities"
    ir_pins:   "IrPins   | None"
    gps_pins:  "GpsPins  | None"
    rf_pins:   "RfPins   | None"
    nfc_pins:  "NfcPins  | None"
    lora_pins: "LoraPins | None"

    def real_rf_hal(self):
        if self.rf_pins is None:
            raise NotImplementedError(
                "RF pinmap TBD for this board — provide SPI bus/dev and GPIO numbers "
                "for CC1101 CS, SW0, G0 before enabling real RF hardware."
            )
        from flint.hal.real.rf import RealRfHAL
        from flint.hal.real.sys_ import RealSysHAL
        return RealRfHAL(exec_fn=RealSysHAL().exec, pins=self.rf_pins)

    def real_nfc_hal(self):
        if self.nfc_pins is None:
            raise NotImplementedError(
                "NFC pinmap TBD for this board — provide SPI bus/dev and GPIO numbers "
                "for ST25R3916 CS and IRQ before enabling real NFC hardware."
            )
        from flint.hal.real.nfc import RealNfcHAL
        return RealNfcHAL(pins=self.nfc_pins)

    def real_lora_hal(self, gps_pins: "GpsPins | None" = None):
        if self.lora_pins is None:
            raise NotImplementedError(
                "LoRa pinmap TBD for this board — provide SPI bus/dev, GPIO numbers "
                "for SX1262 NSS/RST/IRQ/BUSY before enabling real LoRa hardware."
            )
        from flint.hal.real.lora import RealLoraHAL
        return RealLoraHAL(pins=self.lora_pins, gps_pins=gps_pins)
