"""Real NFC HAL — ST25R3916 via SPI on the M5Stack Cap CC1101+NFC bus.

Routed through the SP1 Cap-Bus primitives (CapSpiResolver, CapPowerStrategy,
LinuxGpio) — shares the GPIO26+EXT5V power strategy with CC1101 (both chips
live on the same Cap). The bring-up + IC-identity probe is ported from the
vendor St25r3916Driver (`Cap-CC1101-NFC/src/nfc/st25r3916_driver.cpp`) and
validated on real CardputerZero hardware (SP3 Passo 1, 2026-09-25):
identity=0x2A (type=0x05, revision=2) read via this exact sequence. See
docs/superpowers/specs/2026-09-25-cap-hal-rebase-design.md.
"""
from __future__ import annotations

import time
from typing import Any, Callable

from flint.hal.cap_descriptor import CapSpiDescriptor
from flint.hal.ports import NfcPort
from flint.hal.real.cap_power import make_power_strategy
from flint.hal.real.cap_spi import CapSpiResolver
from flint.hal.real.ext5v import Ext5vPower
from flint.hal.real.linux_gpio import LinuxGpio

# ST25R3916 SPI header bits
_READ_REGISTER_OP = 0x40

# ST25R3916 registers
_REG_IC_IDENTITY = 0x3F
_REG_OP_CTRL_A   = 0x02  # operation control A (RF field on)
_REG_MODE_DEF    = 0x05  # mode definition (ISO standard select)
_REG_FIFO_STATUS = 0x26

# ST25R3916 direct commands — sent as raw bytes (datasheet: direct-command
# opcodes already occupy the 0xC0-0xFF space, distinct from register access).
_CMD_SET_DEFAULT  = 0xC1
_CMD_REQA         = 0xC4
_CMD_REQB         = 0xC5
_CMD_ISO15693_INV = 0xC7

_IDENTITY_TYPE_MASK = 0xF8
_ST25R3916_IDENTITY_TYPE = 0x28

_POWER_SETTLE_S = 0.1   # confirmed on device: ~100ms between power-configured and SPI-open log lines
_SPI_SETTLE_S   = 0.05  # vendor St25r3916Driver::initialize() sleeps 50ms before probing identity
_PROBE_ATTEMPTS = 5
_PROBE_INTERVAL_S = 0.02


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
            self._send_command(_CMD_SET_DEFAULT)  # matches vendor order: SetDefault only after identity confirmed
        except Exception:
            self._spi = None
            raise

    def _xfer(self, data: list[int]) -> list[int]:
        return self._spi.xfer2(data)

    def _read_reg(self, reg: int) -> int:
        return self._xfer([_READ_REGISTER_OP | (reg & 0x3F), 0x00])[1]

    def _write_reg(self, reg: int, value: int) -> None:
        self._xfer([reg & 0x3F, value])

    def _send_command(self, cmd: int) -> None:
        self._xfer([cmd])

    def _probe_identity(self) -> int:
        identity = 0
        for _ in range(_PROBE_ATTEMPTS):
            identity = self._read_reg(_REG_IC_IDENTITY)
            if (identity & _IDENTITY_TYPE_MASK) == _ST25R3916_IDENTITY_TYPE:
                return identity
            time.sleep(_PROBE_INTERVAL_S)
        raise RuntimeError(f"ST25R3916 probe failed: unexpected identity 0x{identity:02X} (expected type bits 0x28)")

    def _field_on(self) -> None:
        self._write_reg(_REG_OP_CTRL_A, 0x08)  # TX on, RF field enabled
        time.sleep(0.005)

    def _field_off(self) -> None:
        self._write_reg(_REG_OP_CTRL_A, 0x00)

    def _wait_irq(self, timeout_s: float = 0.1) -> bool:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._gpio.get_value(self._pins.irq_pin):
                return True
            time.sleep(0.001)
        return False

    def _read_fifo(self, length: int) -> list[int]:
        return self._xfer([0xBF] + [0x00] * length)[1:]

    def _scan_iso14443a(self) -> list[dict]:
        self._write_reg(_REG_MODE_DEF, 0x00)  # ISO14443A mode
        self._send_command(_CMD_REQA)
        if not self._wait_irq(0.05):
            return []

        atqa_bytes = self._read_fifo(2)
        if len(atqa_bytes) < 2:
            return []
        atqa = ":".join(f"{b:02X}" for b in atqa_bytes)

        uid_bytes = self._read_fifo(4)
        uid = ":".join(f"{b:02X}" for b in uid_bytes)

        fifo_status = self._read_reg(_REG_FIFO_STATUS)
        sak = fifo_status & 0xFF

        return [{"uid": uid, "type": "NFC-A", "atqa": atqa, "sak": sak}]

    def _scan_iso14443b(self) -> list[dict]:
        self._write_reg(_REG_MODE_DEF, 0x01)  # ISO14443B mode
        self._send_command(_CMD_REQB)
        if not self._wait_irq(0.05):
            return []

        uid_bytes = self._read_fifo(4)
        if len(uid_bytes) < 4:
            return []
        uid = ":".join(f"{b:02X}" for b in uid_bytes)
        return [{"uid": uid, "type": "NFC-B", "atqa": None, "sak": None}]

    def _scan_iso15693(self) -> list[dict]:
        self._write_reg(_REG_MODE_DEF, 0x02)  # ISO15693 mode
        self._send_command(_CMD_ISO15693_INV)
        if not self._wait_irq(0.1):
            return []

        uid_bytes = self._read_fifo(8)
        if len(uid_bytes) < 8:
            return []
        uid = ":".join(f"{b:02X}" for b in reversed(uid_bytes))  # transmitted LSB first
        return [{"uid": uid, "type": "NFC-V", "atqa": None, "sak": None}]

    def capabilities(self) -> dict:
        try:
            self._ensure_hw()
            return {"has_nfc": True, "protocols": ["NFC-A", "NFC-B", "NFC-F", "NFC-V"]}
        except Exception:
            return {"has_nfc": False, "protocols": []}

    def scan(self, timeout_s: float = 3.0) -> list[dict]:
        self._ensure_hw()
        self._field_on()
        tags: list[dict] = []
        try:
            tags.extend(self._scan_iso14443a())
            tags.extend(self._scan_iso14443b())
            tags.extend(self._scan_iso15693())
        finally:
            self._field_off()
        return tags
