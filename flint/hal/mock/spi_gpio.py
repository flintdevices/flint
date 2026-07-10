"""In-memory SPI/GPIO transport for tests and the emulator — no hardware."""
from __future__ import annotations


class MockSpiGpio:
    def __init__(self) -> None:
        self.max_speed_hz: int = 0
        self.mode: int = 0
        self.written: list[list[int]] = []
        self.pins: dict[int, bool] = {}
        self._opened: tuple[int, int] | None = None

    # SpiPort
    def open(self, bus: int, device: int) -> None:
        self._opened = (bus, device)

    def xfer(self, data: list[int]) -> list[int]:
        self.written.append(list(data))
        return [0x00] * len(data)

    def close(self) -> None:
        self._opened = None

    # GpioPort
    def setup_output(self, pin: int) -> None:
        self.pins.setdefault(pin, False)

    def setup_input(self, pin: int) -> None:
        self.pins.setdefault(pin, False)

    def write(self, pin: int, value: bool) -> None:
        self.pins[pin] = value

    def read(self, pin: int) -> bool:
        return self.pins.get(pin, False)

    def cleanup(self) -> None:
        self.pins.clear()
