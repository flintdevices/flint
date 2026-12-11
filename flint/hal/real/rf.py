"""Real RF HAL — CC1101 via SPI on the M5Stack Cap CC1101 (+NFC) bus.

Routed through the SP1 Cap-Bus primitives (CapSpiResolver, CapPowerStrategy,
LinuxGpio). The bring-up + reset/probe sequence is ported from the vendor
CC1101Radio driver (`Cap-CC1101-SubG-Chat`, CC1101Radio::begin/resetChip/
chipVersion) and CardputerZeroCc1101Power::enable, and was validated on real
CardputerZero hardware (SP3 Passo 1, 2026-09-25): VERSION=0x14 read via this
exact sequence. CS is entirely kernel-managed spidev — the vendor driver uses
no manual GPIO CS toggling (cs_gpio=-1). See
docs/superpowers/specs/2026-09-25-cap-hal-rebase-design.md.

RX/TX modem: OOK in *asynchronous serial* mode, ported from the working Bruce
CardputerZero build (``src/platform/rf/cc1101.cpp``, ``rf_capture.cpp``,
``rf_emit.cpp``). The demodulated envelope appears on GDO0 (GPIO15); receive()
timestamps its edges, transmit() drives GDO0 as the modulation input. The
earlier FIFO/packet-mode implementation could not work: it skipped synthesizer
calibration, never set FREND0/PATABLE (so no OOK keying), never drove SW1 (so
the antenna path was wrong for 433 MHz) and treated pulse durations as bits.
"""
from __future__ import annotations

import os
import time
from typing import Any, Callable

from flint.hal.cap_descriptor import CapSpiDescriptor
from flint.hal.ports import RfPort
from flint.hal.real.cap_power import make_power_strategy
from flint.hal.real.cap_spi import CapSpiResolver
from flint.hal.real.ext5v import Ext5vPower
from flint.hal.real.linux_gpio import LinuxGpio

# CC1101 command strobes
_CMD_SRES  = 0x30
_CMD_SRX   = 0x34
_CMD_STX   = 0x35
_CMD_SIDLE = 0x36
_CMD_SPWD  = 0x39

# CC1101 SPI header bits
_CMD_READ          = 0x80
_CMD_ACCESS_STATUS = 0x40

# CC1101 config registers
_REG_IOCFG2   = 0x00
_REG_IOCFG0   = 0x02
_REG_FSCTRL0  = 0x0C
_REG_FREQ2    = 0x0D
_REG_FREQ1    = 0x0E
_REG_FREQ0    = 0x0F
_REG_FSCAL2   = 0x24
_REG_TEST0    = 0x2E
_REG_PATABLE  = 0x3E
# GDOx_CFG value that tri-states a GDO pin instead of driving a logic level --
# the Cap's own vendor driver (Cap-CC1101-SubG-Chat/src/radio/driver/cc1101.cpp,
# GDOX_HIGH_Z) uses this as its idle/standby default for both IOCFG0 and
# IOCFG2 before any mode is armed.
_GDOX_HIGH_Z  = 0x2E
_REG_MARCSTATE = 0x35
_BURST        = 0x40
_MARC_RX      = 0x0D
_MARC_TX      = 0x13

# CC1101 status registers (0x30-0x3D; require CMD_ACCESS_STATUS to read)
_REG_PARTNUM = 0x30
_REG_VERSION = 0x31
_REG_RSSI    = 0x34


_KNOWN_VERSIONS = {0x04, 0x14, 0x20, 0x3F, 0x94, 0xBF, 0xFC}
_XOSC_MHZ = 26.0

