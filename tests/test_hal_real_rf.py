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

from flint.hal.real import rf as rf_mod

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
    """Records opens/config and answers xfer2() like a CC1101: a config register
    file (writes read back), a scripted VERSION/RSSI, and MARCSTATE that follows
    the SRX/STX/SIDLE strobes."""

    def __init__(self, version: int = 0x14, rssi_raw: "int | list[int]" = 184) -> None:
        self.version = version
        self.rssi_seq = list(rssi_raw) if isinstance(rssi_raw, list) else None
        rssi_raw = rssi_raw[-1] if isinstance(rssi_raw, list) else rssi_raw
        self.rssi_raw = rssi_raw  # 184 -> -110 dBm, the real ambient noise floor
        self.opened_with: tuple[int, int] | None = None
        self.mode: int = -1
        self.max_speed_hz: int = -1
        self.bits_per_word: int = -1
        self.calls: list[list[int]] = []
        self.regs: dict[int, int] = {}
        self.patable: list[int] = []
        self.marc = 0x01

    def open(self, bus: int, device: int) -> None:
        self.opened_with = (bus, device)

    def xfer2(self, data: list[int]) -> list[int]:
        self.calls.append(list(data))
        if len(data) == 1:
            cmd = data[0]
            self.marc = {0x34: 0x0D, 0x35: 0x13, 0x36: 0x01, 0x30: 0x01}.get(cmd, self.marc)
            if cmd == 0x30:
                self.regs.clear()
            return [0x0F]
        hdr = data[0]
        if hdr == (0x3E | 0x40):  # PATABLE burst write
            self.patable = list(data[1:])
            return [0x0F] * len(data)
        if hdr & 0x80:  # read
            addr = hdr & 0x3F
            if hdr & 0x40:  # status register space
                return [0x0F, {0x31: self.version, 0x30: 0x00, 0x34: self._rssi(),
                               0x35: self.marc}.get(addr, 0x00)]
            return [0x0F, self.regs.get(addr, 0x00)]
        self.regs[hdr & 0x3F] = data[1]  # single register write
        return [0x0F, 0x0F]

    def _rssi(self) -> int:
        if self.rssi_seq and len(self.rssi_seq) > 1:
            return self.rssi_seq.pop(0)
        return self.rssi_raw

    def writes_to(self, reg: int) -> list[int]:
        return [c[1] for c in self.calls if len(c) == 2 and c[0] == reg]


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


def _fast(monkeypatch):
    """Skip the real-time settle sleeps so the suite stays quick."""
    monkeypatch.setattr(rf_mod, "_RESET_SETTLE_S", 0)
    monkeypatch.setattr(rf_mod, "_POWER_SETTLE_S", 0)
    monkeypatch.setattr(rf_mod, "_MODEM_SETTLE_S", 0)


# --- frequency / antenna -----------------------------------------------------

def test_freq_words_433_92_match_the_elechouse_values():
    assert rf_mod._freq_words(433.92) == (0x10, 0xB0, 0x71)


@pytest.mark.parametrize("mhz,sw0,sw1", [
    (315.0, False, True),    # measured on a real Cap (Bruce)
    (433.92, True, False),
    (868.35, True, True),
    (915.0, True, True),
])
def test_antenna_switch_levels_per_band(mhz, sw0, sw1):
    assert rf_mod._antenna_switch(mhz) == (sw0, sw1)


