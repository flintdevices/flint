# ADR-0029

Title: MIFARE Classic card emulation is blocked by the ST25R3916's lack of custom parity in listener mode
Status: Accepted
Category: Architecture
Tags: [architecture, hardware, nfc, cap-bus, st25r3916, mifare-classic, crypto1, card-emulation]
Keywords: ST25R3916, no_tx_par, no_rx_par, listener mode, passive target, card emulation, Transparent mode, stream mode, MIFARE Classic, Crypto1, WUPA
Summary: ADR-0027's no_tx_par/no_rx_par fix only works in reader/initiator mode. In listener/card-emulation mode the same bits do not apply — confirmed by three ST forum threads and by real hardware, where AUTH math verifies correctly but every AT reply is rejected by the real reader (WUPA restart). No supported alternative (stream mode, antcl, Transparent mode) exists on this chip for host-defined parity in target mode. Full MIFARE Classic *emulation* (not reading) is blocked on current hardware; keep the software Crypto1 implementation for if hardware or firmware options change.
Related: ADR-0027, ADR-0028
Date: 2026-12-03

---

## Context

Issue #225 extended `RealNfcHAL.emulate()` to serve MIFARE Classic: AUTH (0x60/0x61), Crypto1 key-stream verification of the reader's `{NR,AR}`, the tag's AT response, and encrypted block READs — reusing the same `ISO14443A_SETTINGS` `no_tx_par`/`no_rx_par` bits ADR-0027 proved for *reader*-mode dictionary attacks, on the assumption the same register mechanism would carry over to *listener* (card-emulation/passive-target) mode.

It does not. The ST25R3916 datasheet itself (DS12484 Rev 8, Table 27, footnote 1), already quoted in `tests/test_hal_real_nfc_emulate.py` before this ADR, states `no_tx_par`/`no_rx_par` are "supported in reader modes only, not supported in card emulation modes." Real-hardware testing against a Flipper Zero and a Proxmark3 (2026-12-03, full trail in the session transcript referenced below) confirmed this is not a theoretical caveat:

- The software Crypto1 implementation (`flint/hal/_mifare_classic.py`) is correct: `AR` verified successfully twice in 397 real AUTH attempts (the dictionary attack trying many wrong keys, as expected), and the decrypted values were independently re-derived offline from the logged `nt`/`cipher8` and matched exactly.
- In both successful sessions, immediately after the tag sent its AT reply, the real reader sent a 1-byte short frame `[0x52]` (WUPA) — restarting polling from scratch, not a READ. This is the signature of a reader detecting a parity error on the frame it just received and abandoning the session, not random noise (the same byte, both times).
- This points at the TX side: `no_tx_par` is set while the chip is configured as a passive target (`MODE_DEFINITION.targ=1`), but per the datasheet it has no effect there — the chip most likely falls back to automatic standard parity on the AT bytes, which a real PCD computing Crypto1's expected keystream-XORed parity rejects.

Three independent ST community forum threads, by three different ST technical moderators, were checked for a supported alternative:

1. ["ST25R3916B MIFARE Classic Emulation Issue"](https://community.st.com/t5/st25-nfc-rfid-tags-and-readers/st25r3916b-mifare-classic-emulation-issue/td-p/808080) — ST moderator Ulysses Herniosus confirms the datasheet note directly: `no_tx_par`/`no_rx_par` are not supported in card emulation, full stop, no reason given, no workaround offered.
2. ["How to configure ST25R3916 stream mode for custom protocol card emulation"](https://community.st.com/st25-nfc-rfid-tags-and-readers-54/how-to-configure-st25r3916-stream-mode-for-custom-protocol-card-emulation-11136) — stream mode (the chip's other raw-framing mechanism) is confirmed reader/initiator-only; the same moderator states Transparent mode is "the only option for custom card emulation" while adding ST "typically do[es] not recommend using transparent mode."
3. ["ST25R3916 Transparent mode details"](https://community.st.com/st25-nfc-rfid-tags-and-readers-54/st25r3916-transparent-mode-details-20186) — Transparent mode is undocumented ("confidential... not in a state we can share"); the one real user of it had **dedicated external hardware clocked from the chip's own `MCU_CLK` output** doing the bit-level timing, not host/MCU bit-banging over a generic bus. ADR-0027 already rejected Transparent mode for the same reason (no hard-real-time host).

No sample code, RFAL reference, or forum report of a working MIFARE Classic (or any custom-parity) card emulation on the ST25R39xx family was found anywhere in this search.

## Decision

Treat MIFARE Classic card **emulation** (as opposed to reading/dictionary-attacking a real card, which ADR-0027 already solved) as **blocked on the current Cap CC1101+NFC hardware** by a confirmed ST25R3916 limitation, not a flint software bug.

Keep the already-implemented and unit-tested pieces, since they are correct and may become usable if the hardware situation changes:

- `flint/hal/_mifare_classic.py`'s Crypto1 AUTH/AT/decrypt functions — proven correct against real hardware's own AR verification.
- `RealNfcHAL._listen_serve_classic_commands/_auth/_reads()` and the raw RX/TX plumbing — structurally correct; the diagnostic logging added while investigating this (raw FIFO byte counts, RX_END/RX_ERRORS flags, AUTH crypto trace) stays in the codebase as it has no cost when nothing is listening for it and will be useful if this is revisited.

Do not pursue Transparent mode or stream mode further on this hardware/driver combination — both are confirmed dead ends by ST's own staff, independent of flint's implementation.

## Consequences

- MIFARE Classic emulation (serving a saved `.nfc` dump as a fake card to a real reader) does not work end to end and should not be presented as working in the UI until this is revisited.
- Reading/cloning MIFARE Classic cards (ADR-0027's dictionary attack and the resulting `.nfc` file) is unaffected — that path never needed listener-mode parity.
- Type 2/Ultralight/NTAG emulation (`_listen_serve_commands`, no Crypto1 involved) is unaffected — it never used `no_tx_par`/`no_rx_par`.
- If this is revisited, the next real lead is either different hardware (an NFC front-end with documented host-parity support in target mode, e.g. a PN532-class chip) or direct contact with an ST FAE for confidential Transparent-mode documentation and example code, rather than further register experimentation on this driver.

## Alternatives Considered

1. **Keep tuning the `no_tx_par`/`no_rx_par` register timing (as ADR-0027 did for reader mode).** Rejected: the datasheet and ST support both state the bits have no effect at all in card-emulation mode, regardless of timing; the WUPA-restart evidence matches a parity rejection, not a timing race.
2. **Stream mode.** Rejected: confirmed reader/initiator-only by an ST moderator; not listed as an option for passive target in the mode definition register table.
3. **Transparent mode bit-banging from the Linux host.** Rejected for the same reason ADR-0027 already rejected it, now reinforced by a concrete account of the one real user of this mode needing dedicated external hardware synchronized to the chip's own clock output — not something a Raspberry Pi over spidev can replicate.