# OOK async modem image — Bruce's tuned fixed-frequency preset (RX), applied
# after SRES. Values are register -> byte; order matters only in that FREQ and
# calibration are written afterwards by _set_frequency().
_OOK_BASE: "tuple[tuple[int, int], ...]" = (
    (0x0B, 0x06),  # FSCTRL1
    (0x02, 0x0D),  # IOCFG0 : GDO0 = async serial data (output in RX, input in TX)
    (0x08, 0x32),  # PKTCTRL0: async serial mode, infinite length
    (0x07, 0x04),  # PKTCTRL1
    (0x06, 0x00),  # PKTLEN
    (0x09, 0x00),  # ADDR
    (0x0A, 0x00),  # CHANNR
    (0x10, 0x67),  # MDMCFG4: RX BW ~270 kHz
    (0x11, 0x32),  # MDMCFG3: ~3.8 kBaud
    (0x12, 0x30),  # MDMCFG2: ASK/OOK, no sync, no manchester
    (0x13, 0x00),  # MDMCFG1
    (0x14, 0x00),  # MDMCFG0
    (0x15, 0x47),  # DEVIATN
    (0x18, 0x18),  # MCSM0  : auto-calibrate IDLE -> RX/TX
    (0x19, 0x18),  # FOCCFG
    (0x1A, 0x1C),  # BSCFG
    (0x1B, 0xC7),  # AGCCTRL2
    (0x1C, 0x01),  # AGCCTRL1: OOK carrier-sense threshold
    (0x1D, 0x40),  # AGCCTRL0
    (0x21, 0xB6),  # FREND1 : OOK RX front-end
    (0x22, 0x11),  # FREND0 : ASK/OOK, PA_POWER index 1 = ON level
    (0x23, 0xE9),  # FSCAL3
    (0x24, 0x2A),  # FSCAL2
    (0x25, 0x00),  # FSCAL1
    (0x26, 0x1F),  # FSCAL0
    (0x29, 0x59),  # FSTEST
    (0x2C, 0x81),  # TEST2
    (0x2D, 0x35),  # TEST1
    (0x2E, 0x09),  # TEST0
)
_OOK_RX = _OOK_BASE + ((0x03, 0x07),)   # FIFOTHR
_OOK_TX = _OOK_BASE + ((0x03, 0x47),)

# 2-FSK async modem images, ported verbatim from Flipper firmware's
# cc1101_configs.c (subghz_device_cc1101_preset_2fsk_dev2_38khz_async_regs /
# _dev47_6khz_async_regs — confirmed via public mirror, 2026-12-09). Same GDO0
# async-serial envelope as the OOK path above (_build_frames/_emit_durations
# apply unchanged) — only the modulation register image differs. FM238/FM476
# are the two automotive FM-registry presets named in the ProtoPirate port
# plan (docs/superpowers/plans/2026-12-04-protopirate-port.md, issue #242).
# "F4"/"Honda1" in that plan are ProtoPirate decoder *routing* categories
# (protocol_items.c), not CC1101 register presets — no register table exists
# for them. "FM12K" (2FSKDev12K) could not be sourced from any available
# firmware mirror; it is intentionally left unimplemented rather than guessed.
#
# Real-hardware bring-up confirmed on a CardputerZero Cap CC1101, 2026-12-10
# (flint/hal/CLAUDE.md gate): VERSION read 0x14 (known-good) before any FSK
# write, after writing fm476, after writing fm238, and after switching back to
# ook -- repeated twice. receive(preset="fm476") and receive(preset="fm238")
# each ran to completion within the timeout, returning a normally-shaped
# frame (ambient RF noise at 433.92MHz; no real automotive fob was available
# to test against, so this confirms the chip accepts and survives the
# register image and that the GDO0 envelope path works in FSK mode, not that
# a real FM238/FM476 automotive remote decodes correctly). transmit(preset=
# "fm476") completed without raising. The chip never lost VERSION/MARCSTATE
# sanity across any of these switches.
_FSK_FM238_BASE: "tuple[tuple[int, int], ...]" = (
    (0x02, 0x0D),  # IOCFG0 : GDO0 = async serial data
    (0x0B, 0x06),  # FSCTRL1
    (0x08, 0x32),  # PKTCTRL0: async serial mode, infinite length
    (0x07, 0x04),  # PKTCTRL1
    (0x14, 0x00),  # MDMCFG0
    (0x13, 0x02),  # MDMCFG1
    (0x12, 0x04),  # MDMCFG2: 2-FSK, no preamble/sync
    (0x11, 0x83),  # MDMCFG3: ~4.798 kBaud
    (0x10, 0x67),  # MDMCFG4: RX BW ~270 kHz
    (0x15, 0x04),  # DEVIATN: 2.380 kHz
    (0x18, 0x18),  # MCSM0  : auto-calibrate IDLE -> RX/TX
    (0x19, 0x16),  # FOCCFG
    (0x1D, 0x91),  # AGCCTRL0
    (0x1C, 0x00),  # AGCCTRL1
    (0x1B, 0x07),  # AGCCTRL2
    (0x20, 0xFB),  # WORCTRL
    (0x22, 0x10),  # FREND0
    (0x21, 0x56),  # FREND1
)
_FSK_FM476_BASE: "tuple[tuple[int, int], ...]" = tuple(
    (0x15, 0x47) if reg == 0x15 else (reg, val) for reg, val in _FSK_FM238_BASE
)
_FSK_FM238_RX = _FSK_FM238_BASE
_FSK_FM238_TX = _FSK_FM238_BASE
_FSK_FM476_RX = _FSK_FM476_BASE
_FSK_FM476_TX = _FSK_FM476_BASE

