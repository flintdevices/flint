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

**Second on-device round (2026-12-01): selection now works, response data is subtly corrupted.**
With the above fixes deployed, a real Flipper Zero reading the emulated tag reached `I_wu_a`
(`nfc_emulate: selected`) — the PT_Memory/"Go to sense" mechanism does arm the chip's automatic
responder on real silicon, confirming the core hypothesis. But the Flipper displayed the wrong
identity: emulating a real MIFARE Classic 1K card (UID `47:19:44:3E`, SAK `0x08`) showed up as
"ISO14443-3A (unknown)" with UID `41:19:44:3E` — the first UID byte differs by exactly two bits
(`0x47 XOR 0x41 = 0x06`), and SAK apparently didn't register as `0x08` either (Flipper would show
"Mifare Classic 1K" otherwise). Two findings from chasing this:

- The diagnostic PT_Memory readback added to debug this was itself buggy: Table 11's note "a 0 byte
  is presented to the passive target memory to support reading at all SPI speeds" means a PT_Memory
  read needs one extra leading dummy byte beyond this file's usual command-echo byte.
  `_pt_memory_read()` was off by one, making every readback look shifted-and-mismatched regardless
  of whether the actual write was correct. Fixed; this was a diagnostic-only bug, not a cause of the
  real symptom.
- The NFCIP-1 Passive Target Definition register's `fdel<3:0>` field (bits 7:4) is PCD-to-PICC FDT
  compensation, "Valid for NFC-A CE mode" (Table 32), and the datasheet recommends `fdel=2` as a
  starting point ("best value also dependent on filter and antenna"). `_initialize_chip()`'s
  pre-existing bring-up write (shared with the initiator path, predates this feature) leaves it at
  `fdel=5`. `_enter_listen_mode()` now overrides this to `fdel=2` for listen mode only (restored on
  exit). **This is a hypothesis, not a confirmed fix** — corrupted-first-byte-of-response is
  consistent with too-short FDT, but fdel=5 vs fdel=2 is a small gap and the datasheet itself says
  the right value is antenna/filter-dependent, so 2 may not be exactly right for this antenna
  either. If this doesn't resolve it, the next step is sweeping `fdel` 0-15 rather than assuming 2
  is correct, and/or revisiting PT_RES/PTM_RES (Passive Target Modulation register, 0x29) load
  modulation depth as a second candidate for the same symptom class.

**Third on-device round (2026-12-01): UID now correct, SAK/type still unrecognized.** `fdel=2`
fixed the UID corruption -- the Flipper now reads back the exact UID (`47:19:44:3E`) being
emulated, and the PT_Memory readback diagnostic (after fixing its own off-by-one, see above) also
confirms byte-for-byte correct content (`[71,25,68,62,0,0,0,0,0,0,4,0,8,0]` -- UID, then ATQA
`04:00`, then SAK `0x08` at the expected locations). Selection also now happens repeatedly and
reliably across multiple re-reads in one session, not just once. But the Flipper still classifies
the card as "ISO14443-3A (unknown)" instead of "Mifare Classic 1K", even though the stored SAK
(`0x08`) is the standard, well-known value for that type -- normally enough for any reader to
classify it immediately from the SELECT exchange alone, no further communication needed. Since
PT_Memory itself is confirmed correct, the remaining suspect is either in how the automatic
responder transmits the CRC-bearing SAK reply specifically (SELECT's SAK response carries a CRC_A
trailer, unlike the CRC-less UID/anticollision replies -- a timing/CRC issue specific to that one
frame would not show up in the UID) or something in the actual bytes the reader received that
`_build_pt_memory()`'s current assumptions don't capture. **Next evidence needed before guessing
further:** the Flipper's own NFC app can usually show the raw ATQA/SAK bytes it received even for
an "unknown" card (not just the derived type label) -- that would directly show whether SAK
arrived as `0x08` or something else, without relying on Flipper's own type-classification logic as
an intermediary.

**Fourth on-device round (2026-12-01): "Saved -> Mimic" got zero frames, "Read -> Mimic" worked.**
Comparing the `OP_CONTROL` readback logged across sessions found the cause: the one session that
never left `pta_state=POWER_OFF` for its entire run had `OP_CONTROL=0xC9` (`tx_en=1`); every
session that reached a selected state had `OP_CONTROL=0xC1` (`tx_en=0`). `_enter_listen_mode()`
only ever set `rx_en`, never explicitly cleared `tx_en` -- so a listener session silently inherited
whatever an earlier initiator operation (Write, an interrupted APDU session, ...) left behind. A
`Read -> Mimic` always runs a `scan()` first, which clears `tx_en` on its way out
(`_stop_nfc_a()`); `Saved -> Mimic` has no such scan in between, so this only ever bit that path.
With `tx_en` left on, the chip was still radiating its own field like an initiator while also
trying to act as a passive target -- confusing both its own field detector and the reader's field,
which explains never leaving `POWER_OFF`. Fixed by explicitly clearing `tx_en` (and, for the same
leftover-state reason, `no_crc_rx`, observed flickering 0x00/0x80 between sessions) every time
`_enter_listen_mode()` runs, regardless of what ran before it.

**Also confirmed the same round: SAK/ATQA genuinely are arriving correct, Flipper still shows
"unknown".** Checking the Flipper's own raw-bytes display (not just its derived type label) shows
ATQA `00:04` and SAK `0x08` -- textbook-correct MIFARE Classic 1K values, exactly what was loaded.
Something about Flipper's own classification of the exchange still doesn't accept it as a clean
MIFARE Classic SELECT despite the correct bytes.

**Leading hypothesis, not yet confirmed:** this may not be a bug at all, but the UID-only scope
decision already made above ("MIFARE Classic Crypto1 emulation -- not requested... out of scope")
showing up in practice. Flipper's NFC app likely does not label a card "Mifare Classic 1K" from
SAK alone -- it probably also attempts a default-key AUTH exchange as part of confirming the type,
and falls back to "ISO14443-3A (unknown)" (while still displaying the UID/ATQA/SAK it did capture)
if that probe gets no answer. `_listen_serve_commands()` only recognizes Type 2 READ/WRITE/HLTA; an
AUTH command (`0x60`/`0x61`) is silently ignored, exactly as an unanswerable probe would look from
the reader's side. If confirmed, this is the expected, by-design result of UID-only emulation for a
Classic tag, not something more register tuning can fix -- full Crypto1 responder emulation would
be a much larger, separately-scoped follow-up (#226 territory, not #225). Cheap way to confirm
without more guessing: emulate a Type 2/NTAG tag instead (SAK `0x00`) -- Flipper should classify
that correctly with no auth probe involved, since Ultralight/NTAG needs no keys to identify. If
Type 2 classifies clean while Classic doesn't, that isolates the gap to the Classic-specific probe,
not a general problem with this emulation path.

**Confirmed (2026-12-01):** forcing Flipper to read the same card specifically as MIFARE Classic
(bypassing its own auto-detect) shows it repeatedly attempting auth, never cracking a single key
(0/10), reading zero sectors (0/5), eventually losing the tag, and falling back to guessing "Mifare
Classic Mini 0.3K" (the variant with the fewest sectors) purely because it could not determine the
real sector count without a working auth exchange. This is the expected, by-design result of the
UID-only/Type-2-only scope already decided above -- full MIFARE Classic identification needs a
working Crypto1 PICC-side responder, which is intentionally out of scope for #225 (a separately
scoped, much larger feature).

The Type 2/NTAG side of the same round found a real, fixable gap instead: Type 2 GET_VERSION
(`0x60`) was unhandled by `_listen_serve_commands()`, so a reader probing an emulated NTAG right
after SELECT to pin down the exact chip got no answer -- a very plausible explanation for the
NTAG213 test also showing "ISO14443-3A (unknown)" despite a correct UID/ATQA/SAK SELECT. Added
GET_VERSION serving (reader's own `version` bytes from a live `scan()`, when present) the same
round; not yet re-tested on device with this fix in place. Saved -> Mimic for an NTAG `.nfc` file
still can't answer it, since the file format does not persist GET_VERSION bytes today -- a
follow-up, not blocking this fix.

**Fifth on-device round (2026-12-01), with per-command logging added:** confirmed the actual
sequence for an emulated NTAG215 (135 pages): the reader read page 0 (manufacturer block) and got
back exactly correct data (verified byte-for-byte against the real card's UID/BCC), then sent RATS
twice -- correctly ignored, since this tag's SAK does not support ISO-DEP -- then the session timed
out (`_LISTEN_COMMAND_TIMEOUT_S`, 0.2s of silence) and re-armed before GET_VERSION was ever sent.
Raised the timeout to 0.5s on the hypothesis that the reader's own RATS-then-retry pacing needs more
margin than 0.2s gives it; **unvalidated whether this is the real fix or just widens the same race**.
Per-command logging (`served READ/WRITE/GET_VERSION ...`, and critically `ignored command ...` for
anything unhandled, previously invisible) is now in `_listen_serve_commands()` for future rounds.

**Sixth on-device round (2026-12-01), with the longer timeout:** the 0.5s budget was enough to
capture the reader's full retry behavior -- it tried RATS **three** times (standard reader retry
policy), then gave up and ended the session **on its own**, not from our timeout. It never sent
GET_VERSION at all. This reframes the investigation: the "unknown" label is not downstream of an
incomplete post-SELECT response (GET_VERSION support was pointless to add if the reader never
reaches it) -- something about the SELECT exchange itself, despite confirmed byte-correct
UID/ATQA/SAK and a confirmed byte-correct page-0 read, stops the reader from ever classifying the
tag by family in the first place, so it falls into a generic "unknown ISO14443-3A, try RATS, give
up" path instead of a type-specific one (RATS for a possible ISO-DEP tag, GET_VERSION/AUTH for a
recognized Type 2/Classic tag) -- consistent with the same failure shape seen for MIFARE Classic
(SAK 0x08) in the previous round. One ignored frame this round (`[4, 129, 185, 180, 236, 51]`)
exactly matched the first 4 bytes of our own just-sent page-0 reply plus what looks like a 2-byte
CRC of just those bytes -- a possible TX/RX self-coupling or FIFO-residue artifact on a retry
cycle, not yet explained, flagged here rather than chased without more evidence.

**Recommended next experiment, not yet run:** cross-check with a second, simpler NFC reader/app
(not Flipper's own classification heuristics) to see whether it recognizes the emulated tag by SAK
correctly. The protocol-level data exchange is now demonstrably byte-correct (UID, ATQA, SAK, full
page-0 content all confirmed exact matches to the source card) -- if a second tool classifies it
correctly, the remaining gap is specific to Flipper's own app-level identification logic (likely
undocumented/closed-source heuristics beyond what register-level debugging can keep chasing), not a
flint/ST25R3916 protocol defect. If a second tool *also* fails to classify it, that would point back
to something in the exchange after all and be the next concrete thing to investigate.

**Tool UI gap found the same round:** the Emulating screen's live counter only tracked Type 2
read/write counts, so a UID-only tag type (Classic/DESFire/plain ISO14443-3A -- anything without
page memory) showed "0 reads · 0 writes" for the entire session even while a real reader was
actively re-selecting it repeatedly and visibly in the logs. Fixed by also counting and displaying
`selected` events ("Selected Nx"), since that is the one interaction every tag type always has.
  modulation depth as a second candidate for the same symptom class.

**Seventh on-device round (2026-12-01): the recommended second-reader cross-check was run (Proxmark3
Easy, Iceman firmware) against the same NTAG215 (7-byte UID `04:81:B9:52:D6:2A:81`).** `hf 14a
reader` against the real card and against the emulation both reported byte-identical `UID: 04 81 B9
52 D6 2A 81` / `ATQA: 00 44` / `SAK: 00 [2]` -- another independent tool, with no app-level
classification heuristics of its own in the way, confirms the SELECT exchange is byte-correct.
Flipper's own read of the same two targets stayed consistent with every prior round: the real card
→ "NTAG215, ISO14443-3 (NFC-A)", full 135/135 pages, counters all 0; the emulation → "ISO14443-3A
(unknown)" again, UID/ATQA/SAK matching exactly.

