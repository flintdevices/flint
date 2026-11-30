# ADR-0027

Title: ST25R3916 custom-parity frames use no_tx_par/no_rx_par, not antcl or Transparent mode
Status: Accepted
Category: Architecture
Tags: [architecture, hardware, nfc, cap-bus, st25r3916, mifare-classic, crypto1]
Keywords: ST25R3916, ISO14443A_SETTINGS, no_tx_par, no_rx_par, antcl, Transparent mode, MIFARE Classic, Crypto1, custom parity, DS12484
Summary: MIFARE Classic's keystream-encrypted parity bits must go through the FIFO via the ISO14443A_SETTINGS register's no_tx_par (0x80) / no_rx_par (0x40) bits, confirmed end to end on real hardware. The antcl bit (0x01) used for anticollision does not reach an already-selected tag; the chip's "Transparent mode" is rejected as impractical for this driver.
Related: ADR-0007, ADR-0019
Date: 2026-11-30

---

## Context

Issue #224 (MIFARE Classic sector read, key dictionary, dictionary attack) needed `RealNfcHAL` to send MIFARE Classic's authentication response ({NR, AR}) and every post-auth block command to an already-selected tag. These frames carry **keystream-encrypted parity bits** — a parity bit per byte computed from the Crypto1 cipher state, not the chip's automatic odd parity — so the ST25R3916 must be told not to generate or check parity itself and instead take/give it bit-for-bit through the FIFO.

The only register path this driver already used for raw, non-CRC'd bit transmission was `ISO14443A_SETTINGS` (register 0x05, Space A) bit 0, `antcl`, used by `_anticollision_level()` and proven on real hardware for ISO14443-3 anticollision. The first implementation reused `antcl` (`ISO14443A_SETTINGS = 0x01`) for the MIFARE Classic exchange too, reasoning that it was simply "the chip's raw-bit mode."

Tested against a real Cap CC1101+NFC + a MIFARE Classic 1K card (UID `47:19:44:3E`, SAK `0x08`), this got `_IRQ_NO_RESPONSE` every single time — including for a plain 2-byte frame in the exact byte/bit shape anticollision's own first SELECT attempt sends successfully, ruling out frame length and parity-interleaving as the cause. The ST25R3916 datasheet (DS12484 Rev 8, §4.5.6, Table 27) and an ST support engineer (ST community forum, answering a separate "emulate a MIFARE 1K card" question) both confirm why: `antcl` only applies to the pre-SELECT anticollision exchange. Custom/host-defined parity to or from an **already-selected** tag is a different, documented pair of bits on the same register:

- **bit 7, `no_tx_par`** — the chip generates no TX parity; the host supplies its own per-byte parity bit as the 9th bit of the FIFO bitstream; TX must use the `Transmit Without CRC` direct command.
- **bit 6, `no_rx_par`** — the raw received bitstream (data **and** the tag's own parity bits) lands straight in the FIFO, with no parity or CRC detection; documented as 106 kbit/s only, which is MIFARE Classic's rate.

ST's own staff also describe a separate "Transparent mode" that bypasses the FIFO and framing entirely, driving MOSI/MISO/SCLK/IRQ as raw digital signals. They call it *"only used for prototyping inside our labs... internal documentation... not in a state we can share"*, and a 2019 community thread notes it likely needs an MCU with hard real-time signal timing (an FPGA, or clock feedback) that a Raspberry Pi running Linux over SPI cannot provide.

## Decision

For any ST25R3916 exchange needing custom (non-chip-generated) per-byte parity on this HAL — today, MIFARE Classic's `{NR,AR}` auth response and post-auth block read/write, via `RealNfcHAL._transceive_raw_with_parity()` — set `ISO14443A_SETTINGS = no_tx_par | no_rx_par` (`0xC0`), not `antcl` (`0x01`), and transmit with the `Transmit Without CRC` direct command. The bit-packing this method already builds (`flint/hal/_mifare_classic.pack_bits_with_parity()`: 8 data bits + 1 custom parity bit per byte, LSB-first, packed into the FIFO) needed no change — only the register value did.

`antcl` (`0x01`) stays reserved for `_anticollision_level()`'s pre-SELECT bit-oriented anticollision frames, its originally proven use.

The chip's "Transparent mode" is explicitly rejected as a path for this HAL: undocumented by ST, and understood to require real-time bit-level signal generation/capture this Linux/SPI driver architecture cannot provide.

Confirmed end to end on the real card above: the correct key (`FFFFFFFFFFFF`) authenticates sector 0 and reads back real data on all 4 blocks (the card's own manufacturer block 0, two zeroed data blocks, and the trailer's real access bits `FF 07 80`); a wrong key (`000000000000`) and a key that does not apply to a different sector (`A0A1A2A3A4A5` against sector 1) both fail cleanly with no corruption.

Full diagnostic trail (including the `antcl` dead end's exact evidence and the `crc_receive=False`/`_IRQ_CRC_ERROR` bug found along the way) is in `docs/superpowers/specs/2026-11-30-mifare-classic-hw-findings.md`.

## Consequences

- MIFARE Classic auth/read (issue #224) works against real hardware, not just the mock HAL and a fake-chip unit test.
- Any future protocol work on this HAL that needs host-controlled parity (nothing currently planned) has a proven register sequence to reuse instead of re-deriving it: `no_tx_par`/`no_rx_par`, never `antcl`, and never "Transparent mode."
- Dictionary-attack throughput against real hardware is still unmeasured at scale — this ADR only confirms the auth/read mechanism itself works, not how fast a full 16-sector, ~2,500-key sweep completes on device.
- `Transparent mode` remains permanently out of scope for this driver unless a future need cannot be met any other way; revisit only with a hard real-time-capable host (not the current Raspberry Pi/Linux/SPI stack).

## Alternatives Considered

1. **Keep using `antcl` (0x01) and look for a different bug.** Rejected: ruled out directly by evidence — length and parity-interleaving changes did not change the outcome, and ST's own documentation and staff confirm `antcl` is anticollision-phase-only.
2. **Implement the chip's "Transparent mode."** Rejected: ST will not share its internal documentation, and the mode's raw MOSI/MISO/SCLK signal requirements are understood to need hard real-time timing this driver's Linux/SPI architecture does not have.
3. **Look for a hardware Crypto1/MFC engine on the chip instead of software Crypto1.** Not pursued: no evidence the ST25R3916 has one; `no_tx_par`/`no_rx_par` plus the existing software Crypto1 cipher (`flint/hal/_mifare_classic.py`, already verified correct) solved the problem without it.
