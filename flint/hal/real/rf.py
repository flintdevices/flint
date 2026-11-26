"""Real RF HAL — CC1101 via SPI on the M5Stack Cap CC1101 (+NFC) bus.

Routed through the SP1 Cap-Bus primitives (CapSpiResolver, CapPowerStrategy,
LinuxGpio). The bring-up + reset/probe sequence is ported from the vendor
CC1101Radio driver (`Cap-CC1101-SubG-Chat`, CC1101Radio::begin/resetChip/
chipVersion) and CardputerZeroCc1101Power::enable, and was validated on real
CardputerZero hardware (SP3 Passo 1, 2026-09-25): VERSION=0x14 read via this
exact sequence. CS is entirely kernel-managed spidev — the vendor driver uses
no manual GPIO CS toggling (cs_gpio=-1). See
docs/superpowers/specs/2026-09-25-cap-hal-rebase-design.md.
"""
from __future__ import annotations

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

# CC1101 SPI header bits
_CMD_READ          = 0x80
_CMD_ACCESS_STATUS = 0x40

# CC1101 config registers
_REG_FREQ2    = 0x0D
_REG_FREQ1    = 0x0E
_REG_FREQ0    = 0x0F
_REG_MDMCFG4  = 0x10
_REG_MDMCFG3  = 0x11
_REG_MDMCFG2  = 0x12
_REG_PKTCTRL0 = 0x08

# CC1101 status registers (0x30-0x3D; require CMD_ACCESS_STATUS to read)
_REG_PARTNUM = 0x30
_REG_VERSION = 0x31
_REG_RSSI    = 0x34
_REG_RXBYTES = 0x3B
_RXFIFO      = 0x3F

_REG_IOCFG0 = 0x02
_GDOX_RX_FIFO_FULL_OR_PKT_END = 0x01
_REG_FIFOTHR = 0x03
_FIFO_THR_TX_1_RX_64 = 0x0F
_CMD_SFRX = 0x3A

_KNOWN_VERSIONS = {0x04, 0x14, 0x20, 0x3F, 0x94, 0xBF, 0xFC}
_XOSC_MHZ = 26.0
_RSSI_THRESHOLD = -80  # dBm

_POWER_SETTLE_S   = 0.1   # confirmed on device: vendor binary logs "waiting 100 ms"
_RESET_SETTLE_S   = 0.15  # post-SRES settle, per vendor CC1101Radio::resetChip
_PROBE_ATTEMPTS   = 10
_PROBE_INTERVAL_S = 0.02