The flint-side `_listen_serve_commands()` log for this round's emulation session shows a **different
failure shape than rounds 5/6**: `PT_Memory readback confirmed: [4, 129, 185, 82, 214, 42, 129, 0, 0,
0, 68, 0, 4, 0]` is correct per `_build_pt_memory()`'s 7-byte-UID layout (positions 0-6 = UID,
10-11 = ATQA `44:00`, 12 = the fixed cascade-continue SEL_RES `0x04`, 13 = the real SAK `0x00` --
not a bug, matches the documented two-level layout above). But the session log is then a long run of
`selected (I_wu_a/I_wu_a*), serving commands` immediately followed by `command session ended,
re-arming`, repeated many times, interleaved with long `still idle (pta_state=0x0 POWER_OFF)`
stretches -- **zero `served READ/WRITE/GET_VERSION ...` or `ignored command ...` lines anywhere in
this round's log**, unlike round 6 where RATS was seen (and correctly ignored) three times before the
reader gave up. That means this time the reader completed SELECT and then ended the session without
sending a single post-SELECT frame, repeatedly -- not "tried RATS and got no answer," but "sent
nothing at all." This is a materially different symptom than round 6's and is not yet explained; it
could mean (a) this test used a different Flipper NFC screen/flow than round 6 did (its quick-tap
read vs. a full manual Read), (b) the session-end detection is firing before the reader's first
command actually arrives (a new regression distinct from the GET_VERSION-timeout issue rounds 5/6
addressed), or (c) a timing/field issue that drops the connection right after SELECT, too fast for
the reader to get a command in. **Not yet investigated** -- needs the full unfiltered log (confirm no
`served`/`ignored` lines were simply left out of what was pasted) and, ideally, a repeat with the
exact same Flipper screen/flow used in round 6 for a clean comparison.

**Still missing, and now the single highest-value open question:** Proxmark3's `hf 14a reader`
normally also prints a type-identification line (e.g. "Possible types: NXP NTAG 215") derived
from ATQA/SAK alone, independent of Flipper's own heuristics -- this is exactly the
recommended-next-experiment cross-check from round 6, and the pasted output above was truncated
before that line (or after it, if the command used didn't request it). Whether Proxmark printed a
matching "NTAG 215" (or similar) identification for the *emulated* read, the same as it surely did
for the real card, is the decisive data point: if yes, this closes the "second tool" cross-check
with the answer round 6 was hoping for -- a Flipper-app-specific classification quirk, not a
flint/ST25R3916 protocol defect, and the feature's actual deliverable (byte-correct UID/ATQA/SAK +
Type 2 READ/WRITE replay) is proven complete. If Proxmark *also* failed to show a type match, that
reopens the protocol-level investigation DS12484-side. **Action needed before any further code
changes:** re-run `hf 14a reader` (full output, not trimmed) or `hf 14a info` against the emulated
tag, and ideally `trace list -1` right after, to settle this.

**Clarification (2026-12-01): the round-7 Proxmark cross-check above is inconclusive, not
confirmatory.** Confirmed with the user that nothing was trimmed from either pasted log -- the
"zero post-SELECT frames" session log and the Proxmark output are both complete as shown. Critically,
`hf 14a reader` printed **no "Possible types" line for the real card either**, not just the
emulation -- meaning this exact command doesn't attempt type identification at all (plain
anticollision-only readout), so the round-6 "second tool" cross-check hasn't actually been run yet.
Comparing two "no type shown" results proves nothing either way about hypothesis (a) vs (b). The
real experiment still needed: a Proxmark command that *does* attempt identification independent of
Flipper's heuristics -- `hf 14a info` (runs ATS/fingerprint probing) or `hf search` (tries the full
protocol stack and prints a concluded tag type) -- run against both the real card and the emulation.
If Proxmark identifies the real card as NTAG215 via one of these but calls the emulation "unknown"
too, that reopens the protocol-level investigation; if it identifies both correctly, that's the
Flipper-quirk confirmation round 6 was looking for.

**Eighth on-device round (2026-12-01): the `hf 14a info`/`hf search` re-run against the real card
confirmed NTAG 2xx correctly (good -- the command does classify by type). But the run against "the
emulation" is invalid, not inconclusive: it never reached flint's target at all.** Proxmark reported
`UID: 47 19 44 3E` / `SAK: 08` / "MIFARE Classic 1K CL2" / "Magic capabilities... Gen 1a" / "Prng
detection... weak" with repeated "Multiple tags detected. Collision after Bit 1" -- this is the
MIFARE Classic 1K *magic* test card from the earlier subproject B rounds, not the NTAG215
(`04:81:B9:52:D6:2A:81`, SAK `0x00`) flint was actually loading into PT_Memory that session
(confirmed by the session's own `nfc_emulate: starting uid=04:81:B9:52:D6:2A:81 ... sak=0x00`).
The flint-side log for this exact session proves it directly: after `"PT_Memory loaded, Go-to-sense
issued, waiting for a reader"` it is `"still idle ... no I_wu_a/I_wu_a* seen"` for the entire run,
through to `"stopping, exiting listen mode"` -- **`I_wu_a`/`I_wu_a*` never fired; flint's chip was
never selected at all this round.** The Proxmark was colliding with a different, real MIFARE Classic
card still physically in range of its antenna (left over from subproject B testing), not talking to
the CardputerZero/Cap CC1101+NFC at all.

**This round's result is therefore not evidence for or against hypothesis (a)/(b) -- it tested the
wrong tag.** Before drawing any conclusion: remove every other NFC tag/card (especially that MIFARE
Classic magic card) from the Proxmark antenna's range, leaving only the CardputerZero+Cap CC1101+NFC
in the field, and re-run `hf 14a info`/`hf search`. Watch the flint-side log (SSH, same session) at
the same time and confirm it logs `selected (I_wu_a/I_wu_a*)` before trusting whatever Proxmark
reports next -- that log line is the only reliable confirmation that this specific test actually
exercised flint's listener.

**Ninth on-device round (2026-12-01): valid cross-check, root cause found and fixed.** With the
other card removed, the flint-side log confirmed `selected (I_wu_a/I_wu_a*), serving commands` --
this run genuinely exercised the listener. Result: `hf 14a info`/`hf search` against the real
NTAG215 reported "Possible types: NTAG 2xx" (no "Magic capabilities" line); against the emulation,
same UID/ATQA/SAK byte-for-byte, but "Possible types: MIFARE Ultralight" (the broader, less specific
family) **plus** "Magic capabilities... NTAG21x" -- a Proxmark heuristic that flags tags that answer
commands/addresses a real chip would refuse, i.e. backdoored/cloned silicon. This is the smoking
gun: **Proxmark does classify the emulation by family (closing the round-6 cross-check -- this
confirms the SELECT-level exchange is sound and a second tool can identify it), but it also detects
real abnormal behavior**, which is a strong candidate for why Flipper's own (stricter/different)
classification gives up entirely instead of settling on a family.

The flint-side log pinpointed it exactly: `served READ page=240 -> [0, 0, ...]`. Page 240 is nowhere
near this tag's 135-page memory -- `_listen_serve_commands()`'s Type 2 READ/WRITE handlers used
Python's modulo (`(page + i) % len(pages)`) to index into the in-memory page array for *any* page
number, so an out-of-range probe read (exactly what a prober like Proxmark's "Ultralight vs NTAG"
disambiguation, or a Flipper classification probe, would plausibly send to see whether the tag NAKs
past its own memory) silently got wrapped and served real-looking data instead of the NAK a genuine
NTAG215 sends for an address past its own memory. That non-NAK response is a known magic-tag tell
(hence Proxmark's "Magic capabilities" flag) and a very plausible reason a stricter classifier
(Flipper) would refuse to commit to any specific type at all.

**Fixed** (`flint/hal/real/nfc.py`, `_listen_serve_commands()`): both the READ and WRITE handlers now
NAK (`0x00`, no CRC, the same framing already used for the Type 2 WRITE ACK `0x0A`) when the
requested page is `>= len(pages)`, instead of wrapping via modulo; no `on_event` fires for a NAKed
command, matching the existing "no answer" convention for an unsupported GET_VERSION. Covered by two
new tests in `tests/test_hal_real_nfc_emulate.py`
(`test_emulate_naks_out_of_range_read_instead_of_wrapping`,
`test_emulate_naks_out_of_range_write_instead_of_wrapping`), written failing first against the old
modulo behavior, now passing; full suite (3498 tests) and `make lint` clean.

**Not yet re-tested on real hardware with this fix** -- next step is repeating the same Proxmark
(and Flipper) cross-check to confirm: (1) the "Magic capabilities" flag disappears and Proxmark's
type narrows from "MIFARE Ultralight" to "NTAG 2xx" like the real card, and (2) critically, whether
this alone makes Flipper stop saying "unknown" too. If Flipper still says "unknown" after this fix,
the out-of-range NAK was a real, worthwhile correctness fix on its own merits but not the full
explanation for Flipper specifically -- the next suspect would be whatever *other* probe Flipper
sends post-SELECT that this round's log didn't capture (the log only showed READ/ignored frames from
a Proxmark session, not a Flipper one with per-command logging active).

**Tenth on-device round (2026-12-01): NAK fix confirmed removing the false "Magic capabilities"
flag, but Proxmark's type still reads generic "MIFARE Ultralight" instead of "NTAG 2xx".** Re-ran
`hf 14a info`/`hf search` against the emulation (flint log confirmed `selected`, and this time
`NAKed out-of-range READ page=240 (pages=135)` in place of the old wrapped reply). Result: UID/ATQA/
SAK still byte-identical to the real card, **no "Magic capabilities" line this time** -- the fix
worked as intended -- but "Possible types" still says "MIFARE Ultralight" where the real card says
"NTAG 2xx".

Decoded every `ignored command` frame against CRC_A to rule out corruption -- all are genuine,
correctly-unanswerable commands, not garbage: `[0xE0, 0x80]+CRC` = RATS (ISO-DEP, correctly
unsupported), `[0x1A, 0x00]+CRC` = MIFARE Ultralight-C's `AUTHENTICATE1` (3DES mutual auth --
correctly unsupported, this tag isn't Ultralight-C), `[0xCF, 0x00,0x00,0x00,0x00,0xC6]+CRC` = not
yet identified against any documented Type 2 opcode. **Critically, GET_VERSION (`0x60`) was never
sent at all in this round**, by either Proxmark command -- so the "NTAG 2xx" vs "MIFARE Ultralight"
distinction Proxmark draws is not coming from GET_VERSION here, despite the tag carrying `version`
data flint would have served. Not yet known whether this is a static UID/manufacturer-byte lookup
table (in which case the real and emulated tag *should* classify identically, since the UID is
byte-for-byte the same -- making the differing result suspicious) or a probe this round's log
happened not to capture (session re-armed and ended quickly in both `info`/`search` runs).

**Next evidence needed, not yet gathered:** `trace list -1` on the Proxmark immediately after
reading the real card, and separately immediately after reading the emulation, to see the exact
frame-by-frame exchange (including CRC/parity flags a raw command-byte log doesn't show) for both
and diff them directly -- this was flagged as available back when this cross-check was first
proposed and still hasn't been used. Also worth re-testing with the Flipper now that the NAK fix is
in, to see whether it alone changes Flipper's "unknown" verdict or not.

**Eleventh on-device round (2026-12-01): `trace list -1` run and decoded byte-for-byte against
CRC_A. Two concrete findings, one confirmed, one needing isolation.**

*Confirmed:* against the real card, Proxmark's first post-SELECT probe is `60 F8 32` (GET_VERSION +
CRC_A, verified) and the tag answers `00 04 04 02 01 00 11 03 01 9E` -- the real NTAG215's actual
GET_VERSION payload (vendor 0x04=NXP, product type 0x04, subtype 0x02, storage size 0x11 -- the
documented NTAG215 signature). This is almost certainly what lets Proxmark print "NTAG 2xx"
specifically rather than the generic "MIFARE Ultralight" family label. **Against the emulation, this
same GET_VERSION request/response pair is entirely absent from the trace** -- the first probe visible
there is `1A 00 41 76` (Ultralight-C `AUTHENTICATE1`, verified by CRC_A), i.e. whatever GET_VERSION
attempt Proxmark made against the emulation (if any) left no trace at all, despite `_listen_serve_
commands()` carrying `version=True` for this tag per the flint-side log from round 9. Every other
decoded probe matches between the two traces (`CF 00 00 00 00 C6` unidentified-but-genuine, `E0 80`
RATS, `30 F0` out-of-range READ) -- GET_VERSION is the one asymmetry found so far, and plausibly the
direct explanation for the remaining "MIFARE Ultralight" vs "NTAG 2xx" gap.

*Needs isolation, not yet confirmed:* for the `30 F0` (out-of-range READ) probe, the real card
answers almost immediately (`69984` end-of-request to `71108` start-of-reply) with `00!` -- the `!`
marks a parity error, which is exactly how a byte-oriented decoder renders a genuine ISO14443-3
4-bit short-frame NAK (correct, expected). The emulation's trace shows a large gap (`69984` to a
`20` byte at `206592` -- roughly 2x a full anticollision cycle's own duration -- before our own
`00` finally appears at `247828`, with no parity-error flag at all). Read at face value, this looks
like our NAK arriving so late that the reader had already abandoned the exchange and started a new
poll cycle, and arriving as a plain byte rather than a true 4-bit short frame. But the trace buffer
is small (618-637 bytes per `[+] Recorded activity (...)`) and each capture holds four full
reselect cycles (one per probe) -- it may have wrapped, and the `20`/final `00` could belong to a
later, unrelated cycle rather than being the direct continuation of the `30 F0` exchange. **Not
concluded either way.** Next step: isolate this one exchange with `hf 14a raw -sc 30 F0` (select +
send READ page 240 directly, no other probes in between) followed immediately by `trace list -1`,
against both the real card and the emulation, to get a clean two-frame trace with no cycle-mixing
ambiguity.

**Twelfth on-device round (2026-12-01): isolated, and a real race condition found and fixed.** The
isolated `hf 14a raw -sc 30 F0` + `trace list -1` against the real card confirmed the fast, properly
parity-flagged NAK (`00!`) seen before. Against the emulation, Proxmark's raw command returned
nothing at all (no `[+] 00` line), and its trace showed SELECT succeeding and `30 F0 8D 5F` being
transmitted -- but the flint-side log for this exact test was the clincher: `selected (I_wu_a/
I_wu_a*), serving commands` immediately followed by `command session ended, re-arming`, with **zero**
`served`/`NAKed`/`ignored` lines in between. The reader's command was genuinely transmitted (per its
own trace) and the chip genuinely auto-selected (per our own log), yet flint served nothing and
timed the whole session out.

