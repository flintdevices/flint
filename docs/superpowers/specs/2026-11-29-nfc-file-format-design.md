# NFC tool (subproject A): `.nfc` file format and Saved library design

**Date:** 2026-11-29
**Status:** approved design, pending implementation plan
**Follow-ups:** #224 (B, MIFARE Classic keys/dictionary attack), #225 (C, card emulation), #226
(D, Detect Reader / MFKey32, depends on C), #227 (E, ISO14443-B/ISO15693 HAL). Card-specific
parsers (transit/Gallagher/FeliCa/extended protocols) and the NFC Fuzzer are **not** new
subprojects here — they map directly onto existing issues #126, #127, #128, #129, #72 and are
referenced, not duplicated.

## Goal

Bring the Flipper Zero NFC app's Read/Saved/Write workflow into flint, the same way this was done
for IR (`tools/ir/ir_remote.py`) and designed for Sub-GHz
(`docs/superpowers/specs/2026-11-29-subghz-tool-design.md`).

Subproject A delivers:

- A single **NFC** tool (`tools/nfc/nfc.py`, `id = "nfc"`), Home → **Read** / **Saved** / **Write**,
  replacing `tools/nfc/nfc_scan.py` and `tools/nfc/nfc_ndef_writer.py`.
- A Flipper `.nfc` file format parser/writer (Version 4, the five documented `Device type`
  values), so files move freely between flint and a real Flipper/Momentum.
- A `~/.flint/nfc` Saved library: browse, rename, delete, write-back — mirrors
  `tools/ir/_library.py`.
- A HAL change: `scan()` reads the **full page memory** of a Type 2 (NTAG/Ultralight) tag, not
  only its NDEF area, using the already-validated Type 2 READ command.
