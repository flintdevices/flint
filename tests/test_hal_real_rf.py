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
    """Records opens/config and answers xfer2() from a scripted VERSION/RSSI.

    Also models the real CC1101's RXFIFO_OVERFLOW behavior (confirmed live
    on hardware, 2026-11-25): in PKTCTRL0's infinite-packet mode, the RX
    FIFO fills up and overflows within a couple of RSSI-poll intervals if
    nothing ever drains it. Once "overflowed", RSSI reads return whatever
    value was live *at the moment of overflow*, frozen, until a strobe that
    flushes/re-enters RX (SFRX or SRX) clears it -- exactly like the real
    chip. `overflow_after_reads=None` (the default) disables this and keeps
    every existing test's behavior unchanged.
    """

    def __init__(
        self, version: int = 0x14, rssi_raw: int = 184, fifo_bytes: int = 64,
        overflow_after_reads: "int | None" = None, signal_raw: int = 20,
        signal_appears_after_reads: int = 0,
    ) -> None:
        self.version = version
        self.rssi_raw = rssi_raw  # default 184 -> -110dBm, matches the real ambient noise floor
        self.fifo_bytes = fifo_bytes
        self.opened_with: tuple[int, int] | None = None
        self.mode: int = -1
        self.max_speed_hz: int = -1
        self.bits_per_word: int = -1
        self.calls: list[list[int]] = []
        self.overflow_after_reads = overflow_after_reads
        self.signal_raw = signal_raw  # -64dBm, above the -80dBm detection threshold
        self.signal_appears_after_reads = signal_appears_after_reads
        self._rssi_reads = 0
        self._reads_since_rearm = 0
        self._overflowed = False
        self._frozen_rssi: "int | None" = None

    def open(self, bus: int, device: int) -> None:
        self.opened_with = (bus, device)

    def xfer2(self, data: list[int]) -> list[int]:
        self.calls.append(list(data))
        if len(data) == 1:
            cmd = data[0]
            if cmd in (0x34, 0x3A):  # SRX or SFRX: (re-)enters/clears RX
                self._reads_since_rearm = 0
                self._overflowed = False
            return [0x0F]  # strobe status byte (chip status, not asserted on)
        # 2-byte register read: [addr|READ, 0x00] -> [status, value]
        addr = data[0] & 0x3F
        if addr == 0x31:  # VERSION
            return [0x0F, self.version]
        if addr == 0x30:  # PARTNUM
            return [0x0F, 0x00]
        if addr == 0x34:  # RSSI
            return [0x0F, self._next_rssi_raw()]
        if addr == 0x3B:  # RXBYTES
            return [0x0F, self.fifo_bytes]
        return [0x0F, 0x00]

    def _next_rssi_raw(self) -> int:
        if self.overflow_after_reads is None:
            return self.rssi_raw
        if self._overflowed:
            return self._frozen_rssi
        self._rssi_reads += 1
        live = (self.signal_raw if self._rssi_reads > self.signal_appears_after_reads
                else self.rssi_raw)
        self._reads_since_rearm += 1
        if self._reads_since_rearm > self.overflow_after_reads:
            self._overflowed = True
            self._frozen_rssi = live
        return live


def _make_hal(version: int = 0x14, pins=_ZERO_RF_PINS, rssi_raw: int = 184, **fake_spi_kw):
    gpio = MockLinuxGpio()
    ext5v = MockExt5vPower()
    fake_spi = FakeSpi(version=version, rssi_raw=rssi_raw, **fake_spi_kw)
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


def test_scan_freq_detects_a_signal_that_appears_after_the_rx_fifo_would_overflow():
    """Confirmed live on a real CardputerZero + Flipper Zero transmitting
    AM650 at 433.92 MHz, held right against the Cap's antenna for 12s
    straight (2026-11-25): scan_freq() armed RX once and polled RSSI
    forever without ever draining the RX FIFO. PKTCTRL0's infinite-packet
    mode fills the 64-byte FIFO in ~107ms at 4800 baud, at which point the
    chip enters RXFIFO_OVERFLOW (MARCSTATE 0x11) and RSSI reads return a
    frozen pre-overflow value until something flushes/re-arms RX -- which
    scan_freq() never did. A signal that only starts transmitting after
    that ~107ms window (i.e. almost always, for anything longer than a
    single poll) was undetectable no matter how long the scan ran."""
    hal, gpio, ext5v, fake_spi = _make_hal(
        version=0x14, overflow_after_reads=2, signal_appears_after_reads=6,
    )
    result = hal.scan_freq(433.92, timeout_s=1.0)
    assert result == 433.92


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