def _status_addr(reg: int) -> int:
    """Status-space registers (0x30-0x3D) need CMD_ACCESS_STATUS set to read."""
    if 0x2F < reg < 0x3E:
        return reg | _CMD_ACCESS_STATUS
    return reg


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
        self._gpio.request_input(self._pins.g0_pin, edge="rising")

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

    def _set_band(self, freq_mhz: float) -> None:
        self._gpio.set_value(self._pins.sw0_pin, freq_mhz >= 500)

    def _configure(self, freq_mhz: float, modulation: str = "OOK") -> None:
        freq_word = int(freq_mhz * 1e6 / (_XOSC_MHZ * 1e6 / 65536))
        self._write_reg(_REG_FREQ2, (freq_word >> 16) & 0xFF)
        self._write_reg(_REG_FREQ1, (freq_word >> 8) & 0xFF)
        self._write_reg(_REG_FREQ0, freq_word & 0xFF)

        if modulation == "OOK":
            self._write_reg(_REG_MDMCFG4, 0x87)  # channel BW ~100kHz
            self._write_reg(_REG_MDMCFG3, 0x83)  # 4800 baud
            self._write_reg(_REG_MDMCFG2, 0x30)  # OOK, no sync
        self._write_reg(_REG_PKTCTRL0, 0x02)  # infinite packet length, raw capture

    def _rssi_dbm(self) -> float:
        raw = self._read_reg(_REG_RSSI)
        if raw >= 128:
            return (raw - 256) / 2.0 - 74
        return raw / 2.0 - 74

    def capabilities(self) -> dict:
        try:
            self._ensure_hw()
            return {"has_cc1101": True, "has_sdr": False}
        except Exception:
            return {"has_cc1101": False, "has_sdr": False}

    def scan_freq(self, freq_mhz: float, timeout_s: float = 5.0) -> "float | None":
        self._ensure_hw()
        self._set_band(freq_mhz)
        self._configure(freq_mhz)
        self._strobe(_CMD_SRX)

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._rssi_dbm() > _RSSI_THRESHOLD:
                self._strobe(_CMD_SIDLE)
                return freq_mhz
            # PKTCTRL0's infinite-packet mode fills the 64-byte RX FIFO in
            # ~107ms at 4800 baud; once it overflows (RXFIFO_OVERFLOW),
            # RSSI reads freeze at a stale value until RX is flushed and
            # re-entered. Without this, a scan sitting on one frequency
            # for longer than that window goes effectively deaf -- confirmed
            # live against a real transmitter held next to the antenna for
            # 12s straight and never detected (2026-11-25). Same fix as
            # receive()'s _rearm_receive(), called here on every poll since
            # scan_freq() has no GDO0 FIFO-full signal of its own to time it.
            self._rearm_receive()
            time.sleep(0.05)

        self._strobe(_CMD_SIDLE)
        return None

    def rssi_at(self, freq_mhz: float) -> float:
        """One quick RSSI sample at freq_mhz — no wait, no threshold. Used to
        sweep a band for a live spectrum view (tools/rf/rf_spectrum.py),
        as opposed to scan_freq's "wait for a signal" semantics.
        """
        self._ensure_hw()
        self._set_band(freq_mhz)
        self._configure(freq_mhz)
        self._strobe(_CMD_SRX)
        time.sleep(0.005)  # brief PLL/AGC settle, matches Bruce's fast_scan()
        rssi = self._rssi_dbm()
        self._strobe(_CMD_SIDLE)
        return rssi

    def _arm_receive(self) -> None:
        self._write_reg(_REG_IOCFG0, _GDOX_RX_FIFO_FULL_OR_PKT_END)  # GDO0 must signal RX activity, not float
        self._write_reg(_REG_FIFOTHR, _FIFO_THR_TX_1_RX_64)  # 64-byte RX threshold, reduces noise triggers
        self._strobe(_CMD_SRX)

    def _rearm_receive(self) -> None:
        # SFRX is only valid from IDLE; matches vendor CC1101Radio::flushRx().
        self._strobe(_CMD_SIDLE)
        self._strobe(_CMD_SFRX)
        self._strobe(_CMD_SFRX)
        self._strobe(_CMD_SRX)

    def receive(self, freq_mhz: float, timeout_s: float = 10.0) -> "dict | None":
        self._ensure_hw()
        self._set_band(freq_mhz)
        self._configure(freq_mhz, modulation="OOK")
        self._arm_receive()

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._gpio.get_value(self._pins.g0_pin):
                if self._rssi_dbm() > _RSSI_THRESHOLD:
                    break
                # FIFO-full trigger from ambient noise, not a real signal — keep listening.
                self._rearm_receive()
            time.sleep(0.005)
        else:
            self._strobe(_CMD_SIDLE)
            return None

        fifo_bytes = self._read_reg(_REG_RXBYTES)
        if fifo_bytes == 0:
            self._strobe(_CMD_SIDLE)
            return None

        raw = self._xfer([_RXFIFO | _CMD_READ | 0x40] + [0x00] * fifo_bytes)[1:]
        self._strobe(_CMD_SIDLE)

        te = 270
        timing_parts = []
        for byte in raw:
            for bit in range(7, -1, -1):
                timing_parts.append(str(te) if byte & (1 << bit) else str(-te))

        return {
            "freq_hz": int(freq_mhz * 1e6),
            "protocol": "RAW",
            "preset": "FuriHalSubGhzPresetOok270Async",
            "key": 0,
            "bit_len": len(raw) * 8,
            "te": te,
            "data": " ".join(timing_parts),
            "manufacturer": "Unknown",
        }

    def transmit(self, signal: dict, freq_mhz: float) -> None:
        self._ensure_hw()
        self._set_band(freq_mhz)
        self._configure(freq_mhz, modulation="OOK")

        parts = signal.get("data", "").split()
        payload: list[int] = []
        byte_val = 0
        bit_count = 0
        for part in parts:
            bit = 1 if int(part) > 0 else 0
            byte_val = (byte_val << 1) | bit
            bit_count += 1
            if bit_count == 8:
                payload.append(byte_val)
                byte_val = 0
                bit_count = 0
        if bit_count:
            payload.append(byte_val << (8 - bit_count))

        if not payload:
            return

        self._xfer([_RXFIFO | 0x40] + payload[:62])  # FIFO burst write, max 64 bytes
        self._strobe(_CMD_STX)

        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if not self._gpio.get_value(self._pins.g0_pin):
                break
            time.sleep(0.005)

        self._strobe(_CMD_SIDLE)
