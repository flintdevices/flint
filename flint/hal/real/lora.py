"""Real LoRa HAL — SX1262 via SPI + PI4IOE antenna switch + ATGM336H GPS via UART.

Pinmap (Cardputer-Adv → Cap-LoRa-1262):
  LoRa_RST   → G3   (reset, active low)
  LoRa_IRQ   → G4   (DIO1)
  LoRa_BUSY  → G6   (busy flag)
  LoRa_SCK   → G40
  LoRa_MOSI  → G14
  LoRa_MISO  → G39
  LoRa_NSS   → G5   (SPI CS, active low)

  GPS_RX     → G13  (UART TX from host side)
  GPS_TX     → G15  (UART RX from host side)

  PI4IOE SDA → G8
  PI4IOE SCL → G9
  PI4IOE P0  → antenna switch enable (must be HIGH before any RF operation)
"""
from __future__ import annotations

import time
from typing import Any

from flint.hal.ports import LoraPort

# SX1262 opcodes
_OP_SET_STANDBY     = 0x80
_OP_SET_PACKET_TYPE = 0x8A
_OP_SET_RF_FREQ     = 0x86
_OP_SET_TX_PARAMS   = 0x8E
_OP_SET_MOD_PARAMS  = 0x8B
_OP_SET_PKT_PARAMS  = 0x8C
_OP_SET_RX          = 0x82
_OP_SET_TX          = 0x83
_OP_WRITE_BUFFER    = 0x0E
_OP_READ_BUFFER     = 0x1E
_OP_GET_IRQ_STATUS  = 0x12
_OP_CLR_IRQ_STATUS  = 0x02
_OP_GET_RSSI_INST   = 0x15
_OP_GET_PKT_STATUS  = 0x14
_OP_RESET           = 0xC0  # not a real opcode — reset is GPIO

# SX1262 IRQ flags
_IRQ_TX_DONE        = 0x0001
_IRQ_RX_DONE        = 0x0002
_IRQ_TIMEOUT        = 0x0200
_IRQ_CRC_ERR        = 0x0040

# PI4IOE I2C address (default A0=A1=A2=0)
_PI4IOE_ADDR        = 0x43
_PI4IOE_OUTPUT_REG  = 0x05

_XTAL_FREQ          = 32_000_000  # SX1262 crystal: 32 MHz


