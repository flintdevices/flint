# MIFARE Classic (issue #224): real-hardware findings, 2026-11-30

**Status:** working, confirmed end to end on real hardware. Not a design spec —
a diagnostic record from the first real-hardware pass against a Cap CC1101+NFC
+ a MIFARE Classic 1K card, kept so the reasoning behind the final fix (and
the dead end it replaced) isn't lost.

## What was tested

Real card: UID `47:19:44:3E`, ATQA `04:00`, SAK `0x08` (Classic 1K). Default
key `FFFFFFFFFFFF` tried against sector 0 (block 3).

## Confirmed working

- **Tag discovery.** `_select_any_tag()` finds and selects the real card
  reliably across many repeated attempts — WUPA/anticollision/SELECT are
  unaffected by anything below.
- **The AUTH command's NT response**, once `_transceive_with_crc_upto()`'s
  `crc_receive=False` failure gate was fixed to stop treating a CRC_ERROR IRQ
  as fatal (see below), arrives as a plausible, varying 4-byte value on every
  attempt (6+ repeated trials, each a different NT as expected for a protocol
  nonce).

## Bug found and fixed: `crc_receive=False` ignored `_IRQ_CRC_ERROR` wrongly

`_transceive_with_crc_upto(..., crc_receive=False)` is meant for a reply that
carries no CRC of its own (first used for Type 2 WRITE's 4-bit ACK, issue #73).
On real hardware, the chip still raises `_IRQ_CRC_ERROR` for a reply long
enough to look like it should carry one (a 4-byte NT) even with
`_AUX_NO_CRC_RECEIVE` set and the correct bytes sitting in the FIFO — the
register only changes whether the chip *expects* to strip/validate a trailing
CRC, not whether it flags one as missing. The method's failure gate treated
any `_IRQ_RX_ERRORS` bit (which includes `_IRQ_CRC_ERROR`) as fatal,
regardless of `crc_receive`, so every `crc_receive=False` call that got a
reply longer than a few bits always returned `None` — Type 2 WRITE's ACK read
never hit this because that call site already treats a failed ACK read as
informational only (same issue #73 follow-up), so nothing depended on the
return value.

**Fix:** `crc_receive=False` now excludes `_IRQ_CRC_ERROR` from the
pass/fail decision (parity/hard errors are still fatal). Important: the
`_wait_for_interrupt()` *wait mask* must still include the full
`_IRQ_RX_ERRORS` set regardless of `crc_receive` — narrowing the wait mask
itself (not just the decision) made `_IRQ_RX_END` stop being reported as
matched at all in testing, for reasons not fully understood (a GPIO-IRQ
timing/accumulation detail of `_wait_for_interrupt`'s `_stored_interrupts`
bookkeeping, not investigated further). Only narrow the *decision*, never the
*wait* mask.

## Dead end: `antcl` (ISO14443A_SETTINGS=0x01) does not reach a selected tag

`_transceive_raw_with_parity()` (used for the {NR,AR} auth response and every
post-auth block read/write) first reused `ISO14443A_SETTINGS=0x01` (the
`antcl` bit) + `TRANSMIT_WITHOUT_CRC`, the register mode already proven on
real hardware for anticollision's raw, non-CRC'd bit transmission. On the
real card:

- The full 9-byte {NR,AR} frame (8 data + 1 custom parity bit per byte, 72
  bits, 0 trailing bits): `_IRQ_NO_RESPONSE` every time (5/5 attempts).
- A plain 9-byte frame in the same mode, same length, **without** the
  interleaved parity bits (72 plain bits, byte-aligned): also
  `_IRQ_NO_RESPONSE`.
- A **plain 2-byte frame** (`[0x60, 3]`, trailing_bits=0) in the same mode —
  the exact byte/bit shape anticollision's own first SELECT attempt sends
  successfully, just carrying AUTH command bytes instead of a SELECT command
  — **also** `_IRQ_NO_RESPONSE`.

Ruling out length and parity-interleaving as the cause (the short, plain,
2-byte case fails identically) pointed to the right conclusion: `antcl` is
**anticollision-phase-only** — the chip doesn't treat it as "send whatever
raw bits I put in the FIFO to a tag I already selected," only as part of the
pre-SELECT anticollision exchange itself.

## Fix: `no_tx_par` / `no_rx_par`, not `antcl`

The ST25R3916 datasheet (DS12484 Rev 8, §4.5.6, Table 27 — "ISO14443A and NFC
106kb/s settings register", address 0x05, the *same register* `antcl` lives
in) documents two other bits on that register for exactly this case:

- **bit 7, `no_tx_par`** — "No parity bit is generated during Tx. Data
  stream is taken from FIFO, transmit to be done using command Transmit
  Without CRC." The host supplies its own parity bit as the 9th bit of each
  byte in the FIFO bitstream — i.e. exactly the `pack_bits_with_parity()`
  encoding this method already built.
- **bit 6, `no_rx_par`** — "Receive and put in FIFO also the parity bit...
  no parity and CRC detection is done. Supported only for 106 kbit/s" (the
  rate MIFARE Classic uses). The raw received bitstream, parity bits
  included, lands straight in the FIFO for the host to decode.

An ST support engineer, answering a separate "emulate a MIFARE 1K card"
question on the ST community forum, confirmed this directly: *"Emulating a
Mifare 1K card would require host-defined parity bits. This is not possible
on ST25R39xx through the FIFO [via antcl / normal framing] ... [use]
no_tx_par and no_rx_par."* The same engineer, in other threads, confirmed the
alternative — the chip's undocumented "Transparent mode" (bypasses the FIFO
entirely, drives MOSI/MISO/SCLK as raw digital signals) — is *"only used for
prototyping inside our labs... internal documentation... not in a state we
can share,"* and would need real-time bit-banging an MCU over Linux/SPI
cannot reliably do. `no_tx_par`/`no_rx_par` avoids all of that: same FIFO,
same `TRANSMIT_WITHOUT_CRC` command, same bit-packing this method already
built — only the register value changes, from `0x01` (`antcl`) to `0xC0`
(`no_tx_par | no_rx_par`).

**Confirmed on the real card** (UID `47:19:44:3E`, SAK `0x08`, 1K): the
correct key (`FFFFFFFFFFFF`) authenticates sector 0 and reads back real data
on all 4 blocks, including the card's own manufacturer block 0 and the
trailer's access bits; a wrong key (`000000000000`) and a key that doesn't
apply to a different sector (`A0A1A2A3A4A5` tried against sector 1) both
fail cleanly, with no corruption either way.

## What didn't need fixing

The AUTH-command NT fetch and the Crypto1 cipher itself never needed
re-checking — both were already confirmed correct. Only the raw-bit
transmission to an already-selected tag needed the register fix above.