- `tools/nfc/emv_read.py` keeps its own menu entry, but its Save action switches from a loot JSON
  export to a `.nfc` file (flint's own EMV extension — see below) in the same Saved library.
- `tools/nfc/nfc_apdu.py` and `tools/nfc/nfc_settings.py` are unchanged.
- Removal of the loot-JSON save path in `nfc_scan.py`'s successor and in `emv_read.py`
  (`~/flint/loot/NFC`, `~/flint/loot/EMV`). The Wi-Fi tools' loot-JSON convention is untouched —
  this removal is scoped to NFC/EMV only, which gets a better-suited replacement.

Out of scope for A, each tracked in its own issue: MIFARE Classic sector read/keys/dictionary
attack (#224), card emulation (#225), Detect Reader/MFKey32 (#226, depends on #225), ISO14443-B/
ISO15693 (#227), card-specific parsers (#126/#127/#128/#129), NFC Fuzzer (#72). LF-RFID (125 kHz)
needs different hardware entirely and is out of scope (#68, #131–#133).

## Hardware status (must be read first)

The real HAL (`flint/hal/real/nfc.py`, ST25R3916 on the Cap CC1101+NFC) has mixed validation
status:

- **Validated on real hardware:** WUPA/anticollision/select, Type 2 READ, Type 2 GET_VERSION,
  NDEF TLV read.
- **Not validated on real hardware — logic-complete against a scripted fake chip only:** RATS/
  ISO-DEP (APDU session, used by EMV and `nfc_apdu`), Type 2 WRITE (used by the NDEF writer).
  **Subproject A is the first real on-device test of both**, the same role the Sub-GHz design's
  `rf_record` played for the CC1101 OOK path.
- **Never implemented:** full-memory dump beyond the NDEF area, MIFARE Classic Crypto1
  authentication, card emulation/listener mode, ISO14443-B/ISO15693 (removed as an unvalidated
  placeholder — see #227).
- Only NFC-A (ISO14443A) is implemented at all; `capabilities()` reports this honestly
  (`{"protocols": ["NFC-A"]}`).

If on-device testing of RATS or Type 2 WRITE surfaces new failures, fix the HAL layer first — the
tool UI is not the suspect layer, matching the Sub-GHz spec's rule for its own unvalidated radio
path.

## Architecture

### Files

| File | Responsibility |
|---|---|
| `tools/nfc/nfc.py` | The `NFC` tool (`id = "nfc"`, category `NFC`): Home/Read/Saved/Write screens, keys, worker threads |
| `tools/nfc/_nfcfile.py` | Parse/write Flipper `.nfc` files (all 5 documented device types, plus flint's own EMV extension). No drawing, no I/O beyond the path given |
| `tools/nfc/_library.py` | Folder browsing under `~/.flint/nfc`, safe names, path-traversal guard, rename, delete. Mirrors `tools/ir/_library.py` |
| `flint/hal/real/nfc.py`, `flint/hal/mock/nfc.py` | `scan()` gains a `"pages"` entry for Type 2 tags: the full page dump, not only the NDEF area |

Reused as-is: `tools/nfc/_ndef.py` (NDEF parsing), `tools/nfc/_visuals.py` (`draw_waiting`,
`draw_error`, `anim_phase`), `tools/nfc/_emv.py` (EMV TLV walk, used by `emv_read.py` unchanged),
the NDEF record builder currently inside `nfc_ndef_writer.py` (moves into `nfc.py`'s Write flow),
and pixie widgets `CardGlyph`, `RadarPulse`, `ScrollableTable`, `DetailScreen`, `StatsGrid`,
`StepTracker`, `ButtonPad`, `StringEditor`, `ProgressBar`.

Removed: `tools/nfc/nfc_scan.py`, `tools/nfc/nfc_ndef_writer.py`, and their dedicated tests (cases
not covered by the new `nfc.py` tests are ported, not dropped). References in
`tools/scripts/capture_screenshots.py` and `tools/CLAUDE.md` move to the new tool.

### HAL: full Type 2 page dump

`scan()`'s tag dict gains a `"pages"` key for SAK=0x00 (Type 2) tags: a list of 4-byte page
values covering the tag's full addressable memory, not only the pages between the Capability
Container and the NDEF terminator.

- Total page count comes from `_read_type2_version()`'s GET_VERSION reply (NXP storage-size byte,
  `total_bytes = 2 ** (storage_size_code // 2)`, pages = `total_bytes // 4`) when the tag answers
  GET_VERSION.
- For tags that NAK GET_VERSION (older Ultralight, NTAG203), a small table of known fixed page
  counts by ATQA/SAK/CC-capacity combination is tried. **Any tag this table does not cover reads
  only the pages it can derive from the Capability Container (today's behaviour)** — the dump is
  then marked partial in the returned dict (`"pages_complete": False`); nothing is invented.
- Uses the same Type 2 READ command already validated in hardware — more calls, not a new
  command. No new interrupt/timing path.
- Explicitly **not** attempted: NXP proprietary commands (`READ_SIG`, `CHECK_TEARING_EVENT`,
  `PWD_AUTH`) — these are separate, unimplemented commands, not reachable by looping READ. The
  `.nfc` writer omits the `Signature`/`Counter N`/`Tearing N` fields entirely rather than writing
  placeholders for data flint never asked the tag for.

### `.nfc` file format

Version 4, per Flipper's own format documentation
(`documentation/file_formats/NfcFileFormats.md` in the Momentum source tree). All five documented
device types are supported for read (so a file copied from a real Flipper/Momentum opens in
Saved); flint's own HAL can currently *write* only two of them from live data (ISO14443-3A/4A
generic header, and NTAG/Ultralight full dump):

| Device type | flint can populate from a live read? | flint can write this tag type? |
|---|---|---|
| ISO14443-3A | Yes (UID/ATQA/SAK) | No (this device type is a bare UID/ATQA/SAK tag with no addressable memory; NDEF write only applies to the NTAG/Ultralight row below) |
| ISO14443-4A | Yes (UID/ATQA/SAK/ATS, from the now-validated RATS path) | No |
| NTAG/Ultralight | Yes, full page dump (see above) | Yes — NDEF write, already implemented |
| Mifare Classic | UID/ATQA/SAK/type (1K/4K/Mini) only; every block is `??` (unknown), exactly as Flipper itself writes a Classic tag it has no keys for | No (#224) |
| Mifare DESFire | UID/ATQA/SAK/ATS only (flint has no DESFire application-layer support) | No |

Unknown fields are preserved on rewrite (rename, etc.), so extras from a file captured on a real
Flipper/Momentum survive a round trip even though flint does not understand them.

**flint's EMV extension.** The real `.nfc` format has no EMV device type — Flipper's EMV plugin
derives PAN/expiry/cardholder name live from the ISO14443-4A dump, it does not store them. Since
the user asked to keep this data on save, `emv_read.py`'s `.nfc` files use a **distinct header**,
`Filetype: flint EMV device` (not `Flipper NFC device`), followed by the standard
`Device type: ISO14443-4A` block and then a `# flint-only extension, not part of the Flipper
format` comment line and `PAN:`, `Expiry:`, `Cardholder:`, `AID:` fields. The different `Filetype`
string means a real Flipper/Momentum that happens to receive this file does not mistake it for
one of its own — this is intentionally **not** meant to round-trip to a real Flipper. `_nfcfile.py`
reads it back as a distinct result type from the five standard ones.

Malformed files raise `NfcFileError` with a user-facing message; in Saved they are listed as
"unreadable" and show the reason when opened.

### Write rules

| Source | What goes on the tag |
|---|---|
| Home → Write, new NDEF record (URL/Text/vCard) | `write_ndef()` as today, then an optional Save writes the record just confirmed as an NTAG/Ultralight `.nfc` |
| Saved → Write, a `.nfc` file with an NDEF message | The same `write_ndef()` call, replayed from the file |
| Saved → Write, a file with no NDEF (Classic/DESFire/ISO14443-3A/4A generic) | Blocked: "Can't write this tag type yet" — explained inline, not a dead end |

A second Write is ignored until the first finishes. Every page write is verified by read-back
(already implemented); a failure reports which page and why, never a generic "write failed."

## Screens and keys

Key order follows ADR-0012: `OK` first, `BACK` always exits/cancels, `TAB` is a shortcut only,
`F1` reserved for Help. Every screen is operable with `OK` + `BACK` + arrows alone.

Each screen is checked against the "Rich visuals for beginners" requirement in `tools/CLAUDE.md`:
where am I, what is the device doing, what did I get / what's next — answered by a concrete pixie
widget, never by a text line standing in for one.

### Home

`ScrollableTable`, each row carrying a static `CardGlyph` icon: **Read** ("Scan any tag"),
**Saved** ("Your saved tags"), **Write** ("Write a new tag").

### Read

| State | Visual | Keys |
|---|---|---|
| Waiting | `CardGlyph(found=False)` + `RadarPulse` around it, phase from `anim_phase()`; "Place a tag on the reader" | `BACK` exit |
| Tag found (flash) | `CardGlyph(found=True)` flashes once (clock-driven, no `sleep`) before the row is added | — |
| Tag list | `ScrollableTable`: UID · `CardGlyph` for the tag's family (Type 2/Classic/ISO-DEP/DESFire) · NDEF/EMV one-line summary; the newest row is highlighted for 1 s | `▲▼` select, `OK` open detail, `BACK` exit |
| Detail | `DetailScreen` with a `StatsGrid` header (UID · Type · "Pages N/M" for Type 2, "N/M" omitted and the dump marked partial per the rule above when incomplete) above the existing NDEF/ATS detail; `ButtonPad` with **Save** | `OK` save (suggested name via `StringEditor`), `BACK` back to the list |

### Saved

Same navigation as `tools/ir/_library.py`: `OK` opens a folder or file, `BACK` goes up, a letter
jumps to the next item starting with it, `F2` deletes.

| State | Visual | Keys |
|---|---|---|
| Browser | `ScrollableTable`, each row with a `CardGlyph` for the file's `Device type` plus the UID. Empty: `draw_alert` "No saved tags yet. Use Read, or copy .nfc files to ~/.flint/nfc." | `▲▼`, `OK` open, `BACK` up, `F2` delete |
| File view | `StatsGrid` (Device type · UID · ATQA/SAK · "Pages N/M" for Type 2 · PAN/Expiry/Cardholder for flint's EMV extension); NDEF decoded as in Read. `ButtonPad`: **Write** / **Rename** / **Delete** — when Write does not apply (Classic/DESFire/generic), the button is replaced in the pad by a short `draw_alert` reason, not hidden silently | `OK` runs the action, `BACK` back to browser |

### Write

Three real phases — `StepTracker`: **Build → Place → Result**.

| State | Visual | Keys |
|---|---|---|
| Build | `StepTracker` on "Build"; the NDEF record builder (URL/Text/vCard, moved from `nfc_ndef_writer.py`) | `OK` next, `BACK` cancel |
| Place | `StepTracker` on "Place"; `CardGlyph(found=False)` + an outward-facing `RadarPulse` (writing, not listening); "Place a blank tag" | `BACK` cancel |
| Writing | `ProgressBar` driven by pages confirmed via read-back (N of M), never a frozen "Writing…" | `BACK` cancel (a partial write is reported, not hidden) |
| Result | `StepTracker` on "Result"; success: `CardGlyph(found=True)` + "Written ✓" + (from Home only) an offer to Save as `.nfc`; failure: `draw_alert` with the exact reason (capacity, locked tag, a page that failed read-back verification) | `OK` confirm/save, `BACK` to Home |

## Error handling

- HAL exceptions during scan/APDU/write become a one-line notice; the screen returns to its
  previous state, same as today's tools.
- Errors never crash the tool; every worker body is wrapped and errors are posted back to the
  main thread through the tool's lock.
- Workers are orphaned through a generation counter (`_gen`), as in the IR and Sub-GHz tools.

## Testing

Automated (mock HAL, `make test`):

- `_nfcfile`: round-trip of all 5 real device types, with fixtures from real Flipper/Momentum
  `.nfc` files; unknown fields preserved; Mifare Classic `??` blocks preserved; flint's EMV
  extension (distinct `Filetype:`, extra fields) round-trips and is never confused with the
  standard format; malformed input raises `NfcFileError`.
- `_library`: safe names, path-traversal rejection, rename collision, delete — same case set as
  `tools/ir/_library.py`'s tests.
- Full Type 2 page dump: page count from GET_VERSION's storage-size byte; the fixed-table
  fallback for tags without GET_VERSION; a tag covered by neither returns a partial dump marked
  `"pages_complete": False`, never invented data. `MockNfcHAL` gains a Type 2 tag whose memory is
  larger than its NDEF area to exercise this.
- Write flow: build → write → read-back verification (already implemented); capacity/lock/
  verification failures each produce a distinct, specific message.
- Tool contract: `init` < 16 ms, `deinit` idempotent, workers orphaned after `deinit`.
- `nfc_scan.py`/`nfc_ndef_writer.py` tests are removed or ported into the new tool's tests; their
  loot-JSON save tests are removed, not ported (the feature is gone).
- `emv_read.py`: `_save_result` test updated to assert a `.nfc` file (EMV extension) is written
  instead of a loot JSON file.
- `make lint` clean; `ui-review` over every rendered state (Home; Read in each phase; Saved empty/
  browser/file view; Write in each `StepTracker` phase).

On device (needs real tags, run by the user):

1. Full page dump against a real NTAG/Ultralight tag — first proof the READ loop covers the
   whole memory without corrupting the Capability Container or hanging on a tag with no
   GET_VERSION support.
2. RATS/APDU against a real DESFire/EMV/NTAG 4xx tag — first real validation of this path (fake
   chip only until now).
3. Type 2 WRITE against a real blank tag — first real validation of this path (fake chip only
   until now); confirm the read-back verification actually catches a failed write.
4. A `.nfc` file captured on a real Flipper or Momentum opens in Saved and, if Type 2, writes back
   to a blank tag.
5. A `.nfc` file saved by flint (standard type) is copied to a real Flipper/Momentum and opens
   without error; the EMV extension's distinct `Filetype:` is confirmed to not confuse their
   parser.

If on-device testing fails, the HAL/driver layer is the suspect, not the UI — same rule as the
Sub-GHz design for its own unvalidated radio path.
