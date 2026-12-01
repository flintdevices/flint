# NFC tool (subproject C, #225): card emulation (Listener)

**Date:** 2026-12-01
**Status:** approved design, pending implementation
**Depends on:** subproject A (#223/.nfc format, `tools/nfc/nfc.py`, `_nfcfile.py`), subproject B
(#224, MIFARE Classic — not used here; emulation never needs Crypto1, it only replays a tag's own
responses).
**Blocks:** subproject D (#226, Detect Reader / MFKey32).

## Goal

Flipper's "Emulate" turns the device into a passive NFC-A target, replaying a saved tag's
UID/ATQA/SAK (and, for Type 2 tags, full page memory with live READ/WRITE) to a real reader. flint
has never implemented or exercised ST25R3916 listener/target mode. This subproject adds it.

## Hardware status (must be read first)

Per #224's findings (`docs/superpowers/specs/2026-11-30-mifare-classic-hw-findings.md`,
ADR-0027, `flint/hal/CLAUDE.md`), register-level NFC work on this chip has repeatedly diverged
from first guesses once real hardware was involved (`antcl` looked right and wasn't; a
`crc_receive=False` IRQ-mask narrowing broke `_IRQ_RX_END` for reasons not fully understood).
Listener mode carries the same risk, one level up:

- `_REG_MODE_DEFINITION`'s `targ` bit (bit 1) and the passive-target registers already written at
  init (`_REG_NFCIP_PASSIVE_TARGET`, `_REG_PASSIVE_TARGET_MOD` — `_initialize_chip()`) have never
  been exercised in listener mode. Only the initiator (reader) path has run against real tags.
- The ST25R3916 does not run its own anticollision/SAK state machine in target mode — unlike
  simpler chips (PN532's `TgInitAsTarget`), it only modulates/demodulates. The full ISO14443-A
  Type A listener protocol (REQA/WUPA detection → ATQA → cascade levels → UID/BCC → SAK, then
  Type 2 READ/WRITE against emulated memory) must be driven by this driver in software, frame by
  frame, mirroring the already-validated initiator-side logic in reverse.
- No ST25R3916 datasheet register table for the exact target-mode bring-up sequence is available
  in this repo or conversation. The implementation below is built from: the chip's documented
  separation of `om` (RF technology) from `targ` (role) in `MODE_DEFINITION`, the already-proven
  initiator value (`0x08`) for NFC-A, and the existing low-level primitives (`_direct_command`,
  `_write_fifo`/`_read_fifo_bytes`, `_wait_for_interrupt`, `_transmit_with_crc`/`_without_crc`).
  **This is logic-complete against a scripted fake chip only, same tier as RATS/Type2 WRITE before
  subproject A's on-device pass — not yet run against a real reader.** If on-device testing finds
  the chip does not enter listener state as expected, the register sequence in
  `_enter_listen_mode()`/`_configure_nfc_a_target()` is the suspect, not the protocol state machine
  above it (which is independently testable against the mock).
- Whether a real reader (a POS terminal, an access-control reader) accepts the timing this
  Python/SPI-driven emulation can produce is unknown until tested — SPI/GPIO round-trip latency
  for software-driven ATQA/UID/SAK responses may be too slow for a reader's ISO14443-A timing
  budget (FDT). No workaround is implemented in advance of seeing a real failure.

## Scope

1. `NfcPort.emulate(tag: dict, stop: Callable[[], bool], on_event: "Callable[[dict], None] | None" = None) -> None`
   — blocks until `stop()` returns `True`; calls `on_event({"kind": ..., ...})` on each
   reader interaction so the UI can show live feedback without polling shared state.
2. UID-only emulation: ATQA/SAK/UID from the tag dict — the minimum a reader needs to see "a tag is
   there" (REQA/WUPA → ATQA, SELECT cascade → UID/BCC → SAK, then HLTA/idle). Works for any `.nfc`
   device type that carries UID/ATQA/SAK (ISO14443-3A, ISO14443-4A generic, Mifare Classic, Mifare
   DESFire, NTAG/Ultralight) — those without page memory just don't answer Type 2 commands.
3. Type 2 (NTAG/Ultralight) emulation: when the tag dict has `"pages"`, READ/WRITE against an
   in-memory copy of that page array, reusing the full-page-dump convention from subproject A.
   WRITE updates the in-memory copy only — nothing persists back to the `.nfc` file (Flipper's own
   Emulate works the same way; a modified emulated tag is lost when emulation stops, matching user
   expectation set by the reference app).
4. Mock HAL implementation (mandatory, mock-first): deterministic, no real timing, drives a
   scripted sequence of reader frames so tests can assert the exact byte-level protocol responses
   without hardware.
5. Real HAL implementation, best-effort per the hardware-status section above: implemented and
   unit-tested against a scripted fake SPI/GPIO pair (the same harness style as
   `tests/test_hal_real_nfc.py`), explicitly flagged as **unvalidated on real hardware**.

### Out of scope

- ISO14443-4A (ISO-DEP/APDU) emulation, DESFire/EMV emulation — the issue only asks for UID-only
  and Type 2; a `.nfc` file of those types emulates UID-only and nothing else.
- MIFARE Classic Crypto1 emulation (encrypted responder side) — not requested, and a much larger
  protocol surface than this subproject's listener bring-up risk already carries.
- MFKey32 capture (that's subproject D, #226, which *uses* this emulation path once it exists).

## `NfcPort.emulate()` contract

```python
def emulate(
    self,
    tag: dict,
    stop: Callable[[], bool],
    on_event: "Callable[[dict], None] | None" = None,
) -> None: ...
```

- `tag`: the same dict shape `scan()`/`.nfc` parsing already produces — needs at least `uid`,
  `atqa`, `sak`; `pages` optional (enables Type 2 READ/WRITE).
- `stop`: polled between reader interactions (same pattern as `wifi_scan`'s `stop_flag` /
  Sub-GHz's `rf_record`) — the call returns promptly once it becomes `True`, no busy-wait.
- `on_event`: fired for every reader interaction so the UI updates live instead of only at exit:
  - `{"kind": "selected"}` — a reader completed anticollision/SELECT (ATQA+SAK+UID all answered).
  - `{"kind": "read", "page": int}` / `{"kind": "write", "page": int}` — Type 2 command served.
  - `{"kind": "halted"}` — reader sent HLTA; driver returns to idle/REQA-listening.
  Errors inside the loop (one malformed/misread reader frame) are swallowed and logged, not
  raised — a real reader retries on its own, same tolerance `_classic.py`'s dictionary attack
  already applies to transient per-exchange HAL hiccups.
- Returns `None` when `stop()` fires; never raises for a normal stop. Raises only for a hard HAL
  failure (chip not responding to SPI at all) — same contract as `scan()`/`write_ndef()` today.

`MockNfcHAL.emulate()` ships a small scripted reader (REQA → SELECT → one READ → one WRITE → HLTA)
driven by an internal counter, so tests assert `on_event` calls and in-memory page mutation
without any real timing or threads.

## Tool UI

Reuses `tools/nfc/nfc.py`'s Saved file-view screen (`ButtonPad`: **Write** / **Rename** /
**Delete**) — add **Emulate** as a fourth action, available whenever the opened file has
UID/ATQA/SAK (i.e. always, for every device type `_nfcfile.py` can read). Read's detail screen
gets the same action for a freshly-scanned tag, next to **Save**.

New screen, `EmulateScreen`, three states mirroring Write's `StepTracker` pattern:

| State | Visual | Keys |
|---|---|---|
| Emulating | `CardGlyph(found=True)` + an inward-facing `RadarPulse` (listening, mirrors Write's outward one) + "Emulating — present to a reader"; a small live counter ("3 reads · 1 write") updated from `on_event` | `BACK` stop |
| Stopped | `draw_alert` "Emulation stopped" with the final interaction count | `OK`/`BACK` back to the file view |

Runs in a worker thread (`emulate()` blocks), orphaned via the tool's existing generation counter,
same as every other NFC worker. `stop` is a closure reading a `threading.Event` set on `BACK` or
`deinit()`.

## Testing

Automated (mock HAL, `make test`):

- `NfcPort.emulate()` is part of the `Protocol` (`flint/hal/ports.py`) — `runtime_checkable`
  contract test alongside the other NFC methods.
- `MockNfcHAL.emulate()`: scripted REQA→SELECT→READ→WRITE→HLTA sequence asserts exact `on_event`
  calls and that the in-memory page copy is mutated by WRITE, independent of `stop()` timing;
  `stop()` returning `True` immediately ends the call without processing the scripted sequence;
  a tag dict without `"pages"` still completes SELECT but errors cleanly (reported via `on_event`,
  not raised) on a Type 2 command.
- `RealNfcHAL.emulate()`: scripted fake SPI/GPIO pair (same harness as
  `tests/test_hal_real_nfc.py`) drives REQA/WUPA/SELECT/READ/WRITE/HLTA frames byte-for-byte and
  asserts the driver's responses, independent of the chip bring-up sequence being unvalidated —
  the protocol state machine and the listen-mode register setup are tested separately so a future
  on-device fix to one does not require retesting the other from scratch.
- Tool: `EmulateScreen` worker starts/stops cleanly, orphaned after `deinit()`; Saved/Read wiring
  exposes **Emulate** for every `.nfc` device type the format already supports.
- `make lint` clean; `ui-review` over Emulating/Stopped states.

On device (needs real tags and a real reader, run by the user, not attempted here):

1. Does the chip actually enter and stay in listener state (`_enter_listen_mode()` register
   sequence) — first real test of any target-mode register on this hardware.
2. Does a real reader complete REQA/WUPA/SELECT against the emulated UID/ATQA/SAK at all, and
   within its timing budget.
3. Type 2 READ/WRITE against the emulated memory from a real reader.

If step 1 fails, the register sequence is the suspect, not the protocol logic above it (verified
independently against the mock/fake-SPI harness). If steps 2–3 fail with the chip otherwise
responding, timing (FDT budget under Python/SPI round-trip latency) is the next thing to measure,
not the frame content.
