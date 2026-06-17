# ADR-0007: Cap-Bus GPIO pinmap confirmed from module silkscreen

**Status:** Accepted  
**Date:** 2026-06-17  
**Category:** Architecture / Hardware

## Context

The CardputerZero's M5Stack Cap expansion modules (Cap-CC1101 and Cap-LoRa-1262) were previously missing confirmed GPIO pin assignments in `flint/hal/boards/cardputer.py`. The backlog (discovered 2026-06-05) documented the SPI bus and control GPIO numbers as blocked pending hardware schematic access.

The Cap-Bus SPI signals (SCK, MOSI, MISO) and individual module control GPIOs (NSS/CS, RST, IRQ, BUSY, GDO0, RF_SW) were incorrectly derived from the CardputerZero's external EXT 2.54-14P connector, which exposes different GPIO numbers than the Cap-Bus internal connector.

## Decision

Adopt the GPIO pin assignments confirmed from physical module silkscreen markings of both Cap modules:

### Shared Cap-Bus SPI

| Signal | CM GPIO |
|--------|---------|
| SCK    | GPIO40  |
| MOSI   | GPIO14  |
| MISO   | GPIO39  |

> These differ from SPI0 (GPIO11/10/9). The Linux `spi_bus`/`spi_dev` device node numbers require the Cap module DTS overlay, which is not yet available. `spi_bus=0` is a placeholder.

### Cap-CC1101 + NFC (ST25R3916)

| Signal | CM GPIO | Notes |
|--------|---------|-------|
| CC1101_CS (NSS) | GPIO5 | |
| CC1101_GDO0 | GPIO4 | Interrupt / carrier sense |
| CC1101_RF_SW0 | GPIO3 | Band select |
| CC1101_RF_SW1 / GDO2 | GPIO6 | Second band switch |
| NFC_CS (ST25R3916) | GPIO8 | Co-located on same module |
| NFC_IRQ | GPIO9 | |

### Cap-LoRa-1262 (SX1262 + ATGM336H GPS)

| Signal | CM GPIO | Notes |
|--------|---------|-------|
| SX1262 NSS | GPIO5 | |
| SX1262 RST | GPIO3 | |
| SX1262 DIO1 / IRQ | GPIO4 | |
| SX1262 BUSY | GPIO6 | |
| GPS TX → CM RX | GPIO15 | ATGM336H UART transmit |
| GPS RX ← CM TX | GPIO13 | ATGM336H UART receive |
| PI4IOE SDA | GPIO8 | I²C antenna switch expander; addr=0x43 |
| PI4IOE SCL | GPIO9 | I²C bus TBD from Cap DTS overlay |

## Consequences

- `flint/hal/boards/cardputer.py` updated with confirmed pin numbers.
- `spi_bus` fields remain `0` (placeholder) until the Cap module DTS overlay is available and tested on hardware.
- `i2c_bus` for PI4IOE remains `None` until the I²C bus number for GPIO8/GPIO9 is confirmed.
- `docs/cardputer/hardware-cardputerzero.md` updated to reflect Cap-Bus SPI distinction from SPI0.
- Tests in `tests/test_board_profile.py` verify the confirmed pin numbers.

## Open items

1. Identify which Linux `/dev/spidev` node maps to GPIO40/GPIO14/GPIO39 (requires Cap overlay DTS or `ls /dev/spidev*` on hardware).
2. Determine the I²C bus number for GPIO8/GPIO9 used by the PI4IOE antenna switch.
3. Verify GPS UART device node: GPIO15 = UART RX → likely `/dev/ttyAMA0` or `/dev/serial0` (not `/dev/ttyS1` currently in profile — requires hardware confirmation).
