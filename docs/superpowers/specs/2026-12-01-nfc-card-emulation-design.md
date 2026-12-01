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

**First attempt (2026-12-01) failed on real hardware, as expected for a never-exercised mode.**
The original cut of this design assumed the ST25R3916 has no built-in target-mode protocol
handling at all (reasoning by analogy with other chips) and hand-crafted REQA/WUPA/anticollision/
SELECT frame-by-frame over the FIFO in software, with `MODE_DEFINITION`'s `targ` bit guessed at
bit 1. On a real CardputerZero + a Flipper Zero as reader, this received **zero** frames — the
Flipper stayed stuck waiting indefinitely. Root-caused by reading the actual datasheet (DS12484
Rev 8, the same document ADR-0027 cites) rather than guessing further:

- `targ` is bit **7**, not bit 1 — the guessed value never actually switched the chip into target
  role, so nothing about listener mode was ever really configured.
- `_REG_NFCIP_PASSIVE_TARGET` was defined as `0x0A`, reusing `AUX_DEFINITION`'s address by mistake
  (a transcription bug from the original HAL port, confirmed against the vendor driver
  `Cap-CC1101-NFC/src/nfc/st25r3916_driver.cpp`, which defines `kRegNfcipPassiveTarget = 0x08`,
  distinct from `kRegAuxiliaryDefinition = 0x0A`). Register 0x08 was never actually written.
- **The chip has hardware-automatic REQA/WUPA/anticollision/SELECT for NFC-A card emulation** —
  DS12484 Rev 8 Section 4.2.14: "Communication can be performed by the host (through FIFO) or also
  by using automatic responses... These automatic responses include for NFC-A the complete
  anti-collision including SAK. Handling of RATS and HLTA is up to the host." The host loads the
  tag's NFCID1(UID)/SENS_RES(ATQA)/SEL_RES(SAK) into **PT_Memory**, a dedicated memory block
  reachable through its own distinct SPI mode byte (`0xA0`, "PT_memory load A-config" — a different
  address space from the normal 6-bit register map, Table 11), sets `Mode Definition` to
  `targ=1 | om<3:0>=0001` ("ISO14443A passive target mode", Table 24), and issues the **"Go to
  sense" (0xCD)** direct command. The chip then does the whole anticollision/SELECT exchange
  autonomously and raises `I_wu_a` (or `I_wu_a*` for the two-cascade/7-byte-UID case) once a reader
  has selected it (Passive target interrupt register, 0x1D, Table 65). The software-crafted
  REQA/anticollision/SELECT responder from the first attempt is gone entirely — it was solving a
  problem the chip already solves in hardware.

This is now implemented against the datasheet directly (not a guess), confirmed by re-deriving
every register/bit/command used from DS12484 Rev 8 Section 4.2.14 and Section 4.5's register
tables (Mode Definition 0x03, Auxiliary Definition 0x0A's `nfc_id<1:0>` bits for 4- vs 7-byte UID,
NFCIP-1 Passive Target Definition 0x08, Passive Target Interrupt 0x1D, PT_Memory address layout
Table 7). **Still genuinely unvalidated**:

- Whether this corrected sequence actually arms the automatic responder on real silicon — it is
  only proven against a scripted fake chip that models the datasheet's described behavior, not a
  real ST25R3916.
- SENS_RES's exact byte order inside PT_Memory locations 10-11: the datasheet's own table
  formatting ("SENS_RES2:1") was ambiguous on this point when extracted; stored in the same byte
  order `atqa_bytes` already uses everywhere else in this file. If a real reader reports a reversed
  ATQA, swap this order (`_build_pt_memory()` in `flint/hal/real/nfc.py`).
- Whether a real reader (a POS terminal, an access-control reader) accepts the automatic
  responder's own timing — this is now entirely the chip's own hardware timing, not
  Python/SPI-driven, so the FDT-budget risk from the first design is largely moot, but unconfirmed.
- Handling of RATS and HLTA is explicitly host-driven per the datasheet, matching this design's
  existing post-selection FIFO loop (`_listen_serve_commands`) unchanged from the first attempt —
  that part was never the suspect and needed no rework.

If on-device testing still finds no `I_wu_a`/`I_wu_a*` interrupt, `_enter_listen_mode()`'s register
sequence (not `_listen_serve_commands()`, which only runs after a hardware-confirmed selection) is
the next thing to re-check against the datasheet.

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
- `RealNfcHAL.emulate()` (`tests/test_hal_real_nfc_emulate.py`): a fake chip asserts the exact
  PT_Memory payload (NFCID1/SENS_RES/SEL_RES placement for both 4- and 7-byte UIDs),
  `Mode Definition`/`Auxiliary Definition` register values, and that "Go to sense"/"Go to sleep"
  are issued at the right points; it fires `I_wu_a` itself (standing in for "a reader is present",
  since hardware-automatic anticollision leaves nothing left to script in software for that phase)
  and then drives scripted Type 2 READ/WRITE/HLTA frames over the FIFO exactly as before. This
  proves the register/PT_Memory content and the post-selection protocol loop, not that a real
  ST25R3916 actually arms its automatic responder from this sequence.
- Tool: `EmulateScreen` worker starts/stops cleanly, orphaned after `deinit()`; Saved/Read wiring
  exposes **Emulate** for every `.nfc` device type the format already supports.
- `make lint` clean; `ui-review` over Emulating/Stopped states.

On device (needs real tags and a real reader, run by the user):

1. **First attempt (2026-12-01, Flipper Zero as reader): failed** — zero frames seen, root-caused
   to the `targ`-bit and `_REG_NFCIP_PASSIVE_TARGET`-address bugs described above, and the whole
   software anticollision-responder approach replaced with the datasheet's PT_Memory +
   "Go to sense" mechanism. Not yet re-tested on device.
2. Does `I_wu_a`/`I_wu_a*` actually fire on real silicon from this corrected sequence — first real
   test of the PT_Memory/"Go to sense" mechanism on this hardware.
3. Type 2 READ/WRITE against the emulated memory from a real reader, once selection itself works.

If step 2 still fails (no interrupt), `_enter_listen_mode()`'s register sequence is the suspect,
not `_listen_serve_commands()` (unchanged from the first attempt, and only reachable after a
hardware-confirmed selection).