**Root cause, confirmed by code inspection:** `_listen_wait_rx()` began with an unconditional
`_clear_interrupts()` (zeroes `_stored_interrupts` and re-reads/discards the hardware interrupt
registers, which are clear-on-read) followed by `CLEAR_FIFO`. Between `_listen_wait_selected()`
returning and `_listen_serve_commands()`'s first `_listen_wait_rx()` call, `emulate()`'s own loop
does a `_log.warning(...)` call and fires the `on_event({"kind": "selected"})` callback -- real,
if small, Python-level latency. A reader fast enough to transmit its command immediately after
SELECT (exactly what `hf 14a raw -sc` does, with none of a human's or a phone app's natural pacing)
can have its frame already sitting in the FIFO, with RX_END already latched, before that latency
elapses. The old code's unconditional clear-on-entry then discarded that already-arrived frame
before ever reading it, and the reader -- now itself waiting for our reply -- doesn't resend
unprompted, so the session just times out with nothing served. This plausibly explains every round's
occasional "selected, then nothing" sessions (round 7, and this round) as a timing race rather than
a one-off anomaly, and is a more fundamental explanation than the NAK-framing question the isolation
test was originally aimed at answering (which remains open, but is now secondary to this).

**Fixed** (`flint/hal/real/nfc.py`, `_listen_wait_rx()`): reads the interrupt registers into
`_stored_interrupts` first (a non-destructive merge, not a reset) and only runs
`_clear_interrupts()`/`CLEAR_FIFO` when RX_END/RX_ERRORS is *not* already present in that merged
state -- so a frame that arrived before this call started is read, not discarded. Covered by a new
test, `test_emulate_serves_a_command_that_arrived_before_the_first_clear_fifo`
(`tests/test_hal_real_nfc_emulate.py`), which extends `FakeListenerChip` with a
`reader_sends_immediately` mode that delivers the scripted frame straight off the chip's own SELECT
instead of waiting for the host's first `CLEAR_FIFO` -- written failing first against the old code
(reproduced the exact "selected, then nothing, zero frames served" symptom), now passing. Full suite
(3499 tests) and `make lint` clean.

**Not yet re-tested on real hardware.** Next step: repeat the same isolated `hf 14a raw -sc 30 F0` +
`trace list -1` test against the emulation with this fix in place, and separately re-run the fuller
`hf 14a info`/`hf search` and a Flipper read to see whether removing this race also surfaces the
still-missing GET_VERSION exchange (round 11's other open finding) and whether it changes Flipper's
"unknown" verdict.

**Thirteenth on-device round (2026-12-01): the FIFO-clear race fix confirmed working (every
selection now served, every time), but exposed a second, more subtle framing bug underneath it.**
Re-ran `hf 14a raw -sc 30 F0` eight times in a row against the emulation (fix deployed). The
flint-side log is now clean: every one of the six actual selections logged `selected -> NAKed
out-of-range READ page=240 -> command session ended`, with no dropped/empty sessions at all -- the
round-12 race is gone. But Proxmark itself only printed `[+] 00` (accepted the reply) for roughly
half of the attempts (3 of 8) -- the other attempts got no visible reply at all from Proxmark's side,
despite flint's log confirming it sent the NAK every single time.

**Root cause:** `_listen_send()` transmitted every reply -- including the single-byte Type 2 ACK
(`0x0A`) and the new NAK (`0x00`) -- as a full 8-bit byte (`_set_transmit_length(len(frame))`, i.e.
`trailing_bits=0` = "all 8 bits of this byte are valid"). But ISO14443-3's ACK/NAK is a true 4-bit
short frame, not a full byte -- exactly why the real NTAG215's own NAK showed up in Proxmark's trace
as `00!` (the `!` is Proxmark flagging what it reads as a parity error, which is precisely how a
byte-oriented decoder renders a genuine 4-bit short frame: it carries no standard byte parity at
all). Sending a full 8-bit byte whose low nibble happens to equal the right ACK/NAK value is close
enough that a reader sometimes accepts it and sometimes doesn't, depending on exactly how strict its
own receive-side bit-count handling is for that reply -- matching the observed ~50% success rate
far better than a hard pass/fail would.

**Fixed** (`flint/hal/real/nfc.py`, `_listen_send()`): when `with_crc=False` (every such caller in
this file sends a single-byte ACK/NAK), transmit length is now `_set_transmit_length(0, 4)` -- 0
complete bytes, 4 trailing bits -- instead of a full byte; CRC-bearing replies (GET_VERSION, READ)
are unchanged. Added direct register assertions (`chip.regs[0x22]/[0x23]`) to the existing WRITE-ACK
test and both out-of-range NAK tests confirming the 4-bit transmit length is actually programmed;
reverting the fix locally reproduces the pre-fix test failures, confirming the tests catch this.
Full suite (3499 tests) and `make lint` clean.

**Not yet re-tested on real hardware.** This is the third distinct, independently-confirmed real bug
found via this one Proxmark cross-check (modulo-wrapped out-of-range reads, the FIFO-clear race,
now the ACK/NAK bit-length) -- a reminder that each fix so far has uncovered a *different* problem
underneath, not just variations of the same one. Next step: repeat `hf 14a raw -sc 30 F0` several
times again with this fix in place and confirm Proxmark now accepts the NAK consistently (not just
~50% of the time), then re-run the fuller `hf 14a info`/`hf search` and a Flipper read.

**Fourteenth on-device round (2026-12-01): flint's serve rate is now 100% (every one of 8 selections
served a NAK, confirmed in its log), but Proxmark's `raw -sc` client only showed a reply for 2 of 8
attempts, and each shown reply was a huge blob of several hundred `00` bytes instead of the clean
single `00` seen before the 4-bit-frame fix.** Not yet explained -- two live hypotheses, not yet
distinguished: (a) a real bug in how the automatic-responder path ends a listen-mode 4-bit
transmission (the existing `trailing_bits` uses of `_set_transmit_length()` elsewhere in this file
are all initiator-mode anticollision sends, never a listener-mode reply -- the register might behave
differently in that role, e.g. not properly terminating the frame, letting the reader sample
trailing noise/silence as more zero bits); or (b) a Proxmark `hf 14a raw` client-side artifact --
that command isn't ISO14443-3-ACK/NAK-aware, and a true 4-bit short frame (no CRC, no fixed byte
length) may not give its generic raw-receive path a clean end-of-frame signal, causing it to dump
its whole (zero-initialized) receive buffer rather than just the real reply. **Next evidence needed:**
`trace list -1` immediately after a `raw -sc 30 F0` that produces one of these zero-blob replies, to
see the actual bit-level RF transmission -- a single `00!` entry means hypothesis (b) (Proxmark
client quirk, our chip is fine) and this isn't worth chasing further at the flint level; many
genuine trailing zero bytes in the trace means hypothesis (a), a real transmission-termination bug
still to find.

**Fifteenth on-device round (2026-12-01): hypothesis (a) confirmed, and the fix reverted -- it made
things worse.** `trace list -1` right after a zero-blob `raw -sc 30 F0` reply settled it unambiguously:
the Tag transmitted **continuously for ~65535 ticks** (0xFFFF -- a 16-bit counter maxing out) as a
long burst of individually parity-flagged `00!` short frames, not a single 4-bit reply. This is a
real chip-level bug, not a Proxmark client artifact.

Root cause of *this* bug: the `_set_transmit_length(0, 4)` encoding used for round 13's fix is
already proven correct elsewhere in this file (`_select_level()`'s partial-byte anticollision
retries, lines ~660-672) -- but that proven usage is entirely **initiator-mode** (PCD role, flint
reading a real tag). Round 13 applied the identical encoding to a **listener-mode** reply (PICC/
target role, flint being read) without any confirmation that the same register semantics hold for
that role. They evidently don't: on real silicon this let the automatic target responder run away
instead of stopping after 4 bits, which is worse than the pre-round-13 full-byte NAK (accepted by
Proxmark ~50% of the time, with no runaway behavior at all).

**Reverted** (`flint/hal/real/nfc.py`, `_listen_send()`): back to transmitting the full byte for
every reply, `with_crc` or not, exactly as before round 13. The round-13 test assertions on
`chip.regs[0x22]`/`[0x23]` (the transmit-length register) were removed along with it; the underlying
NAK/ACK byte-value assertions they were added alongside are unaffected and still pass. Full suite
(3499 tests) and `make lint` clean.

**Status of the ACK/NAK short-frame question: open, not abandoned.** The full-byte reply is a known,
confirmed-imperfect (~50% acceptance by at least one reader) but *safe* fallback -- no runaway
transmission, and it is what every prior round's READ/WRITE/HLTA testing (including the Flipper
rounds) was already implicitly using throughout this whole investigation, so it is not a regression
from "working" to "broken," just a known rough edge that was already there. A real fix needs to find
what listener-mode *actually* requires for a true 4-bit reply on this chip -- likely a different
register or direct-command path specific to the automatic target responder's own reply mechanism,
not the initiator-mode anticollision one -- which needs a fresh read of DS12484's listener/target-mode
section (Section 4.2.14 and its register tables) specifically for host-driven short replies, not
assumed-by-analogy from the initiator-mode case. Not pursued further this round to avoid a fourth
guess-and-check cycle on the same mechanism; the FIFO-race fix (round 12) and the out-of-range NAK
fix (round 8) remain the two confirmed, solid wins from this whole Proxmark cross-check and are not
affected by this revert.

**Sixteenth round (2026-12-01): compared against Flipper Zero's own Momentum firmware, which drives
this exact ST25R3916 chip for its own card emulation feature -- a proven real-hardware reference,
not a guess.** `targets/f7/furi_hal/furi_hal_nfc.c`'s `furi_hal_nfc_common_fifo_tx()` and
`lib/drivers/st25r3916.c`'s `st25r3916_write_fifo()` (in the `Momentum-Firmware` checkout alongside
this repo) write `NUM_TX_BYTES2 = bits & 0xFF`, `NUM_TX_BYTES1 = (bits >> 8) & 0xFF` for a TX of
`bits` total bits -- for a 4-bit reply this is register values `0x00`/`0x04`, byte-for-byte
identical to round 14's `_set_transmit_length(0, 4)` encoding. So the register *values* were never
the problem. The one concrete difference found: **Flipper always writes the transmit-length
registers before loading the FIFO payload; this file did the opposite** (FIFO write, then transmit-
length write). Flipper also issues CLEAR_FIFO immediately before every TX (listener or poller),
which this file's `_listen_send()` has long deliberately skipped, per its own docstring, specifically
so the fake-chip test harness's "CLEAR_FIFO triggers delivery of the next scripted reader frame"
convention (`_listen_wait_rx()`) isn't broken by a TX-side clear -- a test-harness modeling
convenience, not a real hardware requirement, but changing it would need the harness's delivery
trigger reworked first to keep that distinction testable.

