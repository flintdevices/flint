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

import logging
import time
from typing import Any

from flint.hal.ports import LoraPort
from flint.hal.real.cap_power import make_power_strategy
from flint.hal.real.ext5v import Ext5vPower
from flint.hal.real.linux_gpio import LinuxGpio

_log = logging.getLogger(__name__)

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
_OP_GET_RX_BUFFER_STATUS = 0x13
_OP_GET_IRQ_STATUS  = 0x12
_OP_CLR_IRQ_STATUS  = 0x02
_OP_SET_DIO_IRQ_PARAMS    = 0x08
_OP_SET_DIO3_AS_TCXO_CTRL = 0x97
_OP_CLEAR_DEVICE_ERRORS   = 0x07
_OP_GET_DEVICE_ERRORS     = 0x17
_OP_CALIBRATE             = 0x89
_OP_GET_RSSI_INST   = 0x15
_OP_GET_PKT_STATUS  = 0x14
_OP_GET_STATUS      = 0xC0

# SX1262 IRQ flags
_IRQ_TX_DONE        = 0x0001
_IRQ_RX_DONE        = 0x0002
_IRQ_TIMEOUT        = 0x0200
_IRQ_CRC_ERR        = 0x0040
_IRQ_MASK_ALL       = _IRQ_TX_DONE | _IRQ_RX_DONE | _IRQ_TIMEOUT | _IRQ_CRC_ERR

# TCXO startup: voltage code 0x07 == 3.3V, delay in 15.625us units (0x0140 ==
# ~5ms). Empirically confirmed on real Cap-LoRa-1262 hardware 2026-12-05 — see
# ADR-0031. Not independently cross-checked against a module datasheet (none
# available); without this, GetDeviceErrors reports XOSC_START_ERR (bit 5)
# and TX never completes.
_TCXO_VOLTAGE       = 0x07
_TCXO_DELAY         = 0x000140

# PI4IOE I2C address (default A0=A1=A2=0)
_PI4IOE_ADDR        = 0x43
_PI4IOE_OUTPUT_REG  = 0x05

_XTAL_FREQ          = 32_000_000  # SX1262 crystal: 32 MHz

# Not yet measured on real hardware for the LoRa cap specifically; reusing
# the RF/NFC cap's confirmed EXT5V settle time (flint/hal/real/rf.py,
# flint/hal/real/nfc.py) as a starting point since all three share the same
# Cap-Bus EXT5V rail.
_POWER_SETTLE_S     = 0.1


class _Pi4ioeAntennaSwitch:
    """PI4IOE P0 output = SX1262 antenna-path enable (ADR-0030 gap fix:
    this must run only after EXT5V is on, or the I2C write gets no ACK —
    confirmed on real CardputerZero hardware, 2026-12-05)."""

    def __init__(self, i2c: Any) -> None:
        self._i2c = i2c

    def setup(self) -> None:
        self._i2c.write_byte_data(_PI4IOE_ADDR, _PI4IOE_OUTPUT_REG, 0x01)
        time.sleep(0.005)

    def teardown(self) -> None:
        self._i2c.write_byte_data(_PI4IOE_ADDR, _PI4IOE_OUTPUT_REG, 0x00)


