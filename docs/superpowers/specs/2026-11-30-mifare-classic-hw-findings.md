# MIFARE Classic (issue #224): real-hardware findings, 2026-11-30

**Status:** partially confirmed, partially confirmed broken. Not a design spec —
a diagnostic record from the first real-hardware pass against a Cap CC1101+NFC
+ a MIFARE Classic 1K card, so the next person debugging this doesn't repeat
the same dead ends.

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

## Confirmed NOT working: the raw-bit-with-parity path

`_transceive_raw_with_parity()` (used for the {NR,AR} auth response and every
post-auth block read/write) reuses `ISO14443A_SETTINGS=0x01` +
`TRANSMIT_WITHOUT_CRC`, the one register mode already proven on real hardware
for anticollision's raw, non-CRC'd bit transmission. On the real card:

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
2-byte case fails identically) points to a different conclusion than the one
assumed when this path was written: `ISO14443A_SETTINGS=0x01` looks like an
**anticollision-phase-only** mode — the chip doesn't treat it as "send
whatever raw bits I put in the FIFO to a tag I already selected," only as
part of the pre-SELECT anticollision exchange itself. Reaching an already-
selected tag with a custom-parity (or even a plain) raw-bit frame needs a
different, not-yet-identified ST25R3916 register sequence — out of scope to
chase further without the datasheet.

## Next steps for whoever picks this up

- Check the ST25R3916 datasheet for a register/mode meant for custom-parity
  transmission to an *already-selected* tag (MIFARE Classic auth is a
  documented standard use case for this chip family; there is likely a
  dedicated path, possibly involving the Space-B registers or a direct
  command not used anywhere in this driver yet).
- Confirm whether the chip has a hardware Crypto1/MFC authentication engine at
  all (some competing NFC front-ends do) — if so, the software Crypto1 cipher
  in `flint/hal/_mifare_classic.py` (which is correct — verified reader/tag
  symmetric behavior with known-key/wrong-key divergence, see
  `tests/test_mifare_classic_crypto.py`) might not even be needed; the HAL
  would hand the chip a key and block number directly.
- The AUTH-command NT fetch and the Crypto1 cipher itself do not need
  re-checking — both are confirmed correct. Only the raw-bit transmission to
  an already-selected tag needs new groundwork.
