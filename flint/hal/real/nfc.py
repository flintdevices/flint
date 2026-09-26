"""Real NFC HAL — ST25R3916 via SPI on the M5Stack Cap CC1101+NFC bus.

Routed through the SP1 Cap-Bus primitives (CapSpiResolver, CapPowerStrategy,
LinuxGpio) — shares the GPIO26+EXT5V power strategy with CC1101 (both chips
live on the same Cap). Bring-up, IC-identity probe, full chip initialize()
and the NFC-A (ISO14443A) discovery/anticollision/select sequence are ported
1:1 from the vendor St25r3916Driver
(`Cap-CC1101-NFC/src/nfc/st25r3916_driver.cpp`) and validated on real
CardputerZero hardware (SP3 Passo 1/2, 2026-09-25): identity=0x2A read, and
a physical NFC-A tag scanned end to end. See
docs/superpowers/specs/2026-09-25-cap-hal-rebase-design.md.

Only NFC-A (ISO14443A) is implemented — the only protocol validated against
a real tag. ISO14443B/ISO15693 support was removed (an unvalidated,
never-working placeholder that predated this port) rather than kept as dead
fallback code.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Callable

from flint.hal.cap_descriptor import CapSpiDescriptor
from flint.hal.ports import NfcPort
from flint.hal.real.cap_power import make_power_strategy
from flint.hal.real.cap_spi import CapSpiResolver
from flint.hal.real.ext5v import Ext5vPower
from flint.hal.real.linux_gpio import LinuxGpio

_log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# ST25R3916 SPI header bits / register addressing
# ---------------------------------------------------------------------------
_READ_REGISTER_OP = 0x40
_LOAD_FIFO_OP      = 0x80
_READ_FIFO_OP       = 0x9F

# Space-A (default) registers
_REG_IO_CONF1              = 0x00
_REG_IO_CONF2              = 0x01
_REG_OP_CONTROL            = 0x02
_REG_MODE_DEFINITION       = 0x03
_REG_BITRATE_DEFINITION    = 0x04
_REG_ISO14443A_SETTINGS    = 0x05
_REG_AUX_DEFINITION        = 0x0A
_REG_RX_CONF1              = 0x0B
_REG_RX_CONF2              = 0x0C
_REG_RX_CONF3              = 0x0D
_REG_RX_CONF4              = 0x0E
_REG_NO_RESPONSE_TIMER1    = 0x10  # 16-bit (0x10-0x11)
_REG_TIMER_EMV_CONTROL     = 0x12
_REG_NFC_FIELD_ON_GUARD    = 0x15  # space-B
_REG_MASK_MAIN_INTERRUPT   = 0x16  # 32-bit (0x16-0x19)
_REG_MAIN_INTERRUPT        = 0x1A  # 16-bit (0x1A-0x1B)
_REG_ERROR_WAKEUP_IRQ      = 0x1C
_REG_PASSIVE_TARGET_IRQ    = 0x1D
_REG_FIFO_STATUS1          = 0x1E  # 16-bit (0x1E-0x1F)
_REG_COLLISION_DISPLAY     = 0x20
_REG_TRANSMIT_BYTES1       = 0x22  # 16-bit (0x22-0x23)
_REG_AD_CONVERTER_OUTPUT   = 0x25
_REG_ANTENNA_TUNING1       = 0x26
_REG_ANTENNA_TUNING2       = 0x27
_REG_TX_DRIVER             = 0x28
_REG_PASSIVE_TARGET_MOD    = 0x29
_REG_NFCIP_PASSIVE_TARGET  = 0x0A  # note: vendor reuses AUX_DEFINITION addr via modifyRegister; kept distinct name for clarity
_REG_EXTERNAL_FIELD_ON     = 0x2A
_REG_EXTERNAL_FIELD_OFF    = 0x2B
_REG_AUXILIARY_DISPLAY     = 0x31
_REG_IC_IDENTITY           = 0x3F

# Space-B registers (accessed via _CMD_SPACE_B_ACCESS prefix byte)
_REG_B_EMD_SUPPRESSION      = 0x05
_REG_B_CORRELATOR_CONF1     = 0x0C
_REG_B_CORRELATOR_CONF2     = 0x0D
_REG_B_RESISTIVE_AM_MOD     = 0x2A
_REG_B_REGULATOR_DISPLAY    = 0x2C
_REG_B_OVERSHOOT1           = 0x30
_REG_B_OVERSHOOT2           = 0x31
_REG_B_UNDERSHOOT1          = 0x32
_REG_B_UNDERSHOOT2          = 0x33

# Direct commands
_CMD_SET_DEFAULT          = 0xC1
_CMD_STOP_ALL             = 0xC2
_CMD_TRANSMIT_WITH_CRC    = 0xC4
_CMD_TRANSMIT_WITHOUT_CRC = 0xC5
_CMD_TRANSMIT_WUPA        = 0xC7
_CMD_INITIAL_FIELD_ON     = 0xC8
_CMD_RESET_RX_GAIN        = 0xD5
_CMD_ADJUST_REGULATORS    = 0xD6
_CMD_CLEAR_FIFO           = 0xDB
_CMD_MEASURE_POWER_SUPPLY = 0xDF
_CMD_SPACE_B_ACCESS       = 0xFB
_CMD_TEST_ACCESS          = 0xFC

# OP_CONTROL bits
_OP_OSCILLATOR             = 0x80
_OP_RECEIVER                = 0x40
_OP_TRANSMITTER              = 0x08
_OP_WAKEUP                    = 0x04
_OP_FIELD_DETECTOR             = 0x03
_OP_FIELD_DETECTOR_CA           = 0x01

_AUX_NO_CRC_RECEIVE        = 0x80
_AUX_DISABLE_CORRELATOR    = 0x04
_AUX_DISPLAY_TX_ON         = 0x20
_AUX_DISPLAY_OSC_OK        = 0x10
_TIMER_NRT_EMV             = 0x02

# Interrupt bitmask (main<<16(16b) | error<<8(8b) | passive(8b), matches vendor's combined uint32)
_IRQ_OSCILLATOR      = 0x80000000
_IRQ_RX_START        = 0x20000000
_IRQ_RX_END          = 0x10000000
_IRQ_TX_END          = 0x08000000
_IRQ_COLLISION       = 0x04000000
_IRQ_NO_RESPONSE     = 0x00400000
_IRQ_FIELD_COLLISION = 0x00040000
_IRQ_FIELD_GUARD_DONE = 0x00020000
_IRQ_CRC_ERROR       = 0x00008000
_IRQ_PARITY_ERROR    = 0x00004000
_IRQ_HARD_ERROR      = 0x00003000
_IRQ_RX_ERRORS       = _IRQ_CRC_ERROR | _IRQ_PARITY_ERROR | _IRQ_HARD_ERROR

_IDENTITY_TYPE_MASK = 0xF8
_ST25R3916_IDENTITY_TYPE = 0x28

# NFC Forum Type 2 Tag (Ultralight/NTAG-compatible) READ + NDEF TLV parsing
_CMD_TYPE2_READ = 0x30
_CMD_TYPE2_GET_VERSION = 0x60   # NTAG21x / Ultralight EV1; older tags NAK it
_NDEF_CC_MAGIC = 0xE1
_NDEF_TLV_NULL = 0x00
_NDEF_TLV_TERMINATOR = 0xFE
_NDEF_TLV_MESSAGE = 0x03
_MAX_NDEF_SIZE = 2040

_POWER_SETTLE_S = 0.1   # confirmed on device: ~100ms between power-configured and SPI-open log lines
_SPI_SETTLE_S   = 0.05  # vendor St25r3916Driver::initialize() sleeps 50ms before probing identity
_PROBE_ATTEMPTS = 5
_PROBE_INTERVAL_S = 0.02

_MISO_PULL_WHEN_DESELECTED = True  # matches M5's Cap driver / confirmed IO_CONF2=0x3C on device
_MISO_PULL_WHEN_SELECTED = True


def _select_command(level: int) -> int:
    return 0x91 + level * 2  # SEL_CASCADE_LEVEL_{1,2,3} = 0x93/0x95/0x97


def _type_name_for_sak(sak: int) -> str:
    if sak == 0x00:
        return "NFC Forum Type 2 / Ultralight-compatible"
    if sak in (0x08, 0x28):
        return "MIFARE Classic 1K-compatible"
    if sak == 0x09:
        return "MIFARE Classic Mini-compatible"
    if sak in (0x18, 0x38):
        return "MIFARE Classic 4K-compatible"
    return "NFC-A / ISO-DEP (Type 4-compatible)" if (sak & 0x20) else "NFC-A tag"


def _no_response_timer_value(timeout_s: float, slow_step: bool) -> int:
    carrier_hz = 13_560_000
    step = 4096 if slow_step else 64
    ms = max(1, round(timeout_s * 1000))
    numerator = ms * carrier_hz
    denominator = step * 1000
    value = (numerator + denominator - 1) // denominator
    return max(1, min(value, 0xFFFF))


class RealNfcHAL(NfcPort):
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
        self._stored_interrupts: int = 0
        # Mirrors vendor _discovery_enabled: True while the NFC-A field is
        # configured and radiating, False after _stop_nfc_a().
        self._discovery_enabled: bool = False

    def _default_spi(self) -> Any:
        import spidev
        return spidev.SpiDev()

    # -- bring-up ------------------------------------------------------- #

    def _ensure_hw(self) -> None:
        if self._spi is not None:
            return

        if self._gpio is None:
            self._gpio = LinuxGpio()
        if self._ext5v is None:
            self._ext5v = Ext5vPower()

        power = make_power_strategy(self._pins.power_strategy, gpio=self._gpio, ext5v=self._ext5v)
        power.enable()
        self._gpio.request_input(self._pins.irq_pin, edge="rising")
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

        self._spi = spi
        try:
            time.sleep(_SPI_SETTLE_S)
            self._probe_identity()
            self._initialize_chip()
            self._configure_nfc_a()
            self._discovery_enabled = True
        except Exception:
            self._spi = None
            self._discovery_enabled = False
            raise

    def _probe_identity(self) -> int:
        identity = 0
        for _ in range(_PROBE_ATTEMPTS):
            identity = self._read_reg(_REG_IC_IDENTITY)
            if (identity & _IDENTITY_TYPE_MASK) == _ST25R3916_IDENTITY_TYPE:
                return identity
            time.sleep(_PROBE_INTERVAL_S)
        raise RuntimeError(f"ST25R3916 probe failed: unexpected identity 0x{identity:02X} (expected type bits 0x28)")

    def _initialize_chip(self) -> None:
        """Full chip bring-up: errata, IO config, field detector calibration.

        Ported from St25r3916Driver::initialize() (post-identity-probe half).
        """
        self._direct_command(_CMD_STOP_ALL)
        self._modify_reg(_REG_OP_CONTROL, 0, _OP_TRANSMITTER | _OP_RECEIVER)
        time.sleep(0.002)

        self._direct_command(_CMD_SET_DEFAULT)
        self._direct_command(_CMD_TEST_ACCESS, [0x04, 0x10])  # overheat-protection errata, required post-SetDefault

        miso_pulls = (0x08 if _MISO_PULL_WHEN_DESELECTED else 0) | (0x10 if _MISO_PULL_WHEN_SELECTED else 0)
        self._write_regs(_REG_IO_CONF1, [0x07, 0x24 | miso_pulls])
        self._write_reg(_REG_TX_DRIVER, 0xD0)

        self._write_reg_b(_REG_B_RESISTIVE_AM_MOD, 0x80)
        self._write_reg_b(_REG_B_RESISTIVE_AM_MOD, 0x00)
        self._write_reg(_REG_EXTERNAL_FIELD_ON, 0x13)
        self._write_reg(_REG_EXTERNAL_FIELD_OFF, 0x02)
        self._modify_reg(_REG_NFCIP_PASSIVE_TARGET, 0x50, 0xF0)
        self._write_reg(_REG_PASSIVE_TARGET_MOD, 0x5F)
        self._write_reg_b(_REG_B_EMD_SUPPRESSION, 0x40)
        self._write_reg(_REG_ANTENNA_TUNING1, 0x82)
        self._write_reg(_REG_ANTENNA_TUNING2, 0x82)
        self._direct_command(_CMD_CLEAR_FIFO)

        self._write_reg32(_REG_MASK_MAIN_INTERRUPT, 0xFFFFFFFF)
        self._clear_interrupts()
        self._enable_oscillator()
        self._write_reg32(_REG_MASK_MAIN_INTERRUPT, 0)

        self._direct_command(_CMD_MEASURE_POWER_SUPPLY)
        time.sleep(0.001)
        self._read_reg(_REG_AD_CONVERTER_OUTPUT)  # logged upstream on the vendor side only

        self._direct_command(_CMD_ADJUST_REGULATORS)
        time.sleep(0.005)
        self._read_reg_b(_REG_B_REGULATOR_DISPLAY)

    def _configure_nfc_a(self) -> None:
        self._direct_command(_CMD_STOP_ALL)
        self._modify_reg(_REG_OP_CONTROL, 0, _OP_WAKEUP)

        self._write_reg(_REG_MODE_DEFINITION, 0x08)
        self._write_reg(_REG_BITRATE_DEFINITION, 0x00)
        self._write_reg(_REG_ISO14443A_SETTINGS, 0x00)
        self._modify_reg(_REG_TIMER_EMV_CONTROL, 0, _TIMER_NRT_EMV)
        self._modify_reg(_REG_AUX_DEFINITION, 0, _AUX_DISABLE_CORRELATOR)
        self._write_reg_b(_REG_B_OVERSHOOT1, 0x40)
        self._write_reg_b(_REG_B_OVERSHOOT2, 0x03)
        self._write_reg_b(_REG_B_UNDERSHOOT1, 0x40)
        self._write_reg_b(_REG_B_UNDERSHOOT2, 0x03)
        self._write_reg_b(_REG_B_CORRELATOR_CONF1, 0x47)
        self._write_reg_b(_REG_B_CORRELATOR_CONF2, 0x00)
        self._write_reg(_REG_RX_CONF1, 0x08)
        self._write_reg(_REG_RX_CONF2, 0x2D)
        self._write_reg(_REG_RX_CONF3, 0xD8)
        self._write_reg(_REG_RX_CONF4, 0x22)
        self._direct_command(_CMD_RESET_RX_GAIN)
        self._write_reg32(_REG_MASK_MAIN_INTERRUPT, 0)
        self._clear_interrupts()
        self._enable_field()

    def _enable_oscillator(self) -> None:
        self._modify_reg(_REG_MASK_MAIN_INTERRUPT, 0, 0x80)
        self._clear_interrupts()
        self._modify_reg(_REG_OP_CONTROL, _OP_OSCILLATOR, 0)
        self._wait_for_interrupt(_IRQ_OSCILLATOR, 0.05)
        for _ in range(10):
            if self._read_reg(_REG_AUXILIARY_DISPLAY) & _AUX_DISPLAY_OSC_OK:
                return
            time.sleep(0.001)
        raise RuntimeError("ST25R3916 oscillator did not report stable within 60 ms")

    def _enable_field(self) -> None:
        self._direct_command(_CMD_STOP_ALL)
        self._modify_reg(_REG_OP_CONTROL, 0, _OP_TRANSMITTER | _OP_RECEIVER | _OP_WAKEUP | _OP_FIELD_DETECTOR)
        self._modify_reg(_REG_OP_CONTROL, _OP_FIELD_DETECTOR_CA, _OP_FIELD_DETECTOR)
        self._write_reg_b(_REG_NFC_FIELD_ON_GUARD, 33)  # 75us + 33*151us ~= 5.06ms
        self._clear_interrupts()
        self._direct_command(_CMD_INITIAL_FIELD_ON)

        flags = self._wait_for_interrupt(_IRQ_FIELD_GUARD_DONE | _IRQ_FIELD_COLLISION, 0.015)
        if flags & _IRQ_FIELD_COLLISION:
            raise RuntimeError("external RF field detected during collision avoidance")
        if not (flags & _IRQ_FIELD_GUARD_DONE):
            raise RuntimeError("NFC field-on guard timer did not complete")

        self._modify_reg(_REG_OP_CONTROL, _OP_RECEIVER, _OP_WAKEUP)
        operation = self._read_reg(_REG_OP_CONTROL)
        if not (operation & _OP_TRANSMITTER):
            raise RuntimeError("RF transmitter enable was not retained after field-on guard time")

    # -- low-level register / FIFO / interrupt I/O ---------------------- #

    def _xfer(self, data: list[int]) -> list[int]:
        return self._spi.xfer2(data)

    def _read_reg(self, reg: int) -> int:
        return self._read_regs(reg, 1)[0]

    def _read_regs(self, reg: int, size: int) -> list[int]:
        rx = self._xfer([_READ_REGISTER_OP | (reg & 0x3F)] + [0x00] * size)
        return rx[1:1 + size]

    def _write_reg(self, reg: int, value: int) -> None:
        self._write_regs(reg, [value])

    def _write_regs(self, reg: int, values: list[int]) -> None:
        self._xfer([reg & 0x3F] + list(values))

    def _write_reg16(self, reg: int, value: int) -> None:
        self._write_regs(reg, [(value >> 8) & 0xFF, value & 0xFF])

    def _write_reg32(self, reg: int, value: int) -> None:
        self._write_regs(reg, [(value >> 24) & 0xFF, (value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF])

    def _read_reg16(self, reg: int) -> int:
        b = self._read_regs(reg, 2)
        return (b[0] << 8) | b[1]

    def _read_reg_b(self, reg: int) -> int:
        rx = self._xfer([_CMD_SPACE_B_ACCESS, _READ_REGISTER_OP | (reg & 0x3F), 0x00])
        return rx[2]

    def _write_reg_b(self, reg: int, value: int) -> None:
        self._xfer([_CMD_SPACE_B_ACCESS, reg & 0x3F, value])

    def _modify_reg(self, reg: int, set_mask: int, clear_mask: int) -> None:
        current = self._read_reg(reg)
        updated = (current & ~clear_mask) | set_mask
        if updated != current:
            self._write_reg(reg, updated)

    def _direct_command(self, cmd: int, data: "list[int] | None" = None) -> None:
        self._xfer([cmd] + (list(data) if data else []))

    def _fifo_size(self) -> int:
        status = self._read_reg16(_REG_FIFO_STATUS1)
        return (status >> 8) | ((status & 0x00C0) << 2)

    def _write_fifo(self, values: list[int]) -> None:
        self._xfer([_LOAD_FIFO_OP] + list(values))

    def _read_fifo_bytes(self, capacity: int) -> list[int]:
        available = self._fifo_size()
        if available == 0:
            return []
        n = min(available, capacity)
        rx = self._xfer([_READ_FIFO_OP] + [0x00] * n)
        return rx[1:1 + n]

    def _set_transmit_length(self, num_bytes: int, trailing_bits: int = 0) -> None:
        self._write_reg16(_REG_TRANSMIT_BYTES1, (num_bytes << 3) | trailing_bits)

    def _irq_asserted(self) -> bool:
        return self._gpio.get_value(self._pins.irq_pin)

    def _read_interrupts(self) -> int:
        error = self._read_reg(_REG_ERROR_WAKEUP_IRQ)
        main_and_timer = self._read_reg16(_REG_MAIN_INTERRUPT)
        passive = self._read_reg(_REG_PASSIVE_TARGET_IRQ)
        return (main_and_timer << 16) | (error << 8) | passive

    def _clear_interrupts(self) -> None:
        self._stored_interrupts = 0
        for _ in range(4):
            self._read_interrupts()
            if not self._irq_asserted():
                break

    def _wait_for_interrupt(self, flags: int, timeout_s: float) -> int:
        deadline = time.monotonic() + max(timeout_s, 0.0)
        while True:
            if self._irq_asserted():
                for _ in range(4):
                    self._stored_interrupts |= self._read_interrupts()
                    if not self._irq_asserted():
                        break

            matched = self._stored_interrupts & flags
            if matched:
                self._stored_interrupts &= ~matched
                return matched

            now = time.monotonic()
            if now >= deadline:
                return 0
            remaining = deadline - now
            slice_s = max(min(remaining, 0.002), 0.001)
            if self._gpio.wait_edge(self._pins.irq_pin, slice_s):
                self._stored_interrupts |= self._read_interrupts()
            else:
                self._stored_interrupts |= self._read_interrupts()

    # -- NFC-A discovery / anticollision / select ------------------------ #

    def _prepare_transceive(self) -> None:
        self._direct_command(_CMD_STOP_ALL)
        self._direct_command(_CMD_RESET_RX_GAIN)

    def _set_no_response_timeout(self, timeout_s: float) -> None:
        slow_step = (self._read_reg(_REG_TIMER_EMV_CONTROL) & 0x01) != 0
        self._write_reg16(_REG_NO_RESPONSE_TIMER1, _no_response_timer_value(timeout_s, slow_step))

    def _request_wakeup(self) -> "list[int] | None":
        """Sends WUPA and reads ATQA. Returns the 2-byte ATQA, or None if no tag answered."""
        self._prepare_transceive()
        self._set_no_response_timeout(0.004)
        self._write_reg(_REG_ISO14443A_SETTINGS, 0x00)
        self._modify_reg(_REG_AUX_DEFINITION, _AUX_NO_CRC_RECEIVE, 0)
        self._clear_interrupts()
        self._direct_command(_CMD_CLEAR_FIFO)
        self._set_transmit_length(0)
        self._direct_command(_CMD_TRANSMIT_WUPA)

        flags = self._wait_for_interrupt(_IRQ_RX_END | _IRQ_COLLISION | _IRQ_NO_RESPONSE | _IRQ_RX_ERRORS, 0.006)
        if (flags & _IRQ_RX_ERRORS) or not (flags & (_IRQ_RX_END | _IRQ_COLLISION)):
            return None

        for _ in range(3):
            if self._fifo_size() >= 2:
                break
            time.sleep(0.001)
        atqa = self._read_fifo_bytes(2)
        return atqa if len(atqa) == 2 else None

    def _anticollision_level(self, level: int) -> "list[int] | None":
        """Cascade-level anticollision with bit-level collision resolution.

        Returns the 5-byte response (4 UID/cascade bytes + BCC), or None on failure.
        """
        self._set_no_response_timeout(0.008)
        self._write_reg(_REG_ISO14443A_SETTINGS, 0x01)
        self._modify_reg(_REG_AUX_DEFINITION, 0, _AUX_NO_CRC_RECEIVE)

        frame = [_select_command(level), 0x20, 0, 0, 0, 0, 0]
        sent_bytes = 2
        sent_bits = 0
        response = [0, 0, 0, 0, 0]
        response_offset = 0
        collision_byte = 1

        for _attempt in range(32):
            self._prepare_transceive()
            self._clear_interrupts()
            self._direct_command(_CMD_CLEAR_FIFO)
            frame_len = sent_bytes + (1 if sent_bits else 0)
            self._write_fifo(frame[:frame_len])
            self._set_transmit_length(sent_bytes, sent_bits)
            self._direct_command(_CMD_TRANSMIT_WITHOUT_CRC)

            flags = self._wait_for_interrupt(_IRQ_RX_END | _IRQ_COLLISION | _IRQ_NO_RESPONSE | _IRQ_RX_ERRORS, 0.01)
            collision = bool(flags & _IRQ_COLLISION)
            if not collision and not (flags & _IRQ_RX_END):
                return None

            if response_offset >= len(response):
                return None
            chunk = self._read_fifo_bytes(len(response) - response_offset)
            actual = len(chunk)
            if actual == 0:
                return None
            response[response_offset:response_offset + actual] = chunk

            if not collision:
                return response

            collision_display = self._read_reg(_REG_COLLISION_DISPLAY)
            collision_bytes = (collision_display >> 4) & 0x0F
            collision_bits = (collision_display >> 1) & 0x07
            if response_offset + actual > len(response) or collision_bytes < 2 or collision_bytes > 6:
                return None

            collision_byte = response[response_offset + actual - 1]
            collision_byte = collision_byte | (1 << collision_bits)
            sent_bytes = collision_bytes + (1 if collision_bits == 7 else 0)
            sent_bits = (collision_bits + 1) & 0x07
            if sent_bytes >= len(frame):
                return None
            frame[1] = (sent_bytes << 4) | sent_bits
            frame[2 + response_offset:2 + response_offset + actual] = response[response_offset:response_offset + actual]
            frame[sent_bytes] = collision_byte
            response_offset = actual - 1

            if sent_bits:
                response[response_offset] = (response[response_offset] >> sent_bits) << sent_bits
                response[response_offset] = response[response_offset] | collision_byte

        return None

    def _transceive_with_crc(self, frame: list[int], expected_len: int, timeout_s: float = 0.008) -> "list[int] | None":
        """Sends `frame` (CRC appended by the chip) and reads back exactly
        `expected_len` bytes, or None on timeout/error/short response."""
        self._prepare_transceive()
        self._set_no_response_timeout(timeout_s)
        self._write_reg(_REG_ISO14443A_SETTINGS, 0x00)
        self._modify_reg(_REG_AUX_DEFINITION, 0, _AUX_NO_CRC_RECEIVE)
        self._clear_interrupts()
        self._direct_command(_CMD_CLEAR_FIFO)
        self._write_fifo(frame)
        self._set_transmit_length(len(frame))
        self._direct_command(_CMD_TRANSMIT_WITH_CRC)

        flags = self._wait_for_interrupt(_IRQ_RX_END | _IRQ_NO_RESPONSE | _IRQ_RX_ERRORS, timeout_s + 0.002)
        if (flags & (_IRQ_NO_RESPONSE | _IRQ_RX_ERRORS)) or not (flags & _IRQ_RX_END):
            return None

        for _ in range(3):
            if self._fifo_size() >= expected_len:
                break
            time.sleep(0.001)
        response = self._read_fifo_bytes(expected_len)
        return response if len(response) == expected_len else None

    def _select_level(self, level: int, anticollision: list[int]) -> "int | None":
        """Sends SELECT for the given cascade level. Returns SAK, or None on failure."""
        frame = [_select_command(level), 0x70] + list(anticollision)
        response = self._transceive_with_crc(frame, 3, timeout_s=0.008)
        return response[0] if response is not None else None

    def _read_type2_block(self, page: int) -> "list[int] | None":
        """Type 2 READ command: returns 16 bytes (4 pages) starting at `page`."""
        return self._transceive_with_crc([_CMD_TYPE2_READ, page], 16, timeout_s=0.012)

    def _read_type2_version(self) -> "bytes | None":
        """Type 2 GET_VERSION (NXP NTAG21x / MIFARE Ultralight EV1): 8 bytes
        identifying the exact chip and its memory size. None if the tag does not
        answer (older Ultralight/NTAG203 NAK it) or the reply is not a version
        frame (its first byte is always 0x00).

        Not in the vendor driver; validated against a physical tag on device.
        """
        response = self._transceive_with_crc([_CMD_TYPE2_GET_VERSION], 8, timeout_s=0.012)
        if response is None or response[0] != 0x00:
            return None
        return bytes(response)

    def _read_type2_ndef(self) -> "dict | None":
        """Reads and parses the NDEF TLV structure of a Type 2 tag, per the
        NFC Forum Type 2 Tag spec. Ported from vendor readType2Ndef().

        Returns None if the tag has no valid Capability Container (i.e. is
        not NDEF-formatted at all); otherwise a dict with "supported"
        (always True once returned), "readable", "capacity", and "message"
        (raw NDEF message bytes, or None if absent/unreachable).
        """
        block0 = self._read_type2_block(0)
        if block0 is None:
            return None
        cc = block0[12:16]
        capacity = cc[2] * 8
        if cc[0] != _NDEF_CC_MAGIC or (cc[1] >> 4) < 1 or capacity == 0 or capacity > _MAX_NDEF_SIZE:
            return None

        readable = (cc[3] >> 4) == 0
        result: dict = {"supported": True, "readable": readable, "capacity": capacity, "message": None}
        if not readable:
            return result

        memory: list[int] = []

        def ensure_bytes(required: int) -> bool:
            if required > capacity:
                return False
            while len(memory) < required:
                page_index = 4 + len(memory) // 4
                if page_index > 0xFF:
                    return False
                block = self._read_type2_block(page_index)
                if block is None:
                    return False
                append = min(len(block), capacity - len(memory))
                memory.extend(block[:append])
            return True

        if not ensure_bytes(min(16, capacity)):
            return result

        offset = 0
        while offset < capacity:
            if not ensure_bytes(offset + 1):
                return result
            tlv_type = memory[offset]
            offset += 1
            if tlv_type == _NDEF_TLV_NULL:
                continue
            if tlv_type == _NDEF_TLV_TERMINATOR:
                return result
            if not ensure_bytes(offset + 1):
                return result
            length = memory[offset]
            offset += 1
            if length == 0xFF:
                if not ensure_bytes(offset + 2):
                    return result
                length = (memory[offset] << 8) | memory[offset + 1]
                offset += 2
            if length > capacity - offset or not ensure_bytes(offset + length):
                return result
            if tlv_type == _NDEF_TLV_MESSAGE:
                result["message"] = bytes(memory[offset:offset + length])
                return result
            offset += length
        return result

    def _halt_selected_tag(self) -> bool:
        halt = [0x50, 0x00]
        self._prepare_transceive()
        self._write_reg(_REG_ISO14443A_SETTINGS, 0x00)
        self._modify_reg(_REG_AUX_DEFINITION, 0, _AUX_NO_CRC_RECEIVE)
        self._clear_interrupts()
        self._direct_command(_CMD_CLEAR_FIFO)
        self._write_fifo(halt)
        self._set_transmit_length(len(halt))
        self._direct_command(_CMD_TRANSMIT_WITH_CRC)
        flags = self._wait_for_interrupt(_IRQ_TX_END, 0.003)
        time.sleep(0.001)
        return bool(flags & _IRQ_TX_END)

    def _poll_nfc_a(self) -> "dict | None":
        """One full WUPA + cascade-level anticollision/select pass.

        Returns a tag dict ({"uid","type","atqa","sak"}) or None if no tag
        answered / the exchange failed at any step.
        """
        atqa = self._request_wakeup()
        if atqa is None:
            return None

        uid_bytes: list[int] = []
        sak = 0
        for level in (1, 2, 3):
            anticollision = self._anticollision_level(level)
            if anticollision is None:
                return None

            bcc = 0
            for b in anticollision:
                bcc ^= b
            if bcc != 0:
                return None

            cascade_tag = anticollision[0] == 0x88
            uid_chunk = anticollision[1 if cascade_tag else 0:4]
            uid_bytes.extend(uid_chunk)

            level_sak = self._select_level(level, anticollision)
            if level_sak is None:
                return None
            sak = level_sak

            more_levels = bool(sak & 0x04)
            if cascade_tag != more_levels:
                return None
            if not more_levels:
                break

        # SAK bit 0x00 (exactly) = Type 2 / Ultralight-compatible; NDEF read
        # is only meaningful for that family. Done while still selected,
        # before HALT, matching vendor pollNfcA()'s ordering.
        ndef = self._read_type2_ndef() if sak == 0x00 else None
        # GET_VERSION goes after the NDEF read: a tag that does not support it
        # NAKs and may leave the active state, which would lose a later READ.
        version = self._read_type2_version() if sak == 0x00 else None

        self._halt_selected_tag()

        uid = ":".join(f"{b:02X}" for b in uid_bytes)
        atqa_str = ":".join(f"{b:02X}" for b in atqa)
        tag = {"uid": uid, "type": "NFC-A", "atqa": atqa_str, "sak": sak}
        if ndef is not None:
            tag["ndef"] = ndef
        if version is not None:
            tag["version"] = version
        return tag

    # -- NfcPort ---------------------------------------------------------- #

    def capabilities(self) -> dict:
        try:
            self._ensure_hw()
            return {"has_nfc": True, "protocols": ["NFC-A"]}
        except Exception as exc:
            _log.warning("NFC hardware unavailable: %s", exc)
            return {"has_nfc": False, "protocols": [], "error": str(exc) or type(exc).__name__}

    def _stop_nfc_a(self) -> None:
        """Vendor stopNfcA(): STOP_ALL + clear TX/RX in OP_CONTROL.

        GPIO26/EXT5V stay powered continuously across scans (shared bus,
        retained by design — see Cc1101NfcPower), and the chip is never
        power-cycled between scan() calls, so the field must be explicitly
        disabled here or it stays radiating indefinitely after a found tag.
        """
        self._direct_command(_CMD_STOP_ALL)
        self._modify_reg(_REG_OP_CONTROL, 0, _OP_TRANSMITTER | _OP_RECEIVER)
        self._discovery_enabled = False

    def _start_nfc_a(self) -> None:
        """Vendor startNfcA(): re-run configureNfcA() (which re-enables the
        field) if discovery was stopped. _ensure_hw() only configures the chip
        once, so every scan after the first would otherwise poll with the
        transmitter off."""
        if self._discovery_enabled:
            return
        self._configure_nfc_a()
        self._discovery_enabled = True

    def scan(self, timeout_s: float = 3.0) -> list[dict]:
        self._ensure_hw()

        try:
            self._start_nfc_a()
            deadline = time.monotonic() + timeout_s
            while time.monotonic() < deadline:
                tag = self._poll_nfc_a()
                if tag is not None:
                    return [tag]
                time.sleep(0.05)
            return []
        finally:
            self._stop_nfc_a()