# Per-preset register images for "rx"/"tx" (mode-dependent but
# modulation-independent "scan" keeps using the OOK scan image — see
# _SCAN_OVERRIDES above; RSSI sweeps don't need a specific demod format).
_PRESET_IMAGES: "dict[str, dict[str, tuple[tuple[int, int], ...]]]" = {
    "ook": {"rx": _OOK_RX, "tx": _OOK_TX},
    "fm238": {"rx": _FSK_FM238_RX, "tx": _FSK_FM238_TX},
    "fm476": {"rx": _FSK_FM476_RX, "tx": _FSK_FM476_TX},
}
_PATABLE_FSK_TX = (0xC0,)  # single continuous-carrier level (no ASK keying)
_PRESET_SIGNAL_NAME = {"ook": "FuriHalSubGhzPresetOok650Async", "fm238": "FM238", "fm476": "FM476"}


def _preset_key(name: "str | None") -> str:
    """Map a Flipper-style preset string (long or short) to an internal key.
    Unrecognized/missing names fall back to "ook" -- the behaviour every
    existing caller (pre-dating the `preset` param) already relies on."""
    n = (name or "").lower()
    if "476" in n:
        return "fm476"
    if "238" in n:
        return "fm238"
    return "ook"

# RSSI profile for scan_freq()/rssi_at(). The OOK capture preset above lets the
# AGC servo the gain to a fixed magnitude target, so RSSI reads a constant
# (~-72 dBm on a real Cap, at every frequency) regardless of what is on the air.
# Scanning needs the chip's reset-default AGC/front-end and a wider channel
# filter so RSSI tracks the actual RF level (noise floor ~-106 dBm).
_SCAN_OVERRIDES = {
    0x10: 0x87,  # MDMCFG4: ~200 kHz channel filter
    0x1B: 0x03,  # AGCCTRL2 (reset default)
    0x1C: 0x40,  # AGCCTRL1 (reset default)
    0x1D: 0x91,  # AGCCTRL0 (reset default)
    0x21: 0x56,  # FREND1   (reset default)
}
_OOK_SCAN = tuple((r, _SCAN_OVERRIDES.get(r, v)) for r, v in _OOK_RX)
_MODE_IMAGES = {"rx": _OOK_RX, "scan": _OOK_SCAN, "tx": _OOK_TX}
_PATABLE_OOK_TX = (0x00, 0xC0)          # index 0 = '0' (off), 1 = '1' (~+10 dBm)