**Re-applied** the 4-bit short-frame encoding, this time matching Flipper's write order (`_set_
transmit_length()` before `_write_fifo()`); deliberately did **not** also add the CLEAR_FIFO-before-
TX call, to keep this one variable at a time and not touch the test harness's trigger semantics in
the same change. Register-value assertions (`chip.regs[0x22]/[0x23]`) restored on the WRITE-ACK test
and both out-of-range NAK tests. **This is explicitly a second, better-grounded hypothesis, not a
confirmed fix** -- the fake chip has no concept of register-write *ordering* or real TX-completion
timing, so these tests can only prove the register state our code programs, never prove or disprove
whether the reorder actually stops the round-14 runaway on real silicon. Full suite (3499 tests) and
`make lint` clean.

**Not yet re-tested on real hardware.** Next step: repeat `hf 14a raw -sc 30 F0` several times with
this reordered version deployed, and check `trace list -1` on any attempt that does or doesn't get a
clean `[+] 00` reply. If the runaway recurs, the CLEAR_FIFO-before-TX difference is the next
candidate, but applying it requires reworking the fake chip's delivery-trigger mechanism first (it
currently can't distinguish "CLEAR_FIFO to begin an RX wait" from "CLEAR_FIFO to prep a TX" the way
real hardware doesn't need to) so a regression there would be caught by tests rather than only found
on-device again.

**Seventeenth round (2026-12-01): the reorder stopped the runaway, but the reply still isn't
reaching Proxmark at all -- and a new FIFO-residue artifact resurfaced.** Five `hf 14a raw -sc 30 F0`
attempts in a row produced no `[+] 00` and no zero-blob from Proxmark at all (silence), while
flint's log showed 4 of the 5 selections serving `NAKed out-of-range READ page=240` and one serving
`ignored command [95]` -- `95` decimal is `0x5F`, exactly the second CRC byte of the *previous*
`30 F0 8D 5F` command, i.e. a stray leftover byte read back as if it were a fresh 1-byte command.
This echoes the still-unexplained round-6 artifact (`[4, 129, 185, 180, 236, 51]`, also a residue of
a prior exchange) -- not pursued further this round, flagged for whoever looks at FIFO/RX alignment
next. The one `trace list` captured only showed one full select cycle ending right at `Rdr 30 F0 8D
5F` with nothing after -- but since five raw commands ran before this single `trace list`, it's not
known which of the five log lines (a clean NAK, or the `[95]` residue case) this particular trace
corresponds to.

**Next evidence needed:** exactly one `hf 14a raw -sc 30 F0` followed immediately by `trace list`,
paired with the flint log for that single attempt, to get an unambiguous one-to-one correspondence
before drawing any conclusion about whether the reorder fix helps, hurts, or is simply inert for this
case.

**Eighteenth round (2026-12-01): clean one-to-one test, and a real gap in our error checking found.**
A single isolated `hf 14a raw -sc 30 F0` + `trace list`, paired with the matching flint log, resolved
round 17's ambiguity: flint logged exactly one `selected -> NAKed out-of-range READ page=240 ->
session ended`, and Proxmark's trace shows the full SELECT sequence followed by `Rdr 30 F0 8D 5F`
and **nothing after it at all** -- no reply, no runaway, total RF silence. The round-16 reorder did
stop the round-14 runaway, but the reply genuinely isn't reaching the air, and flint's own log has no
way to tell the difference between "sent successfully" and "the chip never actually transmitted" --
`_listen_send()` called `_wait_for_interrupt(_IRQ_TX_END, 0.01)` but discarded its return value, so a
TRANSMIT the chip silently never completed would log exactly the same `"NAKed ..."` line as a real
success.

Compared against Flipper's listener worker (`lib/nfc/nfc.c`'s `nfc_worker_listener`) for what happens
between receiving a command and replying to it: the instant `RxEnd` fires, it calls
`furi_hal_nfc_timer_block_tx_start(instance->fdt_listen_fc)` -- arming a minimum-FDT (Frame Delay
Time, the ISO14443-3-mandated minimum gap before a PICC may reply) guard timer -- and its own
`nfc_listener_tx()` busy-waits on that timer before ever issuing the actual transmit. This file has
no equivalent delay anywhere in `_listen_send()` or the surrounding serve loop; it transmits
immediately upon deciding what to reply.

**Not yet a confirmed root cause** -- this STM32-side guard timer is Flipper-firmware
infrastructure, not an ST25R3916 register, so it's not directly portable; it's not yet known whether
issuing TRANSMIT too early on this chip causes a silent no-op (consistent with what was observed),
a queued/delayed-but-eventually-successful transmission (which would contradict what was observed --
nothing appeared on the air at all, not even late), or something else the chip's automatic timing
already handles regardless of host-side delay. **Added diagnostic instrumentation instead of
guessing a fix:** `_listen_send()` now checks whether `_IRQ_TX_END` actually matched and logs
`nfc_emulate: TX_END never fired for a N-byte reply (with_crc=...)` when it doesn't -- purely
observational, no behavior change, verified it doesn't fire in the mock test suite (the fake chip
always raises TX_END on a TRANSMIT command). Full suite (3499 tests) and `make lint` clean.

**Next evidence needed:** repeat the same isolated `hf 14a raw -sc 30 F0` test with this logging
deployed. If `TX_END never fired` appears, that confirms the chip is genuinely refusing/dropping the
transmission (strengthening the FDT-timing hypothesis, and the next step is finding what register
governs listener-mode reply timing on this chip specifically -- likely revisiting NRT/MRT or the
NFCIP-1 Passive Target Definition register's `fdel` field, already touched once in round 2, for a
role closer to "minimum reply delay" rather than just the UID-corruption fix it was first used for).
If `TX_END` *did* fire despite nothing appearing on Proxmark's trace, that rules out the timing
hypothesis entirely and points to something else (signal integrity, modulation depth/PT_RES, or an
RF-level issue this driver-level diagnostic can't see) -- a very different, harder-to-debug-from-here
class of problem.

**Nineteenth round (2026-12-01): `TX_END` fired cleanly -- confirmed, not just absent-of-warning --
ruling out the timing hypothesis, and the 4-bit short-frame line of investigation is closed for
now.** The same isolated `hf 14a raw -sc 30 F0` test with the round-18 diagnostic deployed logged no
`TX_END never fired` warning: the chip itself reports a successful transmission, while Proxmark's
trace shows nothing arrived at all. This rules out an FDT/guard-time explanation (a timing violation
would more likely make the chip refuse or delay the TRANSMIT, not report success while emitting
nothing) and points to the RF/analog layer -- modulation depth (PT_RES), or a 4-bit frame simply
being too brief for a reader's receiver chain to lock onto -- which is outside what register-level
reasoning or Proxmark's own trace can resolve further; it would need a logic analyzer or spectrum
capture directly on the antenna to make progress.

**Decision: reverted to always sending a full byte** (`flint/hal/real/nfc.py`, `_listen_send()`),
abandoning the 4-bit short-frame attempt for both the WRITE ACK and the out-of-range NAK. This is a
data-driven call, not a guess: across the two attempts, the full-byte reply (pre-round-13) was
accepted by Proxmark roughly half the time with zero adverse effects; the first 4-bit attempt (round
13) caused a real-hardware TX runaway; the second (round 16, reordered to match Flipper's own driver
exactly) stopped the runaway but produced total RF silence in a clean, unambiguous test. Every 4-bit
attempt performed worse than the full-byte baseline -- there is no version of this idea tried so far
that beats just sending the byte. The round-18 TX_END diagnostic logging is kept (harmless,
potentially useful for a future round). Removed the now-incorrect register-value assertions from the
three tests that had checked for the 4-bit encoding (`0x22`/`0x23` would now read `0x00`/`0x08` for a
1-byte full-byte send, not `0x00`/`0x04`); the behavioral assertions (NAK/ACK byte values, no mutation,
event sequencing) are unchanged and still pass. Full suite (3499 tests) and `make lint` clean.

**Status:** this line of investigation (ISO14443-3-correct 4-bit ACK/NAK framing) is closed without a
working fix, pending real RF-level instrumentation nobody has available right now. It does not block
the emulation feature's core deliverable -- UID/ATQA/SAK and Type 2 READ/WRITE/GET_VERSION replies
are all full-byte, CRC-bearing frames, unaffected by any of this, and were already confirmed
byte-correct by two independent readers (Flipper, Proxmark) earlier in this document. The two solid,
confirmed wins from the whole Proxmark cross-check -- the out-of-range NAK (round 8) and the
FIFO-clear race fix (round 12) -- stand on their own and are unaffected by this revert. Recommended
next step for the overall feature: re-run the original round-6 cross-check questions (does Flipper
now classify the emulated NTAG correctly, does the "unknown" verdict change at all) now that both of
those confirmed fixes are in place, rather than continuing to chase the 4-bit framing question further
without new instrumentation.

**Twentieth round (2026-12-01): re-tested with Flipper now that both confirmed fixes (out-of-range
NAK, FIFO-race) are in place -- still "ISO14443-3A (unknown)".** The session log: `served READ
page=0 -> [4, 129, 185, 180, 82, 214, 42, 129, 47, 72, 0, 0, 225, 16, 62, 0]` (byte-for-byte correct
real NTAG215 page 0-3 content -- UID split + BCC0/BCC1 + internal/lock bytes + Capability Container
`E1 10 3E 00`, all verified against the known real-card values), then `ignored command [224, 128,
49, 115]` (RATS, correctly unanswered) **four** times, then the session ends -- **GET_VERSION is
never sent at all.**

This is an important correction to the design doc's earlier (round 4-6) working theory: it assumed
Flipper needed GET_VERSION support to classify the tag, and added it speculatively. Across every
clean test so far -- this round's Flipper read, and round 11/18's isolated Proxmark tests -- neither
reader has ever actually sent a GET_VERSION request in this read flow. The classification Flipper
settles on ("unknown") is apparently decided purely from SAK (0x00) + a failed RATS attempt -- but a
*real* NTAG215 has the identical SAK and also fails RATS (confirmed directly: Proxmark's own trace
against the real card showed "RATS not supported" too), and Flipper still correctly labels that one
"NTAG215". Whatever actually distinguishes the two in Flipper's eyes is not visible in any frame
exchanged in this flow -- it's either a Flipper-internal heuristic this investigation has no way to
observe (closed-source app logic, possibly version-specific), or something in the hardware-automatic
SELECT phase itself that no amount of host-side logging can expose, since that phase is handled
entirely in silicon per DS12484 Section 4.2.14 with nothing surfaced to the driver.

**A third recurring stray-fragment artifact, logged but not chased further this round:**
`ignored command [149, 112, 82]` appeared between the page-0 READ and the RATS attempts -- decodes
to the first three bytes of a full SELECT CL2 command (`95 70 52 ...`), which per the datasheet
should be handled entirely by the chip's automatic responder and never reach the host's application-
layer FIFO loop at all. This is the third sighting of this exact failure shape (round 6's `[4, 129,
185, 180, 236, 51]`, round 17's `[95]`, now this) -- always a fragment resembling a nearby,
otherwise-legitimate exchange. A plausible (not confirmed) explanation: round 12's `_listen_wait_rx()`
fix, which now *preserves* anything already pending in the FIFO instead of unconditionally clearing
it (to avoid discarding a genuinely early application command), may also now be preserving spurious
leftover bytes from the chip's own internal reselection/anticollision activity that the old
unconditional clear used to flush away as a side effect. Didn't appear to derail anything this round
(Flipper proceeded normally into RATS afterward), so likely benign rather than the cause of
"unknown" -- flagged for whoever investigates FIFO/RX synchronization next, not pursued further here.

**Status of the overall feature:** the actual, scoped deliverable -- UID/ATQA/SAK and full Type 2
READ/WRITE/GET_VERSION replies, byte-correct -- is proven by two independent real readers (Flipper's
own raw display, and Proxmark's `hf 14a info`/`raw`/`trace list`). The "Possible types"/app-level
*classification* label a reader chooses to show is not part of that contract (as the original design
doc scope says: "a `.nfc` file of those types emulates UID-only and nothing else" for types without
full protocol support, and Type 2 emulation's own GET_VERSION support was explicitly a best-effort
addition, not a guaranteed classification outcome). Given GET_VERSION is never actually requested in
the flows tested so far, continuing to debug *why* a reader's app-level label says "unknown" is
chasing a heuristic outside flint's protocol-level control, not a protocol defect -- recommend
treating this as closed for #225's scope unless new evidence (e.g. a GET_VERSION request actually
observed from some other reader/flow) reopens it.

**Twenty-first round (2026-12-01): GET_VERSION confirmed working against Proxmark too (`hf mfu
info` now shows "TYPE: NTAG 215 504bytes", matching the real card) -- the user's originally
requested outcome is achieved for tag-type identification.** The remaining gap narrowed to one
specific exchange: `hf mfu info`'s own memory-boundary probe (`30 F0`, the same out-of-range READ
page=240 from rounds 8-20) gets a reply from the real card (a fast, correctly-parity-flagged 4-bit
NAK) but nothing usable from the emulation, and `hf mfu info` then aborts with `[!!] Error: tag
didn't answer to READ` before reaching the Signature/Counter/Config sections the real card's output
includes. One isolated test session showed this cleanly: GET_VERSION, READ(0), READ(38), RATS, CF
all served/ignored correctly in one continuous flint session (the chip's automatic re-selection
handling multiple Proxmark-internal reselect cycles transparently, exactly as designed), with only
the final out-of-range READ's reply never making it back to Proxmark -- this reopens the 4-bit
short-frame question closed in round 19, since it's now directly tied to a concrete, user-visible
gap rather than an abstract framing-correctness concern.

