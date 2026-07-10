"""RpiSpiGpio — the single adapter that talks to spidev + RPi.GPIO.

Every SPI-attached peripheral (E-ink SSD1680, ST25R3916 NFC) depends on the
SpiPort/GpioPort protocols and receives an instance of this class on real
hardware, or MockSpiGpio in tests/emulator. This is the only module in the
codebase permitted to import spidev or RPi.GPIO.
"""
from __future__ import annotations

from typing import Any


class RpiSpiGpio:
    def __init__(self, *, spi_mode: int = 0, max_speed_hz: int = 4_000_000) -> None:
        import spidev
        import RPi.GPIO as GPIO

        self._GPIO = GPIO
        GPIO.setmode(GPIO.BCM)
        GPIO.setwarnings(False)

        self._spi: Any = spidev.SpiDev()
        self.max_speed_hz = max_speed_hz
        self.mode = spi_mode

    # SpiPort
    def open(self, bus: int, device: int) -> None:
        self._spi.open(bus, device)
        self._spi.max_speed_hz = self.max_speed_hz
        self._spi.mode = self.mode

    def xfer(self, data: list[int]) -> list[int]:
        return self._spi.xfer2(list(data))

    def close(self) -> None:
        self._spi.close()

    # GpioPort
    def setup_output(self, pin: int) -> None:
        self._GPIO.setup(pin, self._GPIO.OUT)

    def setup_input(self, pin: int) -> None:
        self._GPIO.setup(pin, self._GPIO.IN)

    def write(self, pin: int, value: bool) -> None:
        self._GPIO.output(pin, self._GPIO.HIGH if value else self._GPIO.LOW)

    def read(self, pin: int) -> bool:
        return bool(self._GPIO.input(pin))

    def cleanup(self) -> None:
        self._GPIO.cleanup()