# Async-capture framing, from Bruce rf_capture.cpp.
_FRAME_IDLE_S    = 0.030   # silence on GDO0 that closes a frame
_MIN_TRANSITIONS = 16      # fewer surviving pulses = noise burst
_GLITCH_US       = 60      # pulses shorter than this are spikes
_MAX_DURATIONS   = 8192
_RECORD_GAP_CAP_US = 100_000   # Read RAW keeps silences between repeats, capped at 100 ms
MAX_RECORD_PULSES  = 200_000   # Read RAW pulse cap; provisional until noise is measured on device
_RECORD_POLL_S     = 0.05      # read_edges() wait per loop, so stop() is checked often
_RSSI_THRESHOLD = -80  # dBm
_MODEM_SETTLE_S = 0.002
_FLOOR_SAMPLES = 5
_SCAN_MARGIN_DB = 12.0

_POWER_SETTLE_S   = 0.1   # confirmed on device: vendor binary logs "waiting 100 ms"
_RESET_SETTLE_S   = 0.15  # post-SRES settle, per vendor CC1101Radio::resetChip
_PROBE_ATTEMPTS   = 10
_PROBE_INTERVAL_S = 0.02


def _status_addr(reg: int) -> int:
    """Status-space registers (0x30-0x3D) need CMD_ACCESS_STATUS set to read."""
    if 0x2F < reg < 0x3E:
        return reg | _CMD_ACCESS_STATUS
    return reg


def _freq_words(mhz: float) -> "tuple[int, int, int]":
    """FREQ2/1/0 for `mhz`, bit-identical to the ELECHOUSE setMHZ() the Bruce
    build uses (greedy subtraction of the per-register step sizes)."""
    f2 = f1 = f0 = 0
    m = mhz
    while True:
        if m >= 26:
            m -= 26
            f2 += 1
        elif m >= 0.1015625:
            m -= 0.1015625
            f1 += 1
        elif m >= 0.00039675:
            m -= 0.00039675
            f0 += 1
        else:
            return f2 & 0xFF, f1 & 0xFF, f0 & 0xFF


def _antenna_switch(mhz: float) -> "tuple[bool, bool]":
    """(SW0, SW1) levels for the Cap's SP3T antenna switch. Measured on a real
    CardputerZero Cap (433 MHz verified over the air) — they differ from the
    logical labels in M5's public table, implying an inversion on the Cap.
    315 MHz: SW0=0 SW1=1 | 433 MHz: SW0=1 SW1=0 | 868/915 MHz: SW0=1 SW1=1.
    """
    band = 0 if mhz < 374 else (1 if mhz < 650.5 else 2)
    return band != 0, band != 1


# (in_lo, in_hi, high_vco_edge) per supported band; 0.0 edge = always high VCO.
_BANDS = ((280, 348, 322.88), (378, 464, 430.5), (779, 899, 861.0), (900, 928, 0.0))


def _merge_glitches(durations: "list[int]") -> "list[int]":
    """Drop spikes shorter than _GLITCH_US and merge the same-level neighbours they split."""
    merged: "list[int]" = []
    for d in durations:
        if -_GLITCH_US < d < _GLITCH_US:
            continue
        if merged and (merged[-1] > 0) == (d > 0):
            merged[-1] += d
        else:
            merged.append(d)
    return merged


