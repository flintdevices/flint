"""Real RF HAL — CC1101 via SPI on M5Stack Cap-CC1101.

Pinmap (Cardputer-Adv → Cap CC1101):
  CC1101_CS    → G5   (SPI bus 1, dev 0)
  CC1101_RF_SW0 → G13  (band select: 0=315/433 MHz, 1=868/915 MHz)
  CC1101_G0    → G15  (GDO0: RX/TX status)
  SPI_SCLK     → G40
  SPI_MOSI     → G14
  SPI_MISO     → G39
"""
from __future__ import annotations

import time
from typing import Any


# CC1101 register addresses
_PKTCTRL0 = 0x08
_FREQ2    = 0x0D
_FREQ1    = 0x0E
_FREQ0    = 0x0F
_MDMCFG4  = 0x10
_MDMCFG3  = 0x11
_MDMCFG2  = 0x12
_RSSI     = 0x34  # status register (read with 0x40 | 0x80 | addr)

# CC1101 strobes
_SRES  = 0x30
_SRX   = 0x34
_STX   = 0x35
_SIDLE = 0x36

# CC1101 FIFO
_RXFIFO = 0x3F  # burst read: 0x80 | 0x40 | 0x3F

_XOSC_MHZ = 26.0  # CC1101 crystal frequency
_RSSI_THRESHOLD = -80  # dBm


class RealRfHAL:
    _SPI_BUS = 1
    _SPI_DEV = 0
    _CS_PIN  = 5    # G5
    _SW0_PIN = 13   # G13
    _G0_PIN  = 15   # G15 (GDO0)

    def __init__(self, exec_fn) -> None:
        self._exec = exec_fn
        self._spi: Any = None
        self._gpio_ready = False

    def _ensure_hw(self) -> None:
        if self._spi is not None:
            return
        import spidev
        import RPi.GPIO as GPIO

        GPIO.setmode(GPIO.BCM)
        GPIO.setup(self._SW0_PIN, GPIO.OUT, initial=GPIO.LOW)
        GPIO.setup(self._G0_PIN, GPIO.IN)
        self._gpio_ready = True

        spi = spidev.SpiDev()
        spi.open(self._SPI_BUS, self._SPI_DEV)
        spi.max_speed_hz = 6_000_000
        spi.mode = 0
        self._spi = spi

        self._cc1101_reset()

    def _set_band(self, freq_mhz: float) -> None:
        import RPi.GPIO as GPIO
        GPIO.output(self._SW0_PIN, GPIO.HIGH if freq_mhz >= 500 else GPIO.LOW)

    def _cc1101_write_reg(self, addr: int, value: int) -> None:
        self._spi.xfer2([addr & 0x3F, value])

    def _cc1101_read_reg(self, addr: int) -> int:
        result = self._spi.xfer2([0x80 | addr, 0x00])
        return result[1]

    def _cc1101_strobe(self, cmd: int) -> None:
        self._spi.xfer2([cmd])

    def _cc1101_reset(self) -> None:
        self._cc1101_strobe(_SRES)
        time.sleep(0.01)

    def _cc1101_configure(self, freq_mhz: float, modulation: str = "OOK") -> None:
        freq_word = int(freq_mhz * 1e6 / (_XOSC_MHZ * 1e6 / 65536))
        self._cc1101_write_reg(_FREQ2, (freq_word >> 16) & 0xFF)
        self._cc1101_write_reg(_FREQ1, (freq_word >> 8) & 0xFF)
        self._cc1101_write_reg(_FREQ0, freq_word & 0xFF)

        # OOK/ASK modulation, no sync word, variable packet length
        if modulation == "OOK":
            self._cc1101_write_reg(_MDMCFG4, 0x87)  # channel BW ~100kHz
            self._cc1101_write_reg(_MDMCFG3, 0x83)  # 4800 baud
            self._cc1101_write_reg(_MDMCFG2, 0x30)  # OOK, no sync
        # Infinite packet length mode for raw capture
        self._cc1101_write_reg(_PKTCTRL0, 0x02)

    def _rssi_dbm(self) -> float:
        raw = self._cc1101_read_reg(0x74)  # RSSI status reg
        if raw >= 128:
            return (raw - 256) / 2.0 - 74
        return raw / 2.0 - 74

    def capabilities(self) -> dict:
        try:
            self._ensure_hw()
            return {"has_cc1101": True, "has_sdr": False}
        except Exception:
            return {"has_cc1101": False, "has_sdr": False}

    def scan_freq(self, freq_mhz: float, timeout_s: float = 5.0) -> float | None:
        self._ensure_hw()
        self._set_band(freq_mhz)
        self._cc1101_configure(freq_mhz)
        self._cc1101_strobe(_SRX)

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._rssi_dbm() > _RSSI_THRESHOLD:
                self._cc1101_strobe(_SIDLE)
                return freq_mhz
            time.sleep(0.05)

        self._cc1101_strobe(_SIDLE)
        return None

    def receive(self, freq_mhz: float, timeout_s: float = 10.0) -> dict | None:
        import RPi.GPIO as GPIO

        self._ensure_hw()
        self._set_band(freq_mhz)
        self._cc1101_configure(freq_mhz, modulation="OOK")
        self._cc1101_strobe(_SRX)

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if GPIO.input(self._G0_PIN):
                break
            time.sleep(0.005)
        else:
            self._cc1101_strobe(_SIDLE)
            return None

        # Read available bytes from RX FIFO
        fifo_bytes = self._spi.xfer2([0xFF, 0x00])[1]  # RXBYTES status
        if fifo_bytes == 0:
            self._cc1101_strobe(_SIDLE)
            return None

        raw = self._spi.xfer2([0xBF] + [0x00] * fifo_bytes)[1:]
        self._cc1101_strobe(_SIDLE)

        # Decode raw bytes to OOK timing string
        te = 270
        timing_parts = []
        for byte in raw:
            for bit in range(7, -1, -1):
                if byte & (1 << bit):
                    timing_parts.append(str(te))
                else:
                    timing_parts.append(str(-te))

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
        import RPi.GPIO as GPIO

        self._ensure_hw()
        self._set_band(freq_mhz)
        self._cc1101_configure(freq_mhz, modulation="OOK")

        # Convert timing elements back to bytes
        parts = signal.get("data", "").split()
        payload: list[int] = []
        byte_val = 0
        bit_count = 0
        for part in parts:
            val = int(part)
            bit = 1 if val > 0 else 0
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

        # Write to TX FIFO and send
        self._spi.xfer2([0x3F] + payload[:62])  # FIFO max 64 bytes
        self._cc1101_strobe(_STX)

        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if not GPIO.input(self._G0_PIN):
                break
            time.sleep(0.005)

        self._cc1101_strobe(_SIDLE)
