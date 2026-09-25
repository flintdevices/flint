"""RealRfHAL bring-up tests — no hardware, injects SP1 mocks + a fake spidev.

Exercises the exact CC1101 bring-up/reset/probe sequence confirmed on real
CardputerZero hardware (SP3 Passo 1, 2026-09-25): power enable -> settle ->
open spidev -> RF_SW0/GDO0 GPIO setup -> SRES strobe -> probe-loop VERSION
read. The real device returned VERSION=0x14; that value is used here as the
"known-good" fixture.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest

from flint.hal.boards.profile import RfPins
from flint.hal.mock.ext5v import MockExt5vPower
from flint.hal.mock.linux_gpio import MockLinuxGpio
from flint.hal.real.rf import RealRfHAL

_ZERO_RF_PINS = RfPins(
    spi_bus=0, spi_dev=1, cs_pin=-1, sw0_pin=14, g0_pin=15,
    spi_mode=0, spi_speed_hz=500_000, power_strategy="cc1101_nfc",
    overlay=None, ext5v=True,
)


class FakeSpi:
    """Records opens/config and answers xfer2() from a scripted VERSION/RSSI."""

    def __init__(self, version: int = 0x14, rssi_raw: int = 184, fifo_bytes: int = 64) -> None:
        self.version = version
        self.rssi_raw = rssi_raw  # default 184 -> -110dBm, matches the real ambient noise floor
        self.fifo_bytes = fifo_bytes
        self.opened_with: tuple[int, int] | None = None
        self.mode: int = -1
        self.max_speed_hz: int = -1
        self.bits_per_word: int = -1
        self.calls: list[list[int]] = []

    def open(self, bus: int, device: int) -> None:
        self.opened_with = (bus, device)

    def xfer2(self, data: list[int]) -> list[int]:
        self.calls.append(list(data))
        if len(data) == 1:
            return [0x0F]  # strobe status byte (chip status, not asserted on)
        # 2-byte register read: [addr|READ, 0x00] -> [status, value]
        addr = data[0] & 0x3F
        if addr == 0x31:  # VERSION
            return [0x0F, self.version]
        if addr == 0x30:  # PARTNUM
            return [0x0F, 0x00]
        if addr == 0x34:  # RSSI
            return [0x0F, self.rssi_raw]
        if addr == 0x3B:  # RXBYTES
            return [0x0F, self.fifo_bytes]
        return [0x0F, 0x00]


def _make_hal(version: int = 0x14, pins=_ZERO_RF_PINS, rssi_raw: int = 184):
    gpio = MockLinuxGpio()
    ext5v = MockExt5vPower()
    fake_spi = FakeSpi(version=version, rssi_raw=rssi_raw)
    hal = RealRfHAL(
        pins=pins, gpio=gpio, ext5v=ext5v, spi_factory=lambda: fake_spi,
        device_exists=lambda path: True,
    )
    return hal, gpio, ext5v, fake_spi


def test_ensure_hw_enables_power_before_opening_spi():
    hal, gpio, ext5v, fake_spi = _make_hal()
    hal._ensure_hw()
    assert ext5v.is_enabled() is True
    assert gpio.get_value(26) is True  # POWER_EN, Cc1101NfcPower default offset


def test_ensure_hw_opens_correct_spi_descriptor():
    hal, gpio, ext5v, fake_spi = _make_hal()
    hal._ensure_hw()
    assert fake_spi.opened_with == (0, 1)  # /dev/spidev0.1
    assert fake_spi.mode == 0
    assert fake_spi.max_speed_hz == 500_000


def test_ensure_hw_sends_sres_before_probing():
    hal, gpio, ext5v, fake_spi = _make_hal()
    hal._ensure_hw()
    assert fake_spi.calls[0] == [0x30]  # SRES strobe is the first SPI transaction


def test_ensure_hw_reads_known_version():
    hal, gpio, ext5v, fake_spi = _make_hal(version=0x14)
    hal._ensure_hw()  # must not raise — 0x14 is a known CC1101 VERSION


def test_ensure_hw_raises_on_unknown_version_after_retries():
    hal, gpio, ext5v, fake_spi = _make_hal(version=0x00)
    with pytest.raises(RuntimeError):
        hal._ensure_hw()


def test_capabilities_true_for_known_version():
    hal, *_ = _make_hal(version=0x14)
    caps = hal.capabilities()
    assert caps == {"has_cc1101": True, "has_sdr": False}


def test_capabilities_false_when_probe_fails():
    hal, *_ = _make_hal(version=0x00)
    caps = hal.capabilities()
    assert caps == {"has_cc1101": False, "has_sdr": False}


def test_scan_freq_does_not_raise_with_fake_spi():
    hal, gpio, ext5v, fake_spi = _make_hal(version=0x14)
    result = hal.scan_freq(433.92, timeout_s=0.05)
    assert result is None or isinstance(result, float)


def test_transmit_does_not_raise_with_fake_spi():
    hal, gpio, ext5v, fake_spi = _make_hal(version=0x14)
    signal = {"data": "350 -1050 350 -1050"}
    hal.transmit(signal, 433.92)  # must not raise


def test_receive_returns_none_when_gdo0_never_asserts():
    """On-device mechanical smoke test (SP3 Passo 2, 2026-09-25) found that
    receive() returned a bogus ~193-byte "signal" with no transmitter
    nearby — GDO0 was never configured (IOCFG0 register), so its floating/
    default state read as a false-positive "activity" trigger. The vendor
    driver's startReceive() always sets IOCFG0=GDOX_RX_FIFO_FULL_OR_PKT_END
    before waiting on GDO0; receive() must do the same and correctly report
    no signal when GDO0 is (properly) low the whole timeout window."""
    hal, gpio, ext5v, fake_spi = _make_hal(version=0x14)
    result = hal.receive(433.92, timeout_s=0.05)
    assert result is None


def test_receive_configures_iocfg0_before_waiting_on_gdo0():
    hal, gpio, ext5v, fake_spi = _make_hal(version=0x14)
    hal.receive(433.92, timeout_s=0.05)
    # register write: [reg & 0x3F, value] -- IOCFG0=0x02, GDOX_RX_FIFO_FULL_OR_PKT_END=0x01
    assert [0x02, 0x01] in fake_spi.calls


def test_receive_ignores_low_rssi_trigger_and_returns_none_after_timeout():
    """On-device (SP3 Passo 2) confirmed the false-positive receive() trigger
    correlates with RSSI at the noise floor (-110dBm, well below the -80dBm
    "real signal" threshold scan_freq() already uses) at the moment GDO0
    asserts, with fifo_bytes matching FIFOTHR exactly -- a real FIFO-full
    event, just from noise, not an actual transmission. receive() must gate
    on RSSI the same way scan_freq() does, rather than accepting any GDO0
    trigger unconditionally."""
    hal, gpio, ext5v, fake_spi = _make_hal(version=0x14, rssi_raw=184)  # -110dBm, noise floor
    gpio.set_input(15, True)  # GDO0 continuously "triggered" by noise, like on real hardware
    result = hal.receive(433.92, timeout_s=0.05)
    assert result is None


def test_receive_accepts_high_rssi_trigger():
    hal, gpio, ext5v, fake_spi = _make_hal(version=0x14, rssi_raw=68)  # -40dBm, a real signal
    gpio.set_input(15, True)
    result = hal.receive(433.92, timeout_s=0.5)
    assert result is not None
    assert result["freq_hz"] == int(433.92 * 1e6)


def test_receive_configures_fifo_threshold():
    """Vendor CC1101Radio::startReceive() sets FIFOTHR to a 64-byte RX
    threshold (FIFO_THR_TX_1_RX_64=0x0F) before waiting on GDO0, reducing
    false triggers from RF noise at the default (much lower) threshold —
    the on-device mechanical smoke test (SP3 Passo 2) showed receive()
    still returning bogus data from ambient noise alone even after the
    IOCFG0 fix, so this reduces (though without a real transmitter cannot
    fully prove it eliminates) that noise sensitivity."""
    hal, gpio, ext5v, fake_spi = _make_hal(version=0x14)
    hal.receive(433.92, timeout_s=0.05)
    assert [0x03, 0x0F] in fake_spi.calls  # FIFOTHR=0x03, FIFO_THR_TX_1_RX_64=0x0F