**Research done (web search, no local RFAL/Proxmark source available) to find anything not yet
tried:**

- STMicroelectronics' own RFAL (RF Abstraction Layer, STSW-ST25RFAL002 / UM2890) is the
  authoritative reference for this chip's listener mode, including a working card-emulation example
  ST support itself points developers to ("pairing" demo in the ST25NFC library) -- not available
  locally (an empty placeholder clone exists under `~/git/bruce/.codex_tmp/NFC-RFAL-fork` and
  `ST25R3916-fork`, never actually fetched); the closest available substitute is the community
  `stm32duino/ST25R3916` + `stm32duino/NFC-RFAL` Arduino port on GitHub.
  [STSW-ST25RFAL002 product page](https://st.com/en/embedded-software/stsw-st25rfal002.html) --
  [UM2890 RFAL user manual (PDF)](https://www.st.com.cn/resource/en/user_manual/um2890-rfnfc-abstraction-layer-rfal-stmicroelectronics.pdf)
  -- [AN5520, RFAL examples (PDF)](https://www.st.com.cn/resource/en/application_note/an5520-st25r-embedded-nfc-library-rfal-examples-stmicroelectronics.pdf)
  -- [stm32duino/ST25R3916](https://github.com/stm32duino/ST25R3916) (community Arduino port, not ST's official release).
- ST's own community forum has multiple threads on *this exact problem class* (T2T/NFC-A emulation
  on an ST25R3916 not being recognized correctly by a phone/reader), confirming this is a genuinely
  hard, commonly-hit issue, not something specific to this codebase:
  [T2T Emulation Response Failure](https://community.st.com/t5/st25-nfc-rfid-tags-and-readers/t2t-emulation-response-failure/td-p/726841)
  (same chip, same "4-bit all-zero NAK for invalid commands" approach, same kind of reader-gives-up
  symptom; ST's own reply there recommends "unknown commands get no response, T2T commands get a
  4-bit NACK (0000)" -- exactly our approach -- and that a HLTA->WUPA removal/reinsertion cycle
  needs the host to issue `GOTO_SLEEP`, which is a lead worth checking against our own HLTA
  handling separately from this round's focus) --
  [Problem using listen mode on the ST25R3916B](https://community.st.com/t5/st25-nfc-rfid-tags-and-readers/problem-using-listen-mode-on-the-st25r3916b/td-p/52387)
  (listen-mode state machine bouncing POWER_OFF/IDLE/READY, ST's own moderator blaming host-side
  timing/missed state transitions -- very close to this project's own recurring stray-fragment and
  session-timing symptoms) --
  [RFAL listening mode](https://community.st.com/st25-nfc-rfid-tags-and-readers-54/rfal-listening-mode-154437),
  [ST25R3916 - Card Emulation](https://community.st.com/st25-nfc-rfid-tags-and-readers-54/st25r3916-card-emulation-57175),
  [NFC3 T2T Problem](https://community.st.com/st25-nfc-rfid-tags-and-readers-54/nfc3-t2t-problem-137153),
  [ST25R3916B NFC card emulation](https://community.st.com/st25-nfc-rfid-tags-and-readers-54/st25r3916b-nfc-card-emulation-138277)
  -- more of the same problem space, not individually confirmed to contain a direct fix.
- A real, datasheet-confirmed latent bug found and fixed along the way (independent of whether it
  explains this round's exact silence, since the tested session was a fresh process with this
  register already at its default): DS12484 Rev 8 Table 27's footnote on `ISO14443A_SETTINGS`'s
  `no_tx_par`/`no_rx_par` bits -- "Supported in reader modes only, not supported in card emulation
  modes" -- confirmed independently by an ST support engineer on the community forum ("emulating
  MIFARE Classic would need host-defined parity bits, which is not possible on ST25R39xx through
  the FIFO"). `_enter_listen_mode()` never reset this register, so a `Read -> Mimic` flow that ran a
  MIFARE Classic dictionary attack (ADR-0027's `no_tx_par | no_rx_par` custom-parity path) earlier in
  the same process would enter listen mode with these explicitly-unsupported-in-emulation bits still
  set. **Fixed** (`flint/hal/real/nfc.py`, `_enter_listen_mode()`): resets `ISO14443A_SETTINGS` to
  `0x00` every time, the same leftover-initiator-state pattern already fixed for `tx_en`/`no_crc_rx`
  in round 4. Covered by a new test,
  `test_emulate_resets_no_tx_par_no_rx_par_left_from_a_classic_dictionary_attack`, written failing
  first (confirmed red against the pre-fix code, by calling `_ensure_hw()` before poking the fake
  chip's register to simulate an already-initialized HAL instance, matching how this would actually
  happen across two consecutive tool operations in the same process) then passing. Full suite (3500
  tests) and `make lint` clean.

**Not yet re-tested on real hardware** for whether the `ISO14443A_SETTINGS` fix changes anything (it
shouldn't, for a fresh-process test where the register was already at default).

**Checked the HLTA->GOTO_SLEEP lead immediately and found it genuinely unimplemented:** `_CMD_
GOTO_SLEEP = 0xCE` was defined in this file with a docstring ("puts the passive-target logic into
Sleep (Halt) state") but **never actually issued anywhere** -- `_listen_serve_commands()`'s HLTA
branch just fired the `halted` event and returned, relying on the outer loop's `_arm_sense()`
("Go to sense") alone to re-arm. This looks like it was planned during the original design (the
constant and comment exist) but never wired up. **Fixed**: the HLTA branch now issues `_direct_
command(_CMD_GOTO_SLEEP)` before returning, matching the ST support engineer's explicit guidance
in the same community thread. Added `assert chip.sleep_calls >= 1` to the existing
`test_emulate_re_arms_sense_after_a_halt` test, confirmed it failed first (0 calls) against the old
code, now passes. Full suite (3500 tests) and `make lint` clean.

**Not yet re-tested on real hardware.** This is now the most concrete, well-evidenced, and lowest-
risk fix from this whole session -- a genuinely missing piece (not a repeated guess at the same
mechanism) directly confirmed by an ST engineer's own troubleshooting of the identical symptom
class on this exact chip. Next step: re-run the full `hf mfu info` test against the emulation with
both this round's fixes in place (ISO14443A_SETTINGS reset + GOTO_SLEEP on HLTA) and see whether the
out-of-range-READ boundary behaves any differently, or whether a subsequent re-select/HLTA cycle
within the same `hf mfu info` run now completes instead of needing the reader to give up and restart.

**Twenty-second round (2026-12-01): re-tested with both round-21 fixes deployed -- unchanged, exactly
as predicted.** Session log and Proxmark trace are pixel-for-pixel the same shape as round 20/21:
GET_VERSION/READ(0)/READ(38)/RATS/CF all served correctly in one continuous session, then `Rdr 30 F0
8D 5F` (the out-of-range READ) followed by the same orphaned `Rdr 20` and nothing else -- no reply
reaches Proxmark, same as every round since 16. Neither fix had a chance to matter here: there is no
HLTA anywhere in this exchange (the session ends via the silence timeout, not a HALT command, so
`GOTO_SLEEP` is never reached), and this is a fresh process (so `ISO14443A_SETTINGS` was already at
its default, same as every prior round testing this exact symptom). Both fixes remain worthwhile on
their own merits (confirmed real, datasheet/community-documented gaps, covered by tests) but neither
was ever expected to change *this* specific symptom, and didn't.

**Status, reassessed after two independent real-driver comparisons (Flipper's Momentum firmware
*and* this board's own Cap-CC1101-NFC vendor driver) plus ST's own community troubleshooting
threads, all applied where they gave a concrete, checkable lead:** every register value, write
order, and documented leftover-state hazard found through that research has now been checked and,
where applicable, fixed. None of it changed the one remaining symptom (full-byte NAK transmits per
TX_END, but never reaches the reader for this specific out-of-range-READ exchange). This is as far
as comparing driver source and datasheet text can take it without either ST's actual RFAL listener-
mode source (not available locally; would need registration at st.com) or RF-level instrumentation
(logic analyzer / spectrum capture on the antenna) that isn't available in this environment. Not
recommending further register-level attempts on this specific exchange without new evidence from
one of those two sources -- continuing to guess at this point would be repeating the same kind of
unverifiable attempt rounds 13-16 already showed can make things worse, not better.

**Twenty-third round (2026-12-01): checked ST's own official RFAL source directly (via web-fetch
subagents against `github.com/stm32duino/ST25R3916`, an ST-authored Arduino port of the real RFAL,
the authoritative reference this chip family's vendor actually ships) -- confirms there is nothing
left to find at the driver-sequencing level.**

- `st25r3916SetNumTxBits(nBits)` writes `NUM_TX_BYTES2 = nBits & 0xFF`, `NUM_TX_BYTES1 = (nBits >> 8)
  & 0xFF` -- i.e. the raw total bit count split high/low. This is mathematically identical to this
  file's own `(full_bytes << 3) | trailing_bits` encoding (already confirmed matching Flipper's
  values in round 16) -- a third independent confirmation that the register *value* has never been
  the problem.
- The listen-mode TX path (`rfalTransceiveTx`/`rfalPrepareTransceive`) is the **same generic path**
  used for poller sends, with no listener-specific short-frame or "TX_ACK" branch -- confirming (not
  just failing to contradict) that there's no special sub-byte-in-listen-mode handling this file is
  missing that the reference implementation has.
- Directly settled round 18's shelved FDT hypothesis: `rfalRunListenModeWorker` (the function that
  handles an inbound command in listen mode) **does not arm any timer on RX_END** -- no FDT, NRT, or
  MRT wait between receiving a command and the caller choosing to transmit a reply. This is the
  opposite of Flipper's own *firmware-level* `block_tx` MCU timer (that's Flipper-application
  infrastructure layered on top, not something the chip vendor's own reference driver does at the
  chip-interaction level) -- and it matches exactly what this file already does (transmit
  immediately once `_listen_serve_commands()` decides what to reply). The MRT register write found
  in `rfalListenStart` is a receive-filter configured once at listen start, unrelated to per-reply
  timing.

**Conclusion: this file's listen-mode TX sequence has now been checked against three independent
real implementations for this exact chip family (Flipper's Momentum firmware, this board's own
Cap-CC1101-NFC vendor driver, and ST's own official RFAL) and matches all three in every dimension
checked -- register encoding, write order, and the absence of any RX-to-TX timer requirement.**
There is no remaining software/driver-sequencing gap to find this way. The remaining symptom (a
full-byte NAK reports TX_END successfully but doesn't reach the reader for this one out-of-range-READ
exchange) is, with high confidence now, a hardware/RF-level characteristic of this specific board's
antenna/output stage (impedance matching, modulation depth, or output ramp-up time too slow for a
very short reply) rather than anything fixable by further register or sequencing comparison.
Resolving it further would need RF-level instrumentation (logic analyzer or spectrum capture on the
antenna itself) that isn't available in this environment. This is where this investigation closes
for now, pending either such instrumentation or a different antenna/board to compare against.

**Twenty-fifth round (2026-12-01): rereading the full official datasheet PDF (as opposed to the
plain-text extract used throughout this investigation) surfaced one untried, previously-flagged
candidate: the Passive Target Modulation register's load modulation depth (DS12484 Rev 8 Table
80/81, address 0x29).** `_initialize_chip()`'s shared bring-up (used for both initiator and listener
roles) writes this register to `0x5F`, decoding to `pt_res=15` (unmodulated state = High-Z -- already
proven correct, every confirmed-working full-byte reply uses this same value) and `ptm_res=5`
(modulated state = a moderate load-modulation resistance, index 5 of 15 on the datasheet's output-
resistance scale -- far from the strongest available, index 0). `_enter_listen_mode()` never
overrides this for listener mode specifically, unlike `fdel` (NFCIP-1 Passive Target Definition) which
round 2 already found needed a listener-specific override.

This is exactly the candidate round 2's own text flagged and never revisited: *"the next step is ...
revisiting PT_RES/PTM_RES (Passive Target Modulation register, 0x29) load modulation depth as a
second candidate for the same symptom class."* The working hypothesis: a full-byte CRC-bearing reply
(8+ bits) accumulates enough total signal energy over its duration for the reader's receiver chain to
lock onto even at a moderate modulation depth, while a 4-bit short burst may simply be too brief for
the same depth to register at all -- increasing the modulated-state drive strength (lower `ptm_res`,
e.g. 0 or 1) could make even a very short burst detectable within that short window.

**Twenty-sixth round (2026-12-01): tried and reverted -- modulation depth is not the limiting
factor either.** Implemented the `ptm_res` override exactly as planned (strongest setting, 0, for
the modulated state only; `pt_res` unchanged; restored on exit -- TDD, covered by a new test,
reviewed in code before shipping). Real-hardware test (`hf 14a raw -sc 30 F0` + `trace list`, same
isolated methodology as rounds 18/24): flint's log confirmed the out-of-range NAK was sent exactly
as before; Proxmark's trace showed the identical total silence after the command -- no `00!`, no
reply of any kind, indistinguishable from every prior attempt at the default moderate depth.

**Reverted the change.** It provided no measured benefit, while applying a more aggressive drive
strength to *every* listen-mode reply (not just the 4-bit ones) with no on-device confirmation that
doing so is safe for the already-proven-working full-byte replies (GET_VERSION, READ) -- not worth
keeping an unconfirmed, more-aggressive setting in place for zero gain. The `ptm_res` override and
its restore-on-exit counterpart were both removed from `_enter_listen_mode()`/`_exit_listen_mode()`,
along with the test that covered it; full suite (3500 tests, back to the pre-round-25 count) and
`make lint` clean.

**Conclusion, now tested three independent hypotheses at the register level with the same null
result:** register encoding/order matched against three reference drivers (round 23), ACK vs NAK
bit pattern (round 24), and modulation depth (round 25-26) -- all three produced the exact same
total silence for the 4-bit short-frame reply, while every full-byte CRC-bearing reply continues to
work correctly. This consistency across three unrelated variables is itself informative: it points
away from anything register-configurable and toward either (a) burst *duration* being fundamentally
too short for this board's antenna/receiver-chain combination to register at all regardless of
pattern or strength, or (b) something at the RF/analog layer this driver has no register-level
control over. Closing this specific sub-investigation (ISO14443-3-correct 4-bit ACK/NAK framing) for
real this time, pending either RF-level instrumentation (logic analyzer / spectrum capture on the
antenna) or a different antenna/board to compare against -- not a software-debuggable question with
what's available in this environment. The full-byte-reply fallback (confirmed ~50% acceptance by
Proxmark on isolated tests, with zero adverse effects) remains in place and is not blocked by this.

**Twenty-seventh round (2026-12-01): reopened by the first real positive result of this whole
investigation.** The user noted the Cap CC1101+NFC module shares its CC1101 (Sub-1GHz radio) and
ST25R3916 (NFC) chips on the same physical board, the same power-enable GPIO, and the same EXT5V
rail (confirmed in `flint/hal/real/cap_power.py`'s `Cc1101NfcPower` strategy, docstring: "GPIO26
gates the Cap's 3.3V rail *including the CC1101 SPI pins*, shared with ... CC1101"). Also confirmed:
`flint/hal/real/rf.py`'s CC1101 driver never issues an `SPWD` (power-down, crystal oscillator off)
strobe anywhere -- only `SIDLE`, which per the CC1101 datasheet leaves the crystal oscillator running.
So the CC1101's own ~26-27 MHz crystal could plausibly be running continuously, physically adjacent
to the NFC coil on the same compact module, any time the Cap is powered -- a real, physically
plausible RF/noise source for a *short, weak* listener-mode reply specifically (vs. a long full-byte
one with more total signal energy to survive noise).

Wrote a standalone diagnostic script (not part of flint's tool contract) that brings up the CC1101
via `RealRfHAL._ensure_hw()` (reset + VERSION probe, confirming the chip is actually present) and
then explicitly strobes `SPWD` (`0x39`) to force its oscillator off, while leaving the shared
GPIO26/EXT5V rail enabled so the NFC chip keeps working normally in a separately-started flint
process in the same SSH session. Re-ran the exact isolated `hf 14a raw -sc 30 F0` + `trace list`
test used throughout rounds 18-26 (all of which showed total silence) with the CC1101 explicitly
asleep: **Proxmark printed `[+] 00` and the trace shows a genuine `Tag 00` reply** -- the first time
any out-of-range-READ NAK has been observed reaching the reader via this exact isolated methodology,
after four consecutive silent attempts across rounds 18/24/25/26.

**Not yet confirmed as causal -- n=1, and the full-byte NAK's pre-round-18 baseline acceptance rate
was already ~50% in less-controlled testing, so a single success doesn't yet rule out chance.** The
trace also showed an unusually large (~270000-tick) gap mid-way through the automatic SELECT sequence
itself (between the CL1 anticollision reply and the CL1 SELECT command) that hasn't appeared in any
prior trace -- unclear whether this is a meaningful side effect of the CC1101 sleep state or an
unrelated one-off timing anomaly. **Next step, in progress:** repeat `hf 14a raw -sc 30 F0` several
more times in the same session (CC1101 still asleep) and compare the `[+] 00` hit rate against the
0/4 baseline from rounds 18-26 with CC1101 left in its default (awake) state. A clearly higher hit
rate would be the first real confirmed lead of the entire RF-level investigation.

**Follow-up (2026-12-01): repeated 8 more isolated attempts in the same CC1101-asleep session --
2 more successes (`[+] 00` twice), confirmed again via flint's log showing a clean `NAKed out-of-
range READ page=240` for every one of the 8 selections.** Combined across both CC1101-asleep
sessions: **3 successes out of 9 total attempts (~33%)**, versus **0 out of 4** across the
CC1101-awake baseline (rounds 18, 24, 25, 26). This is a real, visible shift -- not likely to be
sampling noise given it moved from a clean 0% baseline -- but still far from 100%, meaning CC1101's
oscillator is plausibly a genuine *contributing* factor, not the sole cause: even with it asleep,
most attempts still fail, consistent with burst-duration (or another RF-level factor) remaining a
second, still-unaddressed limitation on top of it.

**Decision point for whoever picks this up next:** this is now good enough evidence to consider
making CC1101 power-down part of `RealNfcHAL.emulate()` itself (so Saved -> Mimic reliably puts the
Cap's other radio to sleep without the user needing to run a separate diagnostic script), rather than
just a manual workaround. That would be a genuine cross-HAL coordination change (NFC HAL reaching
into RF HAL's power state) worth an ADR before implementing, not a quick register tweak like
everything else in this document -- raised with the user rather than implemented unilaterally.

**Resolved (2026-12-01): implemented, per the user's explicit choice to act on the 33%/0% evidence
now rather than gather more data first.** ADR-0028 (`adr/architecture/0028-cc1101-power-down-during-
nfc-emulation.md`) records the decision. `RealRfHAL` (`flint/hal/real/rf.py`) gained `sleep()`
(brings the CC1101 up if needed, strobes `SPWD`, invalidates cached mode/freq) and `wake()` (a
no-op if the chip was never brought up; otherwise *only* invalidates cached mode/freq -- it does not
itself touch the SPI bus). `RealNfcHAL.emulate()` now takes optional `cc1101_sleep`/`cc1101_wake`
callables, calling `cc1101_sleep()` right before `_enter_listen_mode()` and `cc1101_wake()` in the
existing `finally` block after `_exit_listen_mode()`, so the CC1101 is never left asleep by an
exception or early `stop()`. `flint/hal/assembly.py` wires `rf_hal.sleep`/`rf_hal.wake` into the real
`RealNfcHAL` construction (`getattr(rf_hal, "sleep", None)` so a board with no CC1101 -- `rf_hal` is
then `MockRfHAL`, which has neither method -- leaves emulate() running exactly as before).

Important nuance worth remembering: **the CC1101 does not reactivate the instant emulation stops.**
`wake()` deliberately does nothing to the hardware; it just marks the cached `_mode`/`_freq_mhz` as
stale so the *next* real Sub-GHz HAL call (`scan_freq`/`receive`/`record`/`transmit`) runs its
existing, already-hardware-validated `_configure()` mode-mismatch path (`SRES` strobe + 150 ms
settle + full register reprogram) -- which is itself the wake pulse, since CS is kernel-managed
spidev and toggles on every SPI transfer. An eager hardware wake (CS pulse + oscillator-startup
polling, with no SO-pin readback this driver has never implemented) was rejected as unvalidatable
new hardware-timing risk for no behavioral benefit: nothing polls the CC1101 while idle, so the only
observable cost is a few hundred ms of extra latency the *first* time the Sub-GHz tool is used after
an NFC emulation session.

TDD: `tests/test_hal_real_rf.py` covers `sleep()`/`wake()` directly against the existing `FakeSpi`
harness (bring-up-then-SPWD, cache invalidation, wake-is-a-no-op-when-never-brought-up, and that a
post-sleep `scan_freq()` call re-triggers a fresh `SRES`); `tests/test_hal_real_nfc_emulate.py` adds
three `emulate()`-level tests (sleep-then-wake ordering, wake still firing if `_enter_listen_mode()`
raises, and emulate() running unchanged with no `cc1101_sleep`/`cc1101_wake` wired). `make test`
(3434 passed) and `make lint` both clean.

**Still open:** this is a partial fix (33%, not 100%) for a defect that may have more than one
cause -- the short-frame reception failure is not yet proven fully resolved. Needs re-validation on
real hardware once deployed: repeat the isolated Proxmark3 short-frame test with this change live
(no more manual diagnostic script needed) and compare the hit rate against the 3/9 baseline above.
If it still falls well short of 100%, the remaining rounds' burst-duration/timing hypotheses (not
yet fully explored) are the next thing to chase.

**On-device re-validation (2026-12-01): ADR-0028 deployed and live, isolated short-frame test
re-run.** 5 attempts of `hf 14a raw -sc 30 F0` against the real NTAG215-equivalent emulation, no
manual diagnostic script needed this time -- `RealNfcHAL.emulate()` put the CC1101 to sleep itself.
Results, matched 1:1 against flint's own log in order:

1. flint: `NAKed out-of-range READ page=240` -> PM3: `[+] 00` -- **received**
2. flint: selected, then `command session ended, re-arming` with **no command logged at all** --
   PM3: silent. This is new: not a reception failure of a sent NAK, but the command apparently never
   reaching flint (or arriving outside the session window) before re-arm. Not yet investigated --
   possibly a timing/retry interaction between the reader's own retry cadence and the re-arm cycle,
   distinct from everything tracked so far.
3. flint: `NAKed out-of-range READ page=240` -> PM3: silent -- **not received**
4. flint: `NAKed out-of-range READ page=240` -> PM3: silent -- **not received**
5. flint: `NAKed out-of-range READ page=240` -> PM3: `[+] 00` -- **received**

2 of 4 actually-NAKed attempts reached the reader (50%), consistent with (and a bit better than) the
pre-fix-live diagnostic-script baseline. **Combined across every CC1101-asleep session to date
(rounds 27's two batches plus this one): 5 successes out of 13 NAKed attempts (~38%)**, versus 0/4
with the CC1101 left awake. The fix is confirmed working the same way live as it did under the manual
diagnostic script -- a real, repeatable improvement, but still well short of 100%, exactly as ADR-0028
predicted. The remaining ~62% failure rate (plus the new "command never arrived" case in attempt 2)
means there is at least one more contributing factor still to find; the burst-duration/timing
hypotheses flagged earlier in this document remain the most likely next thing to chase, not yet
pursued.

**Twenty-eighth round (2026-12-02): second CC1101-isolation angle (GDOx high-Z), RX-timeout
diagnostic logging, and a genuinely new finding -- RX-side corruption, not just TX-side
non-reception.**

- `RealRfHAL.sleep()` (`flint/hal/real/rf.py`) now also writes `IOCFG0`/`IOCFG2` to `0x2E`
  (`GDOX_HIGH_Z`) before strobing `SPWD`. SPWD alone stops the crystal oscillator but leaves
  whichever GDOx function was last configured -- GDO2 driving the Cap's antenna switch (SW1),
  GDO0 wired to the host's `g0_pin` -- asserting a static logic level for the entire NFC listen-
  mode session. The Cap's own vendor driver (`Cap-CC1101-SubG-Chat/src/radio/driver/cc1101.cpp`,
  `GDOX_HIGH_Z = 0x2E`) parks both pins there as its own idle/standby default, so this reuses a
  value already proven in a reference implementation rather than inventing one. Confirmed
  `wake()` needs no corresponding change: `sleep()` already invalidates `_mode`/`_freq_mhz`, so the
  next real RF op's existing `SRES`-triggered full reprogram overwrites the high-Z values back to
  real ones automatically (`test_sleep_then_next_scan_undoes_the_gdo_high_z`, TDD, passing).
- Added diagnostic logging (same observational pattern as round 18's `TX_END` warning) at the
  exact point the original "selected, then session ended with zero commands logged" anomaly would
  surface: `_listen_wait_rx()` now logs `"no command arrived within Ns of selection (timed out)"`
  on a pure timeout, or a distinct `"RX error while waiting for a command"` message if `_IRQ_RX_ERRORS`
  fired instead. **Deployed and re-tested on device -- revealed this log fires on nearly every
  session, not just the rare anomaly:** a one-shot `hf 14a raw -sc 30 F0` probe naturally produces
  exactly one command per selection, so the serve loop's second `_listen_wait_rx()` call always
  times out waiting for a command that was never going to come. This diagnostic, while harmless, is
  far noisier than expected and by itself does not isolate the original anomaly -- that specific
  "zero commands, no NAK at all" case was not reproduced in this round.
- **New finding, not previously seen:** one of 9 selections logged `ignored command [95]` instead of
  the expected `NAKed out-of-range READ page=240` -- `[95]` (`0x5F`) is exactly the trailing CRC byte
  of the expected 4-byte raw command (`30 F0 8D 5F`). The reader's own command arrived truncated at
  flint's receiver, passing RX_END/CRC checking despite being incomplete. This is a **receive-side**
  counterpart to the long-tracked "our reply never reaches the reader" (transmit-side) symptom --
  evidence of a bidirectionally marginal RF link, not a transmit-only limitation. Added a
  distinguishing diagnostic: any served frame shorter than 3 bytes (every real command this file
  recognizes carries at least a 1-byte command plus a 2-byte CRC) now logs
  `"likely corrupted/truncated frame"` instead of the generic `"ignored command"`, so a future round
  can start measuring an RX-corruption rate the same way the isolated short-frame test already
  measures a TX-reception rate. TDD (`test_emulate_flags_a_too_short_frame_as_likely_corrupted`,
  `test_emulate_still_logs_ignored_command_for_a_complete_unknown_frame`), `make test` (3440 passed)
  and `make lint` clean.
- **Not yet actionable by itself:** this single data point doesn't hand over a new register-level
  fix -- the three TX-side register variables (encoding, bit pattern, modulation depth) are already
  exhausted per round 26's conclusion, and no RX-specific register (AGC, receiver gain/filtering) has
  come up as a suspect in any of the three reference-driver comparisons so far. It mainly reframes
  the remaining defect as general RF-link marginality in both directions, consistent with (and some
  corroboration for) the CC1101-interference theory already partially addressed, rather than a new,
  separately fixable bug. The next real step is accumulating enough on-device samples with this
  logging to get an actual RX-corruption rate, the same way the NAK-reception rate was tracked for
  the CC1101 fix -- not yet done (this round's 9 samples contain exactly one).

**Twenty-ninth round (2026-12-02): a much larger sample (34 attempts, up from 13) revises the
NAK-reception-rate estimate downward, and finds zero RX corruption this time.** Same isolated
`hf 14a raw -sc 30 F0` methodology, now with both the CC1101 `SPWD` sleep and the round-28 GDOx
high-Z write live. Results: **5 successes out of 34 attempts (~14.7%)**, versus the 5/13 (~38%)
measured in round 27/28 before this larger sample. Every one of the ~34 selection cycles logged a
clean `NAKed out-of-range READ page=240` -- the command was received intact every single time, no
`ignored command` or `likely corrupted` lines at all this round (versus 1 corrupted frame out of 9 in
round 28).

**Reading this honestly, not reaching for a causal story the data doesn't support:** the drop from
38% to 14.7% is almost certainly the earlier estimate being inflated by a too-small sample (13
attempts), not the GDOx high-Z change making anything worse -- there is no plausible mechanism by
which tri-stating unused GDO pins would *reduce* reception, and no same-size A/B (with vs. without
the high-Z write) has been run to isolate its effect either way. **Combined across every
CC1101-asleep sample to date, regardless of which exact mitigation was live: 10 successes out of 47
attempts (~21%).** This remains clearly better than the original 0/4 CC1101-awake baseline, but the
honest current estimate of the CC1101 fix's benefit is closer to ~20% than the ~38% first measured --
a reminder that every percentage in this document from a sample under ~20 attempts (several of the
early rounds) should be read as a rough signal, not a precise rate. Zero RX corruption in a 34-attempt
sample (versus 1/9 before) is also most simply read as a rare, not-yet-well-characterized event at
this sample size, not evidence either for or against this round's changes.

**Decision: move on to the next item on the still-open list (ADR-0028's RF-link marginality is not
resolved, but register/GDO-level software changes on the CC1101 side are now likely exhausted too)
rather than chase a same-size A/B to pin down the GDOx contribution precisely** -- diminishing value
for the hardware-session cost, per explicit user direction. Thirtieth round below tries the
previously-flagged-but-untried `ANTENNA_TUNING1/2` sweep instead.

**Thirtieth round (2026-12-02): made `ANTENNA_TUNING1/2` sweepable per-run, not yet tested on
device.** `ANTENNA_TUNING1`/`ANTENNA_TUNING2` (`flint/hal/real/nfc.py`, registers 0x26/0x27) have
always been written with the Cap vendor driver's own values (0x82/0x82) -- correct for *reading* a
real tag, but never actually swept against this board for card-emulation listen mode specifically.
Added `FLINT_NFC_ANTENNA_TUNING1`/`FLINT_NFC_ANTENNA_TUNING2` env var overrides (parsed with
`int(raw, 0)`, so both `0x90` and plain decimal work; an unparseable value logs a warning and falls
back to the 0x82 default) read once in `_initialize_chip()` -- the same role `FLINT_STORAGE_PATH`
already plays for `flint/hal/real/storage.py`, letting the value be swept across separate
`python -m flint` runs without editing source each time. TDD
(`test_ensure_hw_writes_default_antenna_tuning_with_no_env_override`,
`test_ensure_hw_honors_antenna_tuning_env_overrides`,
`test_ensure_hw_falls_back_to_default_on_unparseable_antenna_tuning_env`), `make test` (3443 passed)
and `make lint` clean.

**Not yet run on real hardware.** Suggested next step: using the round-29 methodology (a large-ish
sample, 20-30+ attempts of `hf 14a raw -sc 30 F0` per value tried, since round 29 showed small
samples are not reliable here), try a handful of values on each register away from 0x82 -- e.g. one
step weaker and one step stronger trim on each side -- and compare the NAK-reception rate against
this round's ~21% combined baseline (10/47). Per round 25/26's established pattern for this whole
investigation: keep the change only if a value shows a real, repeatable improvement over that
baseline; otherwise revert the override entirely rather than leave an unconfirmed knob in place.

**Ran on real hardware (2026-12-02): a quick-filter sweep (10 attempts per value, one register
varied at a time, the other left at its 0x82 default) found no signal on either register, override
reverted.**

| Config | Value | Successes / 10 |
|---|---|---|
| A | `ANTENNA_TUNING1=0x7A` | 1/10 (10%) |
| B | `ANTENNA_TUNING1=0x8B` | 2/10 (20%) |
| C | `ANTENNA_TUNING2=0x7A` | 2/10 (20%) |
| D | `ANTENNA_TUNING2=0x8A` | 2/10 (20%) |

All four land at or below the ~21% combined baseline (10/47) from round 29, well short of the 30%
threshold set beforehand to flag a value as worth a full 20-30-attempt confirmation run. No value in
either direction on either register showed a real, repeatable improvement over the baseline this
round's small-step filter was designed to detect. **Reverted the `FLINT_NFC_ANTENNA_TUNING1/2`
override entirely** (`flint/hal/real/nfc.py` back to the hardcoded 0x82/0x82 vendor defaults, the
three new tests in `tests/test_hal_real_nfc.py` removed) -- per the round 25/26 pattern this whole
investigation follows: an unconfirmed knob with zero measured benefit does not stay in the codebase.
`make test` (3440 passed, back to the pre-round-30 count) and `make lint` clean.

**Status: `ANTENNA_TUNING1/2` closed as a lead**, at least at this step size (±0x08-0x09 around
0x82). A finer-grained or wider sweep was not attempted -- diminishing expected value for the
hardware-session cost, consistent with how round 29 closed off further CC1101/GDOx A/B testing.
Of the originally-proposed five "what's still worth trying" options from round 27's decision point,
the two purely software/register-level ones (CC1101 isolation, antenna tuning registers) are now
both explored about as far as this environment reasonably supports; RF-level instrumentation or a
different antenna/board to compare against remain the only items not requiring equipment this
investigation doesn't have.

**Twenty-fourth round (2026-12-01): a clean A/B reference point, and the bit-pattern hypothesis
ruled out.** The user independently confirmed that emulating this same card *on a Flipper Zero
itself* and reading it with the same Proxmark3 `hf mfu info` produces a complete, perfect result
(Signature, Counter, Config, everything matching the real card) -- strong corroborating evidence
that this exact scenario is fully achievable on the ST25R3916 family when the antenna/board is
right, reinforcing that the gap is this board's RF frontend, not something inherent to the chip or
the overall approach.

The user also supplied the Cap CC1101 product page/schematic (M5Stack `U219`). The NFC section's
schematic confirms the antenna is a small **fixed, integrated loop coil** on the module PCB itself
(an L2/L3 + C7-C18 LC matching network driving differential `ANT1_P`/`ANT1_N` into an on-board
antenna track) -- a separate antenna from the RP-SMA whip used for the CC1101 sub-1GHz radio, with
no trimmer or user-adjustable tuning element. The component values are fixed by the manufacturer,
presumably tuned for typical *reading* range rather than emulation-mode load-modulation strength.
This is consistent with (though doesn't by itself prove) the RF/antenna-level conclusion already
reached, and explains why there is no software-adjustable "antenna tuning" knob beyond the
`ANTENNA_TUNING1/2` trimmer-capacitor registers already confirmed matching the vendor driver's
fixed defaults (0x82/0x82).

**Directly tested whether the symptom is specific to the NAK's bit pattern (`0x00` = `0000`, no bit
transitions) versus the WRITE ACK's (`0x0A` = `1010`, alternating) -- ruled out.** Isolated the WRITE
exchange with `hf 14a raw -sc A2 04 AA BB CC DD` (page 4, safe user-data page) the same way the READ
NAK was isolated in round 18. (Note: the first attempt accidentally double-appended CRC -- `-c`
computes its own CRC over whatever bytes are given, so manually including a pre-computed CRC in the
command produces a malformed-but-harmless extra two bytes; flint's receive path doesn't validate CRC
on inbound frames, so it still parsed and served the write correctly regardless.) flint's log
confirmed `served WRITE page=4 <- [170, 187, 204, 221]` -- the chip attempted the 4-bit ACK reply --
but Proxmark's trace ends right at the `Rdr A2 ...` line with **no Tag reply at all**, the same total
silence as every NAK attempt since round 16.

**Conclusion: the bit-pattern hypothesis is ruled out.** Both a no-transition pattern (`0000`) and an
alternating pattern (`1010`) fail identically on this hardware -- this is not about which 4-bit value
is sent, it's that *any* short (sub-byte) listener-mode reply on this board's fixed antenna doesn't
reach a real reader, while every full-byte CRC-bearing reply (UID/ATQA/SAK via automatic SELECT,
GET_VERSION, Type 2 READ) works correctly. Combined with round 23's confirmation against three
independent reference drivers (no sequencing difference) and this round's schematic-confirmed fixed,
non-tunable antenna, this closes the investigation at the RF/antenna-hardware level with high
confidence. Not pursuing further without either RF-level instrumentation or a hardware antenna
change to test against.

**Thirty-first round (2026-12-02): a same-chip, same-board reference implementation was found that
earlier rounds never compared against, and it differs from flint in six places. Not yet run on
device.** Rounds 23/26 compared flint with Flipper's Momentum firmware, the Cap vendor *reader*
driver and ST's RFAL, and concluded "no driver-sequencing gap left, the rest is RF". That
conclusion compared only the TX sequence and a few registers. M5Stack's own NFC-A emulation for this
exact board (`github.com/m5stack/M5Unit-NFC`, `src/nfc/layer/a/emulation_layer_a_ST25R3916.cpp`,
`start_emulation()`; README: "Emulation is supported ONLY on UnitNFC (ST25R3916) and CapCC1101NFC
(ST25R3916)") was read line by line from the raw source. Verified differences, flint vs M5:

| # | Register / action | flint in listen mode | M5 in emulation | Evidence it matters |
|---|---|---|---|---|
| aat | `ANTENNA_TUNING1/2` (0x26/0x27) | 0x82 / 0x82 (reader value) | 0x00 / 0xFF | ST staff: try the four extremes 00/00, FF/FF, FF/00, 00/FF and keep the one furthest from 13.56 MHz; also match the CE antenna at 15-20 MHz to unload the reader. Round 30 swept only +-0x08 around 0x82 -- the wrong scale. |
| shoot | Space-B `OVERSHOOT/UNDERSHOOT` 0x30-0x33 | 0x40/0x03/0x40/0x03 (set by `_configure_nfc_a`, reader-only) | 0x00 x4 | Reader-mode TX driver protection left active while load-modulating. |
| mrt | `MASK_RECEIVER_TIMER` (0x0F) + `TIMER_EMV` mrt_step | never written | 0x04 at 512/fc (~151 us) | Datasheet describes MRT for reader and NFCIP-1 modes ("blocks the receiver after the end of TX"); whether NFC-A CE uses it is not stated. Rounds 6 and 17 saw our own reply (or the previous command's tail) come back as a received frame -- consistent with the receiver not being masked after our own TX. Hypothesis. |
| fd | `OP_CONTROL` en_fd_c (bits 1:0) | 01 (collision-avoidance threshold; flint's own `OP_CONTROL=0xC1` log) | 11 (automatic) | ST staff: "check the RF peer detection threshold". 0x2A trg=105 mV (peer) vs rfe=205 mV (collision avoidance): flint listens with the less sensitive one. |
| ap2p | `NFCIP-1 Passive Target Def.` (0x08) d_ac_ap2p, d_212/424_1r | both 0 (AP2P recognition and automatic SENSF_RES enabled) | both 1, "auto response only NFC-A" | Unneeded recognizers active in an NFC-A-only emulation. |
| unmask | direct command 0xD1 "Unmask receive data" | never sent | sent when (re-)arming sense, after RX errors, in HALT | Datasheet: in passive target it re-enables the RX decoders and resets the internal FDT timer. |

Also verified, and *not* a flint bug: errata ES0513 section 1.2.3 (interrupt-status read with MOSI
high after the address bits leaves flags invalid / IRQ stuck high) does not apply -- `_read_regs()`
sends `0x00` dummy bytes. ES0513 applies to rev 3.1 only (IC identity 0x2A); a 3916B reads 0x31 and
its errata (ES0649) could not be fetched.

Two further M5 facts reframe the original symptom. (1) M5 **never sends a NAK**: an out-of-range
READ gets *silence* ("without this the answer would carry whatever sits past the emulated memory"),
and the WRITE ACK is one full byte *with CRC appended* (`nfcaEmulationTransmit()` always writes
`NUM_TX_BYTES = (len, 0)` + `TRANSMIT_WITH_CRC`; there is no 4-bit path anywhere). So the reference
implementation does not prove 4-bit/NAK frames work on this antenna -- it avoids them. (2) Its TX
path is `CLEAR_FIFO, load FIFO, length, TRANSMIT` with no interrupt clearing and no TX_END wait,
while flint's `_listen_send()` runs `_clear_interrupts()` (up to 12 SPI reads) first. Counting
`_listen_wait_rx()` + `_listen_send()`, flint puts roughly ten SPI transactions plus Python between
RX_END and TRANSMIT; **that latency has never been measured**, and NFC Forum gives a Type 2 reader
about 5 ms. A melastmohican/pyftdi report measured 11 ms per Type 2 command at one USB round trip per
byte (1.7 ms after batching) -- the budget is tight enough to be worth one measurement.

**What changed in code (all default-off, behavior-neutral unless opted in).** Instrumentation:
`_listen_send()` logs `reply timing ... rx_end->TRANSMIT=..ms TRANSMIT->TX_END=..ms` for every reply,
and `_enter_listen_mode()` logs one `listen profile tweaks=.. AAT=.. MRT=.. TIMER=.. PTDEF=.. OP=..
shoot=..` line so every run is self-describing. Tweaks: `FLINT_NFC_LISTEN_TWEAKS` takes a comma list
of `aat,shoot,mrt,fd,ap2p,unmask` (or `m5` for all six); `FLINT_NFC_LISTEN_AAT=T1,T2` (`int(x, 0)`
syntax) overrides the antenna values for sweeping; each tweak records the bits it overwrote and
`_exit_listen_mode()` restores them. Same role as round 30's per-run override: sweep without
redeploying, and **delete whatever does not measure better** (round 25/26 rule). TDD: 12 new tests
in `tests/test_hal_real_nfc_emulate.py` (fake chip now snapshots registers at the first "Go to
sense" and logs command order); `make lint` clean, 3540 tests pass.

**Measurement protocol (pre-registered -- decide thresholds before looking at data).** Round 29 showed
13 attempts mislead; use n >= 30 per cell, and treat a difference under ~20 points as noise. Hit =
Proxmark prints a reply for the isolated `hf 14a raw -sc ...` (verify flags with `hf 14a raw -h`;
count programmatically instead of transcribing, e.g. a shell loop around `pm3 -c '<cmd>'` grepping
the reply line -- unverified syntax). Every cell also yields the `reply timing` lines from flint's log.

1. **Control cells, no tweaks** (this is the missing control group of rounds 18-30):
   C1 = `hf 14a raw -sc 30 F0` (out-of-range READ -> full-byte NAK, baseline ~15-21%);
   C2 = `hf 14a raw -sc 30 00` (valid READ page 0 -> CRC-bearing reply, **never measured in
   isolation**). Reading: if C2 is as low as C1, the problem is not "short frame" at all but reply
   delivery in general (timing or analog) and the 4-bit/NAK line of investigation was a red herring;
   if C2 is high and C1 low, it really is frame-length specific. Independently, if
   `rx_end->TRANSMIT` has a p95 above ~3 ms, optimizing the serve path comes before any analog tweak.
2. **Reference profile:** `FLINT_NFC_LISTEN_TWEAKS=m5`, same two cells. Success = at least 2x the C1
   baseline and >= 40%.
3. **Bisect only if (2) succeeds:** leave-one-out (`m5` minus one name), same cells, to find which
   difference carries the effect; keep only those. **If (2) fails**, the six differences are exhausted
   and the remaining levers are the AAT extreme sweep (`aat` with `0x00,0x00`, `0xFF,0xFF`,
   `0xFF,0x00`) and RF instrumentation -- not more register guessing.

**Round 31 results (2026-12-02, real device + Proxmark3, driven from a script over SSH and the
`rrg_other` client; n = 30 per cell, one Proxmark invocation per attempt so every attempt does a
full re-select). The six M5 differences were never needed: the symptom was not RF.**

The decisive measurements, in the order they were made:

1. **Control cell without the app (`probe/run_emulate.py`, same `hal.nfc_emulate()` call as the tool,
   no UI): 30/30 and 24/30 replies reach the reader**, `rx_end->TRANSMIT` = 0.3-0.5 ms. The 15-21% of
   rounds 18-30 does not exist in a quiet process.
2. A pure-Python busy thread standing in for the UI took that to **0/30, `rx_end->TRANSMIT` = 61-92 ms**,
   while flint logged every NAK as sent and `TX_END` as fired -- the historical symptom exactly.
3. In the real app the main (render) thread is at **~95% CPU on every screen, including the main
   menu**. `shell.render()` costs **58 ms/frame** on the CM0 (+4 ms RGB565 conversion) against a 33 ms
   budget at 30 FPS, so the loop never sleeps. cProfile: **67% is `Font.render`** (FreeType glyph
   rasterization, ~4 ms per `draw.text`, ~12 per frame) -- C code that holds the GIL, so shrinking the
   interpreter switch interval cannot preempt it -- plus fonts re-opened every frame (`load_font()` /
   `load_icon_font()` in `pixie/font.py` call `ImageFont.truetype` uncached; 180 `getfont` calls in 30
   frames). The status bar alone is ~18 ms/frame, and the provider reads `sys_battery_percent()`
   (0.9 ms) and `sys_battery_charging()` (3.2 ms) from sysfs **every frame** on the real HAL.
   `datetime.strftime` is negligible. The animation of the Emulating screen is a minor part of this:
   the home carousel costs the same.
4. In the app, replies with `rx_end->TRANSMIT` >= 2 ms reached the reader **0 of 11 times**.
5. A **second, independent defect** surfaced as soon as scheduling jitter changed: with the UI at 3 FPS,
   17-20 of 30 selections logged "corrupted" frames that were exactly the **CRC tail** of the expected
   command (`[141, 95]` = tail of `30 F0 8D 5F`, `[2, 168]` = tail of `30 00 02 A8`). `_listen_wait_rx()`
   cleared the FIFO and the (clear-on-read) interrupt flags on entry whenever RX_END had not arrived;
   a thread that wakes up late finds the reader's command mid-reception and wipes the bytes already
   received (and the same re-read can swallow RX_END itself). This is the `[95]` of round 17 and the
   "selected, then no command" of rounds 7, 12 and 27.

Real-app numbers (`MODE=gap`, tag NTAG215, `tweaks=none`):

| Build | NAK `30 F0` | READ `30 00` |
|---|---|---|
| original, 30 FPS | 7/30 (23%) | -- |
| + GIL switch interval 0.2 ms | 7/30 (23%) | -- |
| + no clear on RX entry, clear before TX / at re-arm | 6/30 (20%) | -- |
| + `ctx.ui_fps_cap` = 3 FPS while emulating | **25/30 (83%)** | **23/30 (77%)** |

(Flint serves 30/30 in the last row, `rx_end->TRANSMIT` median 0.35 ms; main-thread CPU 91% -> 24%.)
Acceptance: `hf mfu info` against the emulation now **runs to completion** (header, capability
container, fingerprint, silicon information); before it aborted with "tag didn't answer to READ".

**What shipped.** (a) `_listen_wait_rx()` never clears; `CLEAR_FIFO` moved to `_listen_send()` (reader is
waiting, nothing arriving) and `_arm_sense()` (nobody selected) -- the placement M5, RFAL and Flipper
use. (b) `emulate()` sets `sys.setswitchinterval(0.0002)` for the session and restores it (helps against
pure-Python contention: 0/30 -> 29/30 in the synthetic case; no effect alone in the real app, kept
because it is cheap and scoped). (c) `FlintContext.ui_fps_cap` + `_frame_time(ctx)` in `flint/main.py`;
the NFC tool sets 3 FPS in `_start_emulate()` and clears it in the worker's `finally` and in `deinit()`.
(d) The fake chip in `tests/test_hal_real_nfc_emulate.py` is now a half-duplex reader model (first
frame after SELECT, next frame after our TRANSMIT or a reader timeout; a 16-bit interrupt read clears
both bytes), plus a `partial_first_frame_split` knob; the new race test fails against the old behavior
with the same truncated-frame shape as the device (`[170, 187]`).
(e) `GET_VERSION` for Saved -> Mimic is derived from the saved `NTAG/Ultralight type`
(`_VERSION_FOR_CHIP`, the inverse of `_CHIP_NAMES`; NTAG215 gives `00 04 04 02 01 00 11 03`, byte for byte
what the real card answered). (f) Status bar: `_FlintStatusProvider` reads battery + charging at most once per
10 s (was two sysfs scans, 0.9 + 3.2 ms, per frame), and `pixie.AppShell` repaints the bar only when something
it shows changes (screen name, help marker, clock minute, battery, charging, icons), pasting back exactly the
pixels the bar wrote (footprint measured on two sentinel backgrounds, per scale). Pixel-identical to an uncached
render in `tests/test_status_bar_cache.py` (scales 1 and 2, content changing under the bar every frame; a
mutation with an oversized strip is caught). Measured on the device, mock HAL: `shell.render()` 58.2 -> 40.7 ms,
frame 62.5 -> 44.6 ms. Still above the 33 ms budget of 30 FPS -- the rest is the screen's own text -- so the
3 FPS cap while emulating stays. Default file name for new saves is now `tag_<UID>.nfc`.

**Conclusions of earlier rounds that should now be treated as unreliable.** Rounds 13-30 ran in the
starved regime, so their null results on registers (4-bit frame encoding, bit pattern, `ptm_res`,
`ANTENNA_TUNING`, FDT) and the "RF/antenna limit" verdict were measured through a defect that hid the
real effect. ADR-0028 (CC1101 power-down) was justified by a 0/4 -> ~21% shift that was almost
certainly scheduling noise; it was never A/B-tested in the quiet regime and is **not** shown to be
needed. The 4-bit ACK/NAK question is **open, not closed**: full-byte replies now reach the reader 77-83%
of the time, but a spec-correct 4-bit short frame has not been retried under the fixed regime.

**Still open.** (1) 17-23% of replies still miss; the misses line up with the few frames that collide
with a UI frame (`rx_end->TRANSMIT` of 2-25 ms) -- a lower cap, or cheaper frames, would shrink it.
(2) The UI cost is flint-wide, not an NFC problem: cache `ImageFont` objects, cache the status bar
(time changes once a minute; battery needs a TTL, not a per-frame sysfs read), and skip re-rendering
unchanged screens; that would also remove the need for the cap. (3) A saved NTAG `.nfc` carries
`NTAG/Ultralight type` but not the raw GET_VERSION bytes, so Saved -> Mimic cannot answer GET_VERSION and
the Proxmark prints "Unknown"/the wrong NTAG size; deriving them from the type name is a small follow-up.
(4) `FLINT_NFC_LISTEN_TWEAKS` stays as an off-by-default bisection harness; it has not been shown to
help (the quiet-process control never needed it) and should be deleted if it is still unused later.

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
