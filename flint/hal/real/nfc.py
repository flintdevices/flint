"""Real NFC HAL — ST25R3916 via SPI on M5Stack Cap-CC1101.

Pinmap (Cardputer-Adv → Cap ST25R3916):
  NFC_CS   → G6   (SPI bus 1, dev 1)
  NFC_IRQ  → G4
  SPI_SCLK → G40
  SPI_MOSI → G14
  SPI_MISO → G39
"""
from __future__ import annotations

import time
from typing import Any

from flint.hal.ports import NfcPort

# ST25R3916 register addresses
_REG_IC_IDENTITY  = 0x00  # expected 0xC0 for ST25R3916
_REG_OP_CTRL_A    = 0x02  # operation control A (RF field on)
_REG_OP_CTRL_B    = 0x03  # operation control B
_REG_MODE_DEF     = 0x05  # mode definition (ISO standard select)
_REG_FIFO_STATUS  = 0x26

# ST25R3916 direct commands
_CMD_SET_DEFAULT  = 0xC1  # set to default state
_CMD_REQA         = 0xC4  # ISO14443A REQA
_CMD_REQB         = 0xC5  # ISO14443B REQB
_CMD_ISO15693_INV = 0xC7  # ISO15693 Inventory

_ST25_CHIP_ID = 0xC0


class RealNfcHAL(NfcPort):
    def __init__(self, pins) -> None:
        self._pins    = pins
        self._spi: Any = None
        self._gpio_ready = False

    def _ensure_hw(self) -> None:
        if self._spi is not None:
            return
        import spidev
        import RPi.GPIO as GPIO

        GPIO.setmode(GPIO.BCM)
        GPIO.setup(self._pins.irq_pin, GPIO.IN)
        self._gpio_ready = True

        spi = spidev.SpiDev()
        spi.open(self._pins.spi_bus, self._pins.spi_dev)
        spi.max_speed_hz = 4_000_000
        spi.mode = 1
        self._spi = spi

        self._st25_send_command(_CMD_SET_DEFAULT)
        time.sleep(0.005)

    def _st25_write_reg(self, addr: int, value: int) -> None:
        self._spi.xfer2([addr & 0x3F, value])

    def _st25_read_reg(self, addr: int) -> int:
        result = self._spi.xfer2([0x40 | addr, 0x00])
        return result[1]

    def _st25_send_command(self, cmd: int) -> None:
        self._spi.xfer2([0x80 | cmd])

    def _field_on(self) -> None:
        self._st25_write_reg(_REG_OP_CTRL_A, 0x08)  # TX on, RF field enabled
        time.sleep(0.005)

    def _field_off(self) -> None:
        self._st25_write_reg(_REG_OP_CTRL_A, 0x00)

    def _wait_irq(self, timeout_s: float = 0.1) -> bool:
        import RPi.GPIO as GPIO
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if GPIO.input(self._pins.irq_pin):
                return True
            time.sleep(0.001)
        return False

    def _read_fifo(self, length: int) -> list[int]:
        return self._spi.xfer2([0xBF] + [0x00] * length)[1:]

    def _scan_iso14443a(self) -> list[dict]:
        self._st25_write_reg(_REG_MODE_DEF, 0x00)  # ISO14443A mode
        self._st25_send_command(_CMD_REQA)
        if not self._wait_irq(0.05):
            return []

        atqa_bytes = self._read_fifo(2)
        if len(atqa_bytes) < 2:
            return []
        atqa = ":".join(f"{b:02X}" for b in atqa_bytes)

        # Simplified anticollision: read UID from FIFO after select
        uid_bytes = self._read_fifo(4)
        uid = ":".join(f"{b:02X}" for b in uid_bytes)

        fifo_status = self._st25_read_reg(_REG_FIFO_STATUS)
        sak = fifo_status & 0xFF

        return [{"uid": uid, "type": "NFC-A", "atqa": atqa, "sak": sak}]

    def _scan_iso14443b(self) -> list[dict]:
        self._st25_write_reg(_REG_MODE_DEF, 0x01)  # ISO14443B mode
        self._st25_send_command(_CMD_REQB)
        if not self._wait_irq(0.05):
            return []

        uid_bytes = self._read_fifo(4)
        if len(uid_bytes) < 4:
            return []
        uid = ":".join(f"{b:02X}" for b in uid_bytes)
        return [{"uid": uid, "type": "NFC-B", "atqa": None, "sak": None}]

    def _scan_iso15693(self) -> list[dict]:
        self._st25_write_reg(_REG_MODE_DEF, 0x02)  # ISO15693 mode
        self._st25_send_command(_CMD_ISO15693_INV)
        if not self._wait_irq(0.1):
            return []

        uid_bytes = self._read_fifo(8)
        if len(uid_bytes) < 8:
            return []
        # UID is transmitted LSB first per ISO15693
        uid = ":".join(f"{b:02X}" for b in reversed(uid_bytes))
        return [{"uid": uid, "type": "NFC-V", "atqa": None, "sak": None}]

    def capabilities(self) -> dict:
        try:
            self._ensure_hw()
            chip_id = self._st25_read_reg(_REG_IC_IDENTITY)
            if (chip_id & 0xF8) == (_ST25_CHIP_ID & 0xF8):
                return {"has_nfc": True, "protocols": ["NFC-A", "NFC-B", "NFC-F", "NFC-V"]}
            return {"has_nfc": False, "protocols": []}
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