def test_tuning_drives_sw0_pin_and_sw1_via_iocfg2(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    hal.rssi_at(433.92)
    assert gpio.get_value(14) is True            # SW0
    assert spi.regs[0x00] == 0x2F                # IOCFG2: GDO2 (SW1) forced low
    hal.rssi_at(315.0)
    assert gpio.get_value(14) is False
    assert spi.regs[0x00] == 0x6F                # SW1 forced high


def test_tuning_writes_frequency_and_synth_trim(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    hal.rssi_at(433.92)
    assert (spi.regs[0x0D], spi.regs[0x0E], spi.regs[0x0F]) == (0x10, 0xB0, 0x71)
    assert spi.regs[0x0C] == 0x00                # FSCTRL0: no trim on the Zero Cap
    assert spi.regs[0x2E] == 0x09                # TEST0 high-VCO (433.92 >= 430.5)
    assert spi.regs[0x24] == 0x2A                # FSCAL2 already >= 0x20: no VCO nudge
    assert spi.regs[0x26] == 0x1F                # FSCAL0 untouched


def test_modem_is_ook_async_with_autocal(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    hal.rssi_at(433.92)
    assert spi.regs[0x12] == 0x30   # MDMCFG2: ASK/OOK, no sync
    assert spi.regs[0x08] == 0x32   # PKTCTRL0: async serial
    assert spi.regs[0x02] == 0x0D   # IOCFG0: async data on GDO0
    assert spi.regs[0x18] == 0x18   # MCSM0: autocal
    assert spi.regs[0x22] == 0x11   # FREND0: PATABLE[1] is the ON level


def test_retune_in_same_mode_does_not_reset_the_chip(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    hal.rssi_at(433.92)
    resets = [c for c in spi.calls if c == [0x30]].count([0x30])
    hal.rssi_at(315.0)
    assert [c for c in spi.calls if c == [0x30]].count([0x30]) == resets


# --- scan / rssi ---------------------------------------------------------------

def test_scan_freq_returns_none_at_noise_floor(monkeypatch):
    _fast(monkeypatch)
    hal, *_ = _make_hal(rssi_raw=184)
    assert hal.scan_freq(433.92, timeout_s=0.05) is None


def test_scan_freq_detects_a_signal_rising_above_the_floor(monkeypatch):
    _fast(monkeypatch)
    hal, *_ = _make_hal(rssi_raw=[184] * 5 + [20])  # floor -110 dBm, then -64 dBm
    assert hal.scan_freq(433.92, timeout_s=0.5) == 433.92


def test_scan_freq_ignores_a_loud_but_constant_band(monkeypatch):
    """Measured on a real Cap: ~-76 dBm around 315 MHz with nothing transmitting.
    A fixed -80 dBm threshold would 'detect' that forever."""
    _fast(monkeypatch)
    hal, *_ = _make_hal(rssi_raw=[0x20] * 50)  # -66 dBm, steady
    assert hal.scan_freq(315.0, timeout_s=0.1) is None


def test_rssi_at_enters_rx_and_returns_dbm(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal(rssi_raw=184)
    assert hal.rssi_at(433.92) == -110.0
    assert [0x34] in spi.calls  # SRX


# --- receive -------------------------------------------------------------------

def _edges(durations_us, start_ns=1_000_000):
    """Edges for a signal: first element is HIGH. Returns (ts_ns, is_rising)."""
    ev, t, level = [], start_ns, True
    ev.append((t, True))
    for d in durations_us:
        t += d * 1000
        level = not level
        ev.append((t, level))
    return ev


def test_build_frames_signs_durations_by_the_level_before_each_edge():
    # rising@0, falling@+300, rising@+900 ... first interval is the HIGH after the rising edge
    ev = _edges([300, 600] * 20)  # 40 intervals
    frames = rf_mod._build_frames(ev)
    assert len(frames) == 1
    assert frames[0][:4] == [300, -600, 300, -600]


def test_build_frames_splits_on_30ms_silence():
    a = _edges([300, 600] * 10)
    last = a[-1][0]
    b = _edges([400, 800] * 10, start_ns=last + 50_000_000)
    assert len(rf_mod._build_frames(a + b)) == 2


def test_build_frames_discards_noise_bursts():
    assert rf_mod._build_frames(_edges([300, 600] * 3)) == []


def test_build_frames_drops_glitches_and_merges_neighbours():
    # a 20us spike inside a 600us low must not split the pulse train
    d = [300, 600] * 10 + [300, 290, 20, 290] + [300, 600] * 10
    frame = rf_mod._build_frames(_edges(d))[0]
    assert all(abs(x) >= 60 for x in frame)


def test_receive_returns_none_when_gdo0_stays_quiet(monkeypatch):
    _fast(monkeypatch)
    hal, *_ = _make_hal()
    assert hal.receive(433.92, timeout_s=0.05) is None


def test_receive_decodes_a_captured_frame(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    gpio.push_edges(15, _edges([350, 1050] * 24))
    sig = hal.receive(433.92, timeout_s=1.0)
    assert sig is not None
    assert sig["freq_hz"] == 433_920_000
    parts = [int(x) for x in sig["data"].split()]
    assert parts[0] > 0 and parts[1] < 0
    assert sig["te"] == 350


def test_receive_roundtrips_into_transmit_format(monkeypatch):
    _fast(monkeypatch)
    from tools.rf.protocols import encode_princeton, decode_princeton
    data = encode_princeton(0xABCDE1, te=350)
    durs = [int(x) for x in data.split()]
    # Edges for a signal that starts HIGH with those exact widths.
    ev, t = [(1_000_000, True)], 1_000_000
    for d in durs:
        t += abs(d) * 1000
        ev.append((t, d < 0))   # a HIGH interval (d>0) ends with a FALLING edge
    hal, gpio, ext5v, spi = _make_hal()
    gpio.push_edges(15, ev)
    sig = hal.receive(433.92, timeout_s=1.0)
    assert sig is not None
    assert decode_princeton(sig["data"]) is not None


# --- transmit ------------------------------------------------------------------

def test_transmit_configures_tx_patable_and_strobes_stx(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    hal.transmit({"data": "100 -100 100 -100"}, 433.92)
    assert spi.patable == [0x00, 0xC0]           # OOK: off / ~+10 dBm
    assert spi.regs[0x03] == 0x47                # TX FIFOTHR image
    assert [0x35] in spi.calls                   # STX
    assert [0x36] in spi.calls                   # SIDLE after the burst
    assert spi.marc == 0x01                      # ended in IDLE


def test_transmit_keys_gdo0_with_the_signed_durations(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    gpio.history.clear()
    hal.transmit({"data": "50 -50 50 -50 50"}, 433.92)
    levels = [v for off, v in gpio.history if off == 15]
    assert levels[:5] == [True, False, True, False, True]
    assert levels[-1] is False                   # carrier left off


def test_transmit_ignores_empty_signal(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    hal.transmit({"data": ""}, 433.92)
    assert [0x35] not in spi.calls


def test_transmit_aborts_if_chip_never_enters_tx(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    orig = spi.xfer2
    def stuck(data):
        r = orig(data)
        if data == [0x35]:
            spi.marc = 0x01
        return r
    spi.xfer2 = stuck
    clock = {"t": 0.0}
    def fake_monotonic():
        clock["t"] += 0.02   # every poll advances 20 ms -> deadline passes fast
        return clock["t"]
    monkeypatch.setattr(rf_mod.time, "monotonic", fake_monotonic)
    with pytest.raises(RuntimeError):
        hal.transmit({"data": "100 -100"}, 433.92)
    assert spi.marc == 0x01


def test_transmit_defaults_to_ook_when_signal_has_no_preset(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    hal.transmit({"data": "100 -100"}, 433.92)
    assert spi.regs[0x12] == 0x30          # MDMCFG2: still ASK/OOK
    assert spi.patable == [0x00, 0xC0]     # two-level OOK keying table


# --- FSK presets (FM238, FM476) -------------------------------------------------
# Register values ported verbatim from Flipper firmware's cc1101_configs.c
# (subghz_device_cc1101_preset_2fsk_dev2_38khz_async_regs /
# _dev47_6khz_async_regs) -- see docs/superpowers/plans/2026-12-04-protopirate-port.md.
# NOT yet validated on a real Cap CC1101 (flint/hal/CLAUDE.md gate): these tests
# only lock in that the HAL writes the sourced register image, not that the
# resulting RF behaviour is correct on air.

def test_receive_fm238_writes_the_sourced_register_image(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    hal.receive(433.92, timeout_s=0.02, preset="fm238")
    assert spi.regs[0x12] == 0x04   # MDMCFG2: 2-FSK, no sync
    assert spi.regs[0x11] == 0x83   # MDMCFG3
    assert spi.regs[0x10] == 0x67   # MDMCFG4
    assert spi.regs[0x15] == 0x04   # DEVIATN: 2.38 kHz
    assert spi.regs[0x02] == 0x0D   # IOCFG0: async serial data
    assert spi.regs[0x13] == 0x02   # MDMCFG1 (differs from OOK's 0x00)


def test_receive_fm476_differs_from_fm238_only_in_deviation(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    hal.receive(433.92, timeout_s=0.02, preset="fm476")
    assert spi.regs[0x15] == 0x47   # DEVIATN: 47.6 kHz
    assert spi.regs[0x12] == 0x04   # same modulation format as FM238
    assert spi.regs[0x10] == 0x67   # same channel filter as FM238


def test_receive_preset_defaults_to_ook(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    hal.receive(433.92, timeout_s=0.02)
    assert spi.regs[0x12] == 0x30   # unchanged: ASK/OOK


def test_switching_preset_forces_a_full_chip_reset(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    hal.receive(433.92, timeout_s=0.02, preset="ook")
    resets = [c for c in spi.calls if c == [0x30]]
    hal.receive(433.92, timeout_s=0.02, preset="fm238")
    assert len([c for c in spi.calls if c == [0x30]]) == len(resets) + 1


def test_transmit_fm238_signal_uses_fsk_registers_and_single_level_patable(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    hal.transmit({"data": "100 -100", "preset": "FM238"}, 433.92)
    assert spi.regs[0x12] == 0x04          # MDMCFG2: 2-FSK
    assert spi.regs[0x15] == 0x04          # DEVIATN: 2.38 kHz
    assert spi.patable == [0xC0]           # single continuous-carrier level


def test_transmit_fm476_signal_uses_47_6khz_deviation(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    hal.transmit({"data": "100 -100", "preset": "FM476"}, 433.92)
    assert spi.regs[0x15] == 0x47


def test_transmit_recognizes_long_flipper_preset_names(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    hal.transmit({"data": "100 -100", "preset": "FuriHalSubGhzPreset2FSKDev238Async"}, 433.92)
    assert spi.regs[0x15] == 0x04


def test_scan_uses_default_agc_so_rssi_tracks_the_air(monkeypatch):
    """The OOK capture preset pins RSSI at a constant on real hardware
    (-72.5 dBm at 315/433/868 alike); scanning must use the default AGC."""
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    hal.rssi_at(433.92)
    assert (spi.regs[0x1B], spi.regs[0x1C], spi.regs[0x1D], spi.regs[0x21]) == (0x03, 0x40, 0x91, 0x56)
    assert spi.regs[0x12] == 0x30   # still OOK


def test_receive_uses_the_ook_agc_preset(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    hal.receive(433.92, timeout_s=0.02)
    assert (spi.regs[0x1B], spi.regs[0x1C], spi.regs[0x1D], spi.regs[0x21]) == (0xC7, 0x01, 0x40, 0xB6)


def test_scan_freq_still_detects_when_a_signal_is_already_on_at_start(monkeypatch):
    """find_active_frequency() sweeps many frequencies with a short dwell, so a
    signal can already be present when scan_freq() begins. The floor must come
    from the lowest level ever seen on that band, not from that first reading."""
    _fast(monkeypatch)
    hal, *_ = _make_hal(rssi_raw=[184] * 8 + [20] * 80)  # quiet at first, then loud
    assert hal.scan_freq(433.92, timeout_s=0.01) is None   # learns the -110 floor
    assert hal.scan_freq(433.92, timeout_s=0.2) == 433.92  # signal now constant


# --- record (Read RAW) ---------------------------------------------------------

def _stop_after(n):
    calls = iter([False] * n)
    return lambda: next(calls, True)


def test_merge_glitches_is_shared_with_build_frames():
    assert rf_mod._merge_glitches([300, -290, 20, -290, 300]) == [300, -580, 300]


def test_record_streams_every_edge_without_splitting_frames(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    a = _edges([350, 1050] * 20)
    b = _edges([350, 1050] * 20, start_ns=a[-1][0] + 50_000_000)   # 50 ms gap
    gpio.push_edges(15, a + b)
    batches = []
    sig = hal.record(433.92, stop=_stop_after(3), on_pulses=batches.append)
    assert sig is not None and sig["protocol"] == "RAW"
    parts = [int(x) for x in sig["data"].split()]
    # the 50 ms gap is kept (merged with the 1050 us low before it), not split on
    assert any(-52_000 < p < -50_000 for p in parts)
    assert sum(len(b) for b in batches) >= len(parts)
    assert sig["truncated"] is False
    assert spi.marc == 0x01                                 # radio back to IDLE


def test_record_caps_long_silences(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, *_ = _make_hal()
    a = _edges([350, 1050] * 20)
    b = _edges([350, 1050] * 20, start_ns=a[-1][0] + 2_000_000_000)  # 2 s gap
    gpio.push_edges(15, a + b)
    sig = hal.record(433.92, stop=_stop_after(3), on_pulses=lambda b: None)
    # capped at 100 ms, then merged with the 1050 us low that precedes it
    longest = min(int(x) for x in sig["data"].split())
    assert -rf_mod._RECORD_GAP_CAP_US - 2_000 < longest <= -rf_mod._RECORD_GAP_CAP_US


def test_record_stops_at_the_pulse_cap(monkeypatch):
    _fast(monkeypatch)
    monkeypatch.setattr(rf_mod, "MAX_RECORD_PULSES", 20)
    hal, gpio, *_ = _make_hal()
    gpio.push_edges(15, _edges([350, 1050] * 40))
    sig = hal.record(433.92, stop=lambda: False, on_pulses=lambda b: None)
    assert sig is not None and sig["truncated"] is True


def test_record_returns_none_on_silence(monkeypatch):
    _fast(monkeypatch)
    hal, *_ = _make_hal()
    assert hal.record(433.92, stop=_stop_after(2), on_pulses=lambda b: None) is None


def test_sleep_brings_up_hw_then_strobes_spwd(monkeypatch):
    """ADR-0028: sleep() is also how RealNfcHAL quiets the CC1101 for NFC
    listen mode even if the Sub-GHz tool was never opened this session."""
    _fast(monkeypatch)
    hal, gpio, ext5v, fake_spi = _make_hal()
    hal.sleep()
    assert ext5v.is_enabled() is True  # _ensure_hw() ran
    assert fake_spi.calls[-1] == [0x39]  # SPWD is the last strobe sent


def test_sleep_invalidates_cached_mode_and_frequency(monkeypatch):
    _fast(monkeypatch)
    hal, *_ = _make_hal()
    hal._ensure_hw()
    hal._configure("rx", 433.92)
    assert hal._mode == ("ook", "rx") and hal._freq_mhz == 433.92
    hal.sleep()
    assert hal._mode is None
    assert hal._freq_mhz is None


def test_sleep_tristates_gdo0_and_gdo2_before_powering_down(monkeypatch):
    """A second, independent angle on the CC1101-interference hypothesis
    (ADR-0028): SPWD alone stops the crystal oscillator but leaves whatever
    GDOx function was last configured -- GDO2 driving the antenna switch
    (SW1), GDO0 wired to the host's g0_pin -- asserting a static logic
    level throughout NFC listen mode. The Cap's own vendor driver
    (Cap-CC1101-SubG-Chat/src/radio/driver/cc1101.cpp, GDOX_HIGH_Z = 0x2E)
    parks both pins at high-Z as its own idle/standby default; sleep() does
    the same before strobing SPWD."""
    _fast(monkeypatch)
    hal, gpio, ext5v, fake_spi = _make_hal()
    hal.sleep()
    assert fake_spi.regs.get(0x02) == 0x2E  # IOCFG0 (GDO0) high-Z
    assert fake_spi.regs.get(0x00) == 0x2E  # IOCFG2 (GDO2 / SW1) high-Z
    assert fake_spi.calls[-1] == [0x39]  # SPWD still strobed last


def test_wake_is_a_noop_when_never_brought_up(monkeypatch):
    """wake() must not itself touch the CC1101 — see ADR-0028: waking it is
    deferred to the next real RF op's own SRES+settle path."""
    hal, *_ = _make_hal()
    hal.wake()  # must not raise, must not open spidev
    assert hal._spi is None


def test_wake_invalidates_cached_mode_without_any_spi_call(monkeypatch):
    _fast(monkeypatch)
    hal, *_ = _make_hal()
    hal._ensure_hw()
    hal._configure("rx", 433.92)
    fake_spi = hal._spi
    calls_before = len(fake_spi.calls)
    hal.wake()
    assert len(fake_spi.calls) == calls_before  # no new SPI traffic from wake() itself
    assert hal._mode is None
    assert hal._freq_mhz is None


def test_sleep_then_next_scan_fully_resets_the_chip(monkeypatch):
    """The real wake-up IS the next real op's existing mode-change path."""
    _fast(monkeypatch)
    hal, *_ = _make_hal()
    hal._ensure_hw()
    hal._configure("rx", 433.92)
    hal.sleep()
    fake_spi = hal._spi
    calls_before = len(fake_spi.calls)
    hal.scan_freq(433.92)
    # a fresh SRES strobe proves the full re-init path ran again
    assert [0x30] in fake_spi.calls[calls_before:]


def test_sleep_then_next_scan_undoes_the_gdo_high_z(monkeypatch):
    """wake() itself does nothing to IOCFG0/IOCFG2 -- this is why that's
    safe: the SRES the mode-invalidation triggers resets every register to
    its power-on default, and _configure()/_set_frequency() then reprogram
    IOCFG0/IOCFG2 with real values, overwriting sleep()'s high-Z write."""
    _fast(monkeypatch)
    hal, *_ = _make_hal()
    hal.sleep()
    fake_spi = hal._spi
    assert fake_spi.regs.get(0x02) == 0x2E and fake_spi.regs.get(0x00) == 0x2E
    hal.scan_freq(433.92)
    assert fake_spi.regs.get(0x02) == 0x0D  # IOCFG0 back to async serial data (rx/scan mode)
    assert fake_spi.regs.get(0x00) in (0x2F, 0x6F)  # IOCFG2 back to driving SW1 for the band