class RealLoraHAL(LoraPort):
    def __init__(self, pins, gps_pins=None) -> None:
        self._pins        = pins
        self._gps_pins    = gps_pins   # GpsPins | None
        self._spi: Any    = None
        self._gpio_ready  = False
        self._i2c: Any    = None
        self._configured  = False
        self._freq_mhz: float = 915.0

    # ------------------------------------------------------------------ #
    # Hardware init                                                        #
    # ------------------------------------------------------------------ #

    def _ensure_hw(self) -> None:
        if self._spi is not None:
            return
        import spidev
        import RPi.GPIO as GPIO
        import smbus2

        GPIO.setmode(GPIO.BCM)
        GPIO.setup(self._pins.rst_pin,  GPIO.OUT, initial=GPIO.HIGH)
        GPIO.setup(self._pins.busy_pin, GPIO.IN)
        GPIO.setup(self._pins.irq_pin,  GPIO.IN)
        self._gpio_ready = True

        # Enable RF antenna switch via PI4IOE P0
        self._i2c = smbus2.SMBus(self._pins.i2c_bus)
        self._i2c.write_byte_data(_PI4IOE_ADDR, _PI4IOE_OUTPUT_REG, 0x01)
        time.sleep(0.005)

        spi = spidev.SpiDev()
        spi.open(self._pins.spi_bus, self._pins.spi_dev)
        spi.max_speed_hz = 8_000_000
        spi.mode = 0
        self._spi = spi

        self._sx1262_reset()
        self._sx1262_set_standby()

    def _wait_busy(self, timeout_s: float = 1.0) -> None:
        import RPi.GPIO as GPIO
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if not GPIO.input(self._pins.busy_pin):
                return
            time.sleep(0.001)
        raise TimeoutError("SX1262 busy timeout")

    def _sx1262_cmd(self, opcode: int, *args: int) -> list[int]:
        self._wait_busy()
        data = [opcode] + list(args)
        result = self._spi.xfer2(data)
        return result

    def _sx1262_reset(self) -> None:
        import RPi.GPIO as GPIO
        GPIO.output(self._pins.rst_pin, GPIO.LOW)
        time.sleep(0.002)
        GPIO.output(self._pins.rst_pin, GPIO.HIGH)
        time.sleep(0.010)
        self._wait_busy()

    def _sx1262_set_standby(self) -> None:
        self._sx1262_cmd(_OP_SET_STANDBY, 0x00)  # STDBY_RC

    def _sx1262_set_freq(self, freq_mhz: float) -> None:
        freq_word = int(freq_mhz * 1e6 / _XTAL_FREQ * (1 << 25))
        self._sx1262_cmd(
            _OP_SET_RF_FREQ,
            (freq_word >> 24) & 0xFF,
            (freq_word >> 16) & 0xFF,
            (freq_word >> 8) & 0xFF,
            freq_word & 0xFF,
        )

    def _sx1262_set_lora_mod_params(self, sf: int, bw_khz: float, cr: int) -> None:
        bw_reg_map = {125.0: 0x04, 250.0: 0x05, 500.0: 0x06}
        bw_reg = bw_reg_map.get(bw_khz, 0x04)
        cr_reg = cr - 4  # SX1262: 0x01=4/5 … 0x04=4/8
        self._sx1262_cmd(_OP_SET_MOD_PARAMS, sf, bw_reg, cr_reg, 0x00)

    def _sx1262_set_packet_params(self, preamble: int = 8, payload_len: int = 255) -> None:
        self._sx1262_cmd(
            _OP_SET_PKT_PARAMS,
            (preamble >> 8) & 0xFF, preamble & 0xFF,
            0x00,         # implicit header
            payload_len,
            0x01,         # CRC on
            0x00,         # no invert IQ
        )

    def _get_irq(self) -> int:
        result = self._sx1262_cmd(_OP_GET_IRQ_STATUS, 0x00, 0x00, 0x00)
        return (result[1] << 8) | result[2]

    def _clear_irq(self, mask: int = 0xFFFF) -> None:
        self._sx1262_cmd(_OP_CLR_IRQ_STATUS, (mask >> 8) & 0xFF, mask & 0xFF)

    def _wait_irq_flag(self, flag: int, timeout_s: float) -> bool:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._get_irq() & flag:
                return True
            time.sleep(0.005)
        return False

    # ------------------------------------------------------------------ #
    # Public HAL methods                                                   #
    # ------------------------------------------------------------------ #

    def capabilities(self) -> dict:
        try:
            self._ensure_hw()
            return {"has_lora": True, "has_gps": True, "freq_min_mhz": 868.0, "freq_max_mhz": 923.0}
        except Exception:
            return {"has_lora": False, "has_gps": False, "freq_min_mhz": 868.0, "freq_max_mhz": 923.0}

    def configure(self, freq_mhz: float, sf: int = 9, bw_khz: float = 125.0, cr: int = 5, tx_power: int = 14) -> None:
        self._ensure_hw()
        self._freq_mhz = freq_mhz
        self._sx1262_set_standby()
        self._sx1262_cmd(_OP_SET_PACKET_TYPE, 0x01)  # LoRa mode
        self._sx1262_set_freq(freq_mhz)
        self._sx1262_set_lora_mod_params(sf, bw_khz, cr)
        self._sx1262_set_packet_params()
        # TX power: ramp time 200µs, power in dBm offset by -9
        power_reg = max(-9, min(22, tx_power)) + 9
        self._sx1262_cmd(_OP_SET_TX_PARAMS, power_reg, 0x04)
        self._configured = True

    def send(self, payload: bytes) -> None:
        if not self._configured:
            raise RuntimeError("Call lora_configure() before lora_send()")
        self._ensure_hw()
        self._clear_irq()
        # Write payload to buffer at offset 0
        self._sx1262_cmd(_OP_WRITE_BUFFER, 0x00, *list(payload))
        self._sx1262_set_packet_params(payload_len=len(payload))
        # TX with timeout 0x000000 = no timeout
        self._sx1262_cmd(_OP_SET_TX, 0x00, 0x00, 0x00)
        if not self._wait_irq_flag(_IRQ_TX_DONE, timeout_s=5.0):
            raise TimeoutError("LoRa TX timeout")
        self._clear_irq()
        self._sx1262_set_standby()

    def receive(self, timeout_s: float = 10.0) -> "dict | None":
        if not self._configured:
            raise RuntimeError("Call lora_configure() before lora_receive()")
        self._ensure_hw()
        self._clear_irq()
        # Continuous RX — timeout encoded as 24-bit symbols * 15.625µs
        self._sx1262_cmd(_OP_SET_RX, 0xFF, 0xFF, 0xFF)

        if not self._wait_irq_flag(_IRQ_RX_DONE | _IRQ_TIMEOUT, timeout_s):
            self._sx1262_set_standby()
            return None

        irq = self._get_irq()
        self._clear_irq()
        self._sx1262_set_standby()

        if irq & _IRQ_TIMEOUT:
            return None
        if irq & _IRQ_CRC_ERR:
            return None

        # Read buffer status: [status, payload_len, buf_offset]
        buf_status = self._sx1262_cmd(_OP_READ_BUFFER, 0x00, 0x00, 0x00)
        payload_len = buf_status[1] if len(buf_status) > 1 else 0
        buf_offset  = buf_status[2] if len(buf_status) > 2 else 0

        if payload_len == 0:
            return None

        raw = self._sx1262_cmd(_OP_READ_BUFFER, buf_offset, *([0x00] * (payload_len + 1)))
        payload = bytes(raw[2:2 + payload_len])

        # Packet status: [status, rssi_pkt, snr_pkt, signal_rssi_pkt, freq_error_msb, freq_error_mid, freq_error_lsb]
        pkt_status = self._sx1262_cmd(_OP_GET_PKT_STATUS, *([0x00] * 4))
        rssi = -(pkt_status[1] >> 1) if len(pkt_status) > 1 else -100
        snr_raw = pkt_status[2] if len(pkt_status) > 2 else 0
        snr = (snr_raw if snr_raw < 128 else snr_raw - 256) / 4.0

        return {"payload": payload, "rssi": rssi, "snr": snr, "freq_error_hz": 0}

    def gps_read(self, timeout_s: float = 5.0) -> "dict | None":
        """Read NMEA sentences from ATGM336H until a valid GGA fix is found."""
        import serial
        if self._gps_pins is None:
            return None
        try:
            ser = serial.Serial(self._gps_pins.uart_port, self._gps_pins.uart_baud, timeout=1.0)
        except Exception:
            return None
        try:
            deadline = time.monotonic() + timeout_s
            while time.monotonic() < deadline:
                line = ser.readline().decode("ascii", errors="ignore").strip()
                if line.startswith("$GNGGA") or line.startswith("$GPGGA"):
                    parts = line.split(",")
                    if len(parts) < 10 or parts[2] == "" or parts[6] == "0":
                        continue
                    lat = _parse_nmea_coord(parts[2], parts[3])
                    lon = _parse_nmea_coord(parts[4], parts[5])
                    satellites = int(parts[7]) if parts[7] else 0
                    hdop = float(parts[8]) if parts[8] else 99.9
                    alt_m = float(parts[9]) if parts[9] else 0.0
                    return {
                        "lat": lat, "lon": lon, "alt_m": alt_m,
                        "satellites": satellites, "hdop": hdop, "speed_kmh": 0.0,
                    }
        finally:
            ser.close()
        return None


def _parse_nmea_coord(raw: str, hemi: str) -> float:
    """Convert NMEA ddmm.mmmm / dddmm.mmmm to decimal degrees."""
    if not raw:
        return 0.0
    dot = raw.index(".")
    degrees = float(raw[:dot - 2])
    minutes = float(raw[dot - 2:])
    value = degrees + minutes / 60.0
    if hemi in ("S", "W"):
        value = -value
    return value