def _build_frames(events: "list[tuple[int, bool]]") -> "list[list[int]]":
    """Turn (timestamp_ns, is_rising) GDO0 edges into signed-duration frames
    (positive = high, negative = low, microseconds).

    Port of Bruce's RfRxCapture reader: the level held during an interval is the
    one *before* the edge that ends it (a rising edge ends a LOW interval).
    Frames close on >=30 ms of silence, glitches (<60 us) are merged away and a
    frame with fewer than 16 surviving pulses is discarded as noise.
    """
    frames: "list[list[int]]" = []
    cur: "list[int]" = []
    last_ns: "int | None" = None

    def finish() -> None:
        merged = _merge_glitches(cur)
        if len(merged) >= _MIN_TRANSITIONS:
            frames.append(merged)

    for ts, rising in events:
        if last_ns is not None:
            gap_ns = ts - last_ns
            if gap_ns >= int(_FRAME_IDLE_S * 1e9) or len(cur) >= _MAX_DURATIONS:
                finish()
                cur = []
            else:
                us = max(1, gap_ns // 1000)
                cur.append(-us if rising else us)
        last_ns = ts
    if cur:
        finish()
    return frames


def _estimate_te(durations: "list[int]") -> int:
    """Base pulse width: ~10th percentile of |duration| (robust to long gaps)."""
    mags = sorted(abs(d) for d in durations)
    return mags[len(mags) // 10] if mags else 0


class RealRfHAL(RfPort):
    def __init__(
        self,
        pins: Any,
        exec_fn: "Callable[[list[str]], tuple[int, str]] | None" = None,
        gpio: Any = None,
        ext5v: Any = None,
        spi_factory: "Callable[[], Any] | None" = None,
        device_exists: "Callable[[str], bool] | None" = None,
    ) -> None:
        self._pins = pins
        self._exec = exec_fn
        self._gpio = gpio
        self._ext5v = ext5v
        self._spi_factory = spi_factory
        self._device_exists = device_exists
        self._spi: Any = None
        self._mode: "tuple[str, str] | None" = None
        self._floor_by_slot: dict[int, float] = {}
        self._freq_mhz: "float | None" = None

    def _default_spi(self) -> Any:
        import spidev
        return spidev.SpiDev()

    def _ensure_hw(self) -> None:
        if self._spi is not None:
            return

        if self._gpio is None:
            self._gpio = LinuxGpio()
        if self._ext5v is None:
            self._ext5v = Ext5vPower()

        power = make_power_strategy(self._pins.power_strategy, gpio=self._gpio, ext5v=self._ext5v)
        power.enable()
        time.sleep(_POWER_SETTLE_S)

        descriptor = CapSpiDescriptor(
            expected_dev=f"/dev/spidev{self._pins.spi_bus}.{self._pins.spi_dev}",
            overlay=self._pins.overlay,
        )
        CapSpiResolver(descriptor, exec_fn=self._exec, device_exists=self._device_exists).resolve()

        spi = (self._spi_factory or self._default_spi)()
        spi.open(self._pins.spi_bus, self._pins.spi_dev)
        spi.mode = self._pins.spi_mode
        spi.max_speed_hz = self._pins.spi_speed_hz
        spi.bits_per_word = 8

        self._gpio.request_output(self._pins.sw0_pin, False)
        self._gpio.request_input(self._pins.g0_pin, edge="both")

        self._spi = spi
        try:
            self._reset_and_probe()
        except Exception:
            self._spi = None
            raise

    def _xfer(self, data: list[int]) -> list[int]:
        return self._spi.xfer2(data)

    def _read_reg(self, reg: int) -> int:
        return self._xfer([_status_addr(reg) | _CMD_READ, 0x00])[1]

    def _write_reg(self, reg: int, value: int) -> None:
        self._xfer([reg & 0x3F, value])

    def _strobe(self, cmd: int) -> None:
        self._xfer([cmd])

    def _reset_and_probe(self) -> None:
        self._strobe(_CMD_SRES)
        time.sleep(_RESET_SETTLE_S)
        version = 0
        for _ in range(_PROBE_ATTEMPTS):
            version = self._read_reg(_REG_VERSION)
            if version in _KNOWN_VERSIONS:
                return
            time.sleep(_PROBE_INTERVAL_S)
        raise RuntimeError(f"CC1101 probe failed: no known VERSION (last read 0x{version:02X})")

    # -- modem configuration -------------------------------------------------

    def _marcstate(self) -> int:
        return self._read_reg(_REG_MARCSTATE) & 0x1F

    def _set_frequency(self, mhz: float) -> None:
        """Retune: IDLE -> FREQ words -> per-band synth trim -> antenna path.
        Port of Bruce's cc1101_set_frequency()/cc1101_calibrate()."""
        self._strobe(_CMD_SIDLE)  # FREQ may only change with the synthesizer off
        f2, f1, f0 = _freq_words(mhz)
        self._write_reg(_REG_FREQ2, f2)
        self._write_reg(_REG_FREQ1, f1)
        self._write_reg(_REG_FREQ0, f0)

        m = int(mhz)
        for lo, hi, high_edge in _BANDS:
            if lo <= m <= hi:
                # FSCTRL0 trim stays 0: the CardputerZero Cap crystal is accurate
                # (Bruce's T-Embed-derived trim shifted TX ~55 kHz off-channel).
                self._write_reg(_REG_FSCTRL0, 0x00)
                if high_edge == 0.0 or mhz >= high_edge:
                    self._write_reg(_REG_TEST0, 0x09)
                    fscal2 = self._xfer([_REG_FSCAL2 | _CMD_READ, 0x00])[1]
                    if fscal2 < 0x20:
                        self._write_reg(_REG_FSCAL2, fscal2 + 0x20)
                else:
                    self._write_reg(_REG_TEST0, 0x0B)
                break

        sw0, sw1 = _antenna_switch(mhz)
        self._gpio.set_value(self._pins.sw0_pin, sw0)
        # IOCFG2 0x2F forces GDO2 low; bit 6 inverts it (0x6F = high). GDO2 is SW1.
        self._write_reg(_REG_IOCFG2, 0x6F if sw1 else 0x2F)
        self._freq_mhz = mhz

    def _configure(self, mode: str, mhz: float, preset: str = "ook") -> None:
        """Bring the CC1101 into async `mode` ('rx' | 'scan' | 'tx') on `mhz`,
        using `preset`'s register image ('ook' | 'fm238' | 'fm476') for the
        'rx'/'tx' modes -- 'scan' always uses the modulation-independent RSSI
        sweep image, regardless of preset. A full reset + register image is
        only needed when the (preset, mode) pair changes; retuning inside the
        same one just reprograms FREQ/antenna."""
        key = ("scan", "scan") if mode == "scan" else (preset, mode)
        if self._mode != key:
            self._strobe(_CMD_SRES)
            time.sleep(_RESET_SETTLE_S)
            image = _MODE_IMAGES["scan"] if mode == "scan" else _PRESET_IMAGES[preset][mode]
            for reg, val in image:
                self._write_reg(reg, val)
            if mode == "tx":
                patable = _PATABLE_OOK_TX if preset == "ook" else _PATABLE_FSK_TX
                self._xfer([_REG_PATABLE | _BURST, *patable])
            self._mode = key
            self._freq_mhz = None
        if self._freq_mhz != mhz:
            self._set_frequency(mhz)

    def _enter_rx(self, mhz: float, mode: str = "rx", preset: str = "ook") -> None:
        self._configure(mode, mhz, preset)
        self._strobe(_CMD_SRX)
        time.sleep(_MODEM_SETTLE_S)

    def _rssi_dbm(self) -> float:
        raw = self._read_reg(_REG_RSSI)
        if raw >= 128:
            return (raw - 256) / 2.0 - 74
        return raw / 2.0 - 74

    # -- cross-HAL power coordination (ADR-0028) ------------------------------

    def sleep(self) -> None:
        """Powers the CC1101 down (SPWD) without disabling the shared Cap
        rail -- used by RealNfcHAL.emulate() to quiet the radio for the
        duration of NFC-A listen mode. Also tri-states GDO0/GDO2 (high-Z,
        the Cap's own vendor driver's idle default) first: SPWD alone stops
        the oscillator but leaves whichever GDOx function was last
        configured -- GDO2 driving the antenna switch, GDO0 wired to the
        host's g0_pin -- asserting a static logic level for the whole time
        the CC1101 is meant to be quiet. See ADR-0028."""
        self._ensure_hw()
        self._write_reg(_REG_IOCFG0, _GDOX_HIGH_Z)
        self._write_reg(_REG_IOCFG2, _GDOX_HIGH_Z)
        self._strobe(_CMD_SPWD)
        self._mode = None
        self._freq_mhz = None

    def wake(self) -> None:
        """Does not itself touch the CC1101: invalidating the cached mode is
        enough to make the next real RF op's existing SRES+settle path in
        _configure() re-initialize the chip, which doubles as the wake pulse.
        See ADR-0028 for why an eager hardware wake was rejected."""
        if self._spi is None:
            return
        self._mode = None
        self._freq_mhz = None

    # -- RfPort --------------------------------------------------------------

    def capabilities(self) -> dict:
        try:
            self._ensure_hw()
            return {"has_cc1101": True, "has_sdr": False}
        except Exception:
            return {"has_cc1101": False, "has_sdr": False}

    def scan_freq(self, freq_mhz: float, timeout_s: float = 5.0) -> "float | None":
        self._ensure_hw()
        self._enter_rx(freq_mhz, "scan")

        # The ambient floor differs a lot by band (measured on a real Cap:
        # ~-97 dBm at 433 MHz but ~-76 dBm around 315), so trigger a fixed
        # margin above the floor sampled now, never below the absolute threshold.
        # Sampled while a signal is already on, that reading would raise the
        # trigger and hide the very signal we want — so keep the lowest floor
        # ever seen for this 10 MHz slice and measure against that.
        sample = min(self._rssi_dbm() for _ in range(_FLOOR_SAMPLES))
        slot = int(freq_mhz // 10)
        floor = min(self._floor_by_slot.get(slot, sample), sample)
        self._floor_by_slot[slot] = floor
        threshold = max(_RSSI_THRESHOLD, floor + _SCAN_MARGIN_DB)

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._rssi_dbm() > threshold:
                self._strobe(_CMD_SIDLE)
                return freq_mhz
            time.sleep(0.01)

        self._strobe(_CMD_SIDLE)
        return None

    def rssi_at(self, freq_mhz: float) -> float:
        """One quick RSSI sample at freq_mhz — no wait, no threshold. Used to
        sweep a band for a live spectrum view (tools/rf/rf_spectrum.py),
        as opposed to scan_freq's "wait for a signal" semantics.
        """
        self._ensure_hw()
        self._enter_rx(freq_mhz, "scan")
        rssi = self._rssi_dbm()
        self._strobe(_CMD_SIDLE)
        return rssi

    def receive(self, freq_mhz: float, timeout_s: float = 10.0, preset: str = "ook") -> "dict | None":
        """Capture one frame from GDO0's demodulated envelope, in `preset`'s
        modem format ('ook' | 'fm238' | 'fm476' -- see _PRESET_IMAGES).

        Returns the first frame (>=16 pulses after glitch filtering) closed by
        30 ms of silence, or None on timeout.
        """
        self._ensure_hw()
        self._enter_rx(freq_mhz, preset=preset)
        g0 = self._pins.g0_pin
        self._gpio.request_input(g0, edge="both")  # drop edges queued before RX settled

        deadline = time.monotonic() + timeout_s
        pending: "list[tuple[int, bool]]" = []
        frame: "list[int] | None" = None
        while time.monotonic() < deadline:
            events = self._gpio.read_edges(g0, min(_FRAME_IDLE_S, max(0.0, deadline - time.monotonic())))
            if events:
                pending.extend(events)
                continue
            if pending:  # silence after activity: the frame is complete
                frames = _build_frames(pending)
                pending = []
                if frames:
                    frame = frames[0]
                    break
        else:
            if pending:
                frames = _build_frames(pending)
                frame = frames[0] if frames else None

        self._strobe(_CMD_SIDLE)
        if frame is None:
            return None

        te = _estimate_te(frame)
        return {
            "freq_hz": int(freq_mhz * 1e6),
            "protocol": "RAW",
            "preset": _PRESET_SIGNAL_NAME[preset],
            "key": 0,
            "bit_len": len(frame),
            "te": te,
            "data": " ".join(str(d) for d in frame),
            "manufacturer": "Unknown",
        }

    def record(
        self,
        freq_mhz: float,
        stop: "Callable[[], bool]",
        on_pulses: "Callable[[list[int]], None]",
        max_s: float = 60.0,
        preset: str = "ook",
    ) -> "dict | None":
        """Read RAW: stream GDO0 edges as signed us durations until stop(),
        in `preset`'s modem format ('ook' | 'fm238' | 'fm476').

        Frames are not split; silences are capped at _RECORD_GAP_CAP_US. Glitches are
        merged once at the end (on_pulses gets the unfiltered batches, which is fine
        for a live picture).
        """
        self._ensure_hw()
        self._enter_rx(freq_mhz, preset=preset)
        g0 = self._pins.g0_pin
        self._gpio.request_input(g0, edge="both")  # drop edges queued before RX settled

        raw: "list[int]" = []
        last_ns: "int | None" = None
        truncated = False
        deadline = time.monotonic() + max_s
        try:
            while not stop():
                if time.monotonic() >= deadline or len(raw) >= MAX_RECORD_PULSES:
                    truncated = True
                    break
                batch: "list[int]" = []
                for ts, rising in self._gpio.read_edges(g0, _RECORD_POLL_S):
                    if last_ns is not None:
                        us = min(max(1, (ts - last_ns) // 1000), _RECORD_GAP_CAP_US)
                        batch.append(-us if rising else us)  # rising ends a LOW interval
                    last_ns = ts
                if batch:
                    raw.extend(batch)
                    on_pulses(batch)
        finally:
            self._strobe(_CMD_SIDLE)

        frame = _merge_glitches(raw[:MAX_RECORD_PULSES])
        if len(frame) < _MIN_TRANSITIONS:
            return None
        return {
            "freq_hz": int(freq_mhz * 1e6),
            "protocol": "RAW",
            "preset": _PRESET_SIGNAL_NAME[preset],
            "key": 0,
            "bit_len": len(frame),
            "te": _estimate_te(frame),
            "data": " ".join(str(d) for d in frame),
            "manufacturer": "Unknown",
            "truncated": truncated,
        }

    def transmit(self, signal: dict, freq_mhz: float) -> None:
        """Replay signed pulse durations (us) by keying GDO0 while in TX, in
        the modem format named by signal["preset"] (Flipper-style long or
        short name -- see _preset_key(); unrecognized/missing names fall back
        to OOK, matching every caller that predates FSK support)."""
        durations = [int(p) for p in str(signal.get("data", "")).split()]
        if not durations:
            return
        self._ensure_hw()
        g0 = self._pins.g0_pin
        self._configure("tx", freq_mhz, preset=_preset_key(signal.get("preset")))

        self._gpio.request_output(g0, False)  # GDO0 is the modulation input in TX
        try:
            self._strobe(_CMD_STX)
            deadline = time.monotonic() + 0.05
            while self._marcstate() != _MARC_TX:  # autocal takes < 1 ms
                if time.monotonic() > deadline:
                    raise RuntimeError("CC1101 did not enter TX")
                time.sleep(0.0005)
            self._emit_durations(g0, durations)
        finally:
            self._gpio.set_value(g0, False)
            self._strobe(_CMD_SIDLE)
            self._gpio.request_input(g0, edge="both")

    def _emit_durations(self, offset: int, durations: "list[int]") -> None:
        """Bit-bang +high/-low microsecond pulses with a busy-wait on a monotonic
        clock (sub-ms accuracy; a sleep() would stretch every pulse)."""
        try:  # best effort: fewer preemptions mid-pulse; needs CAP_SYS_NICE
            os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(30))
        except (OSError, AttributeError):
            pass
        set_value = self._gpio.set_value
        clock = time.perf_counter_ns
        t = clock()
        for d in durations:
            set_value(offset, d > 0)
            t += abs(d) * 1000
            while clock() < t:
                pass
