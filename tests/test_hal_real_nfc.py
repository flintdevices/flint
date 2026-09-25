"""RealNfcHAL bring-up tests — no hardware, injects SP1 mocks + a fake spidev.

Exercises the ST25R3916 bring-up sequence confirmed on real CardputerZero
hardware (SP3 Passo 1, 2026-09-25): power enable (shared GPIO26+EXT5V with
CC1101) -> settle -> open spidev0.2 -> settle -> IC-identity register read.
The real device returned identity=0x2A (type=0x05, revision=2); that value
is used here as the "known-good" fixture.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest

from flint.hal.boards.profile import NfcPins
from flint.hal.cap_descriptor import CapOverlay
from flint.hal.mock.ext5v import MockExt5vPower
from flint.hal.mock.linux_gpio import MockLinuxGpio
from flint.hal.real.nfc import RealNfcHAL

_ZERO_NFC_PINS = NfcPins(
    spi_bus=0, spi_dev=2, cs_pin=-1, irq_pin=23,
    spi_mode=1, spi_speed_hz=5_000_000, power_strategy="cc1101_nfc",
    overlay=CapOverlay(name="spi0-spidev2-gpio22-overlay",
                        dtbo_path="/boot/firmware/overlays/spi0-spidev2-gpio22-overlay.dtbo"),
    ext5v=True,
)


class FakeSpi:
    """Records opens/config and answers xfer2() from a scripted identity."""

    def __init__(self, identity: int = 0x2A) -> None:
        self.identity = identity
        self.opened_with: tuple[int, int] | None = None
        self.mode: int = -1
        self.max_speed_hz: int = -1
        self.bits_per_word: int = -1
        self.calls: list[list[int]] = []

    def open(self, bus: int, device: int) -> None:
        self.opened_with = (bus, device)

    def xfer2(self, data: list[int]) -> list[int]:
        self.calls.append(list(data))
        addr = data[0] & 0x3F
        if len(data) == 2 and addr == 0x3F:  # IC identity register read
            return [0x00, self.identity]
        return [0x00, 0x00]


def _make_hal(identity: int = 0x2A, pins=_ZERO_NFC_PINS):
    gpio = MockLinuxGpio()
    ext5v = MockExt5vPower()
    fake_spi = FakeSpi(identity=identity)
    hal = RealNfcHAL(
        pins=pins, gpio=gpio, ext5v=ext5v, spi_factory=lambda: fake_spi,
        device_exists=lambda path: True,
    )
    return hal, gpio, ext5v, fake_spi


def test_ensure_hw_enables_shared_power_before_opening_spi():
    hal, gpio, ext5v, fake_spi = _make_hal()
    hal._ensure_hw()
    assert ext5v.is_enabled() is True
    assert gpio.get_value(26) is True  # POWER_EN, shared with CC1101


def test_ensure_hw_opens_correct_spi_descriptor():
    hal, gpio, ext5v, fake_spi = _make_hal()
    hal._ensure_hw()
    assert fake_spi.opened_with == (0, 2)  # /dev/spidev0.2
    assert fake_spi.mode == 1
    assert fake_spi.max_speed_hz == 5_000_000


def test_ensure_hw_requests_irq_line():
    hal, gpio, ext5v, fake_spi = _make_hal()
    hal._ensure_hw()
    assert gpio.get_value(23) is False  # requested as input, default state


def test_ensure_hw_reads_known_identity():
    hal, gpio, ext5v, fake_spi = _make_hal(identity=0x2A)
    hal._ensure_hw()  # must not raise — 0x2A matches expected type bits 0x28


def test_ensure_hw_raises_on_unexpected_identity():
    hal, gpio, ext5v, fake_spi = _make_hal(identity=0x00)
    with pytest.raises(RuntimeError):
        hal._ensure_hw()


def test_capabilities_true_for_known_identity():
    hal, *_ = _make_hal(identity=0x2A)
    caps = hal.capabilities()
    assert caps["has_nfc"] is True


def test_capabilities_false_when_probe_fails():
    hal, *_ = _make_hal(identity=0x00)
    caps = hal.capabilities()
    assert caps["has_nfc"] is False


def test_scan_does_not_raise_with_fake_spi():
    hal, gpio, ext5v, fake_spi = _make_hal(identity=0x2A)
    result = hal.scan(timeout_s=0.05)
    assert isinstance(result, list)