class RealLoraHAL(LoraPort):
    def __init__(self, pins, gps_pins=None, gpio: Any = None, ext5v: Any = None) -> None:
        self._pins        = pins
        self._gps_pins    = gps_pins   # GpsPins | None
        self._gpio        = gpio
        self._ext5v       = ext5v
        self._spi: Any    = None
        self._gpio_ready  = False
        self._i2c: Any    = None
        self._configured  = False
        self._freq_mhz: float = 915.0

    # ------------------------------------------------------------------ #
    # Hardware init                                                        #
    # ------------------------------------------------------------------ #

    def _ensure_power(self) -> None:
        """Turn on the Cap's EXT5V rail (+ antenna switch) if not already on.

        The whole Cap-LoRa-1262 module — SX1262, PI4IOE antenna switch and the
        ATGM336H GPS — is dead without EXT5V. Idempotent: Ext5vPower.enable()
        no-ops when already on, and the PI4IOE write is cheap to repeat.
        """
        if self._gpio is None:
            self._gpio = LinuxGpio()
        if self._ext5v is None:
            self._ext5v = Ext5vPower()
        if self._i2c is None:
            import smbus2
            self._i2c = smbus2.SMBus(self._pins.i2c_bus)

        power = make_power_strategy(
            self._pins.power_strategy, gpio=self._gpio, ext5v=self._ext5v,
            antenna=_Pi4ioeAntennaSwitch(self._i2c),
        )
        power.enable()
        time.sleep(_POWER_SETTLE_S)

    def _ensure_hw(self) -> None:
        if self._spi is not None:
            return
        import spidev

        self._ensure_power()

        # ADR-0030 gap fix: this used to `import RPi.GPIO`, which on this
        # kernel's lgpio backend creates a `.lgd-nfy<N>` notify-pipe file in
        # the process's cwd — `/opt/flint`, owned by root, unwritable by the
        # unprivileged `pi` user flint runs as. That raised FileNotFoundError
        # on every real-hardware attempt (confirmed 2026-12-05). RF/NFC
        # already avoid RPi.GPIO for this exact reason (flint/hal/CLAUDE.md:
        # "the only Cap-Bus module permitted to import `gpiod`" is
        # `LinuxGpio`) — LoRa's rst_pin/busy_pin now go through the same
        # shared adapter instead.
        self._gpio.request_output(self._pins.rst_pin, True)
        self._gpio.request_input(self._pins.busy_pin)
        self._gpio_ready = True

        spi = spidev.SpiDev()
        spi.open(self._pins.spi_bus, self._pins.spi_dev)
        spi.max_speed_hz = 8_000_000
        spi.mode = 0
        self._spi = spi

        self._sx1262_reset()
        self._sx1262_set_standby()
        self._sx1262_init_clock_and_irqs()

    def _sx1262_init_clock_and_irqs(self) -> None:
        """TCXO startup + IRQ-mask enable — both missing before, both
        required for TX/RX to ever complete on this hardware (ADR-0031,
        confirmed 2026-12-05):

        - Without SetDIO3AsTCXOCtrl, GetDeviceErrors reports XOSC_START_ERR
          (bit 5, 0x0020): the crystal this module actually uses is a TCXO
          that needs DIO3 to supply its startup voltage, not a free-running
          crystal. The chip still responded to every SPI command (GetStatus/
          GetPacketType round-tripped correctly throughout), which is why
          this wasn't caught as an SPI wiring problem.
        - Without SetDioIrqParams, GetIrqStatus always read 0x0000 — on the
          SX126x, IrqStatus only latches bits enabled in the IRQ mask, which
          defaults to "nothing enabled" after reset. The chip was genuinely
          transmitting the whole time (GetStatus's ChipMode field showed
          TX -> STBY_RC right on the packet's expected airtime), but
          _wait_irq_flag(_IRQ_TX_DONE) could never see it, causing every
          send() to hit "LoRa TX timeout" regardless of the _get_irq()
          byte-offset fix above.
        """
        delay = _TCXO_DELAY
        self._sx1262_cmd(
            _OP_SET_DIO3_AS_TCXO_CTRL, _TCXO_VOLTAGE,
            (delay >> 16) & 0xFF, (delay >> 8) & 0xFF, delay & 0xFF,
        )
        self._sx1262_cmd(_OP_CLEAR_DEVICE_ERRORS, 0x00, 0x00)
        self._sx1262_cmd(_OP_CALIBRATE, 0x7F)  # calibrate everything
        time.sleep(0.05)

        mask_hi, mask_lo = (_IRQ_MASK_ALL >> 8) & 0xFF, _IRQ_MASK_ALL & 0xFF
        self._sx1262_cmd(
            _OP_SET_DIO_IRQ_PARAMS,
            mask_hi, mask_lo,  # IrqMask
            mask_hi, mask_lo,  # Dio1Mask
            0x00, 0x00,        # Dio2Mask
            0x00, 0x00,        # Dio3Mask (DIO3 is TCXO control, not an IRQ pin)
        )

    def _get_device_errors(self) -> int:
        result = self._sx1262_cmd(_OP_GET_DEVICE_ERRORS, 0x00, 0x00, 0x00)
        return (result[2] << 8) | result[3]

    def _wait_busy(self, timeout_s: float = 1.0) -> None:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if not self._gpio.get_value(self._pins.busy_pin):
                return
            time.sleep(0.001)
        raise TimeoutError("SX1262 busy timeout")

    def _sx1262_cmd(self, opcode: int, *args: int) -> list[int]:
        self._wait_busy()
        data = [opcode] + list(args)
        result = self._spi.xfer2(data)
        return result

    def _sx1262_reset(self) -> None:
        self._gpio.set_value(self._pins.rst_pin, False)
        time.sleep(0.002)
        self._gpio.set_value(self._pins.rst_pin, True)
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
        # GetIrqStatus (0x12): the opcode byte's own response slot is garbage;
        # result[1] is the chip Status byte, result[2]/result[3] are
        # IrqStatus[15:8]/[7:0] (SX126x datasheet command table; cross-checked
        # against RadioLib's SX126x::getIrqStatus()). The previous
        # `(result[1] << 8) | result[2]` read Status as the high byte and
        # never looked at the low byte at all — _IRQ_TX_DONE/_IRQ_RX_DONE
        # live in the low byte, so _wait_irq_flag could never see them set.
        # This was the root cause of "LoRa TX timeout" on real hardware
        # (confirmed 2026-12-05): the chip likely did complete TX, the driver
        # just never read the bit that said so.
        result = self._sx1262_cmd(_OP_GET_IRQ_STATUS, 0x00, 0x00, 0x00)
        return (result[2] << 8) | result[3]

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
            _log.warning("LoRa bring-up failed — reporting has_lora=False", exc_info=True)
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

        # Buffer status comes from GetRxBufferStatus (0x13), not ReadBuffer
        # (0x1E, used below to actually fetch the payload bytes) — the two
        # were conflated here, so this always asked the chip to read 3 bytes
        # starting at buffer offset 0 instead of asking "how long is the
        # packet and where does it start". Response layout after the opcode
        # byte: [junk, Status, PayloadLengthRx, RxStartBufferPointer] — same
        # off-by-one as _get_irq above.
        buf_status = self._sx1262_cmd(_OP_GET_RX_BUFFER_STATUS, 0x00, 0x00, 0x00)
        payload_len = buf_status[2] if len(buf_status) > 2 else 0
        buf_offset  = buf_status[3] if len(buf_status) > 3 else 0

        if payload_len == 0:
            return None

        # ReadBuffer's command phase is [opcode, offset, NOP] (3 bytes, all
        # discarded); data starts at index 3, not 2 — same off-by-one as
        # _get_irq/GetRxBufferStatus above (SX126x command convention:
        # NOP(s) sent after the command's own input params are the "read
        # phase", distinct from the command phase that precedes them).
        raw = self._sx1262_cmd(_OP_READ_BUFFER, buf_offset, *([0x00] * (payload_len + 1)))
        payload = bytes(raw[3:3 + payload_len])

        # GetPacketStatus (0x14): command phase is [opcode, NOP] (2 bytes,
        # discarded); data phase is RssiPkt, SnrPkt, SignalRssiPkt starting
        # at index 2 — same off-by-one as above.
        pkt_status = self._sx1262_cmd(_OP_GET_PKT_STATUS, *([0x00] * 4))
        rssi = -(pkt_status[2] >> 1) if len(pkt_status) > 2 else -100
        snr_raw = pkt_status[3] if len(pkt_status) > 3 else 0
        snr = (snr_raw if snr_raw < 128 else snr_raw - 256) / 4.0

        return {"payload": payload, "rssi": rssi, "snr": snr, "freq_error_hz": 0}

    def gps_read(self, timeout_s: float = 5.0) -> "dict | None":
        """Read NMEA sentences from ATGM336H until a valid GGA fix is found."""
        import serial
        if self._gps_pins is None:
            return None
        try:
            self._ensure_power()
        except Exception:
            pass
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
