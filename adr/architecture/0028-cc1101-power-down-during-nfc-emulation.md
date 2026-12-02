# ADR-0028

Title: RealNfcHAL.emulate() powers the CC1101 down during card-emulation listen mode
Status: Accepted
Category: Architecture
Tags: [architecture, hardware, nfc, cc1101, cap-bus, cross-hal, power]
Keywords: CC1101, SPWD, ST25R3916, listen mode, card emulation, power-down, cross-HAL coordination, RealNfcHAL, RealRfHAL, Cap CC1101+NFC
Summary: RealNfcHAL.emulate() strobes the CC1101 into SPWD power-down for the duration of NFC-A listen mode, since it shares the Cap's power/SPI bus with the ST25R3916 and on-device evidence links it to short-frame (ACK/NAK) reception failures. RealRfHAL wakes lazily on next real use rather than being eagerly re-initialized.
Related: ADR-0007
Date: 2026-12-01

---

## Context

Issue #225 (NFC card emulation) has a long-standing open defect, tracked in
`docs/superpowers/specs/2026-12-01-nfc-card-emulation-design.md`: real readers (Flipper Zero,
Proxmark3) never receive the 4-bit short-frame ACK/NAK that `RealNfcHAL` sends in response to Type 2
READ/WRITE commands during emulated listen mode, despite UID/ATQA/SAK and full-byte replies (e.g.
page-0 READ) arriving byte-correct. Three independent hypotheses for the short-frame failure were
investigated and ruled out with real-hardware evidence: register encoding/bit order (matches three
reference drivers), bit pattern (`0000` vs `1010` behave identically), and ST25R3916 modulation depth
(strongest setting made no difference).

The CardputerZero's "Cap CC1101+NFC" module puts a CC1101 Sub-1GHz radio and an ST25R3916 NFC
front-end on the same physical board, sharing power (GPIO26 `POWER_EN` + `EXT5V`, `Cc1101NfcPower` in
`flint/hal/real/cap_power.py`) and originally confirmed in ADR-0007's pinmap work. `RealRfHAL` never
puts the CC1101 into true power-down: every teardown path strobes `SIDLE` (0x36), which only halts
the synthesizer/modem — the crystal oscillator keeps running. The user's own hypothesis was that this
always-running CC1101 oscillator could be coupling RF/electrical noise into the ST25R3916's listen-mode
receiver, specifically affecting the short, weak 4-bit frames (full-byte CRC'd replies are more robust
to added noise).

A standalone diagnostic script (not part of the tool contract) was run on real hardware: bring up the
CC1101 via its normal `RealRfHAL._ensure_hw()` sequence, then strobe `SPWD` (0x39, stops the crystal
oscillator) while leaving the shared power rail enabled, then start flint normally and run the usual
isolated Proxmark3 short-frame test. Across two sessions this produced successful NAK reception 3 times
out of 9 attempts with the CC1101 asleep, versus 0 times out of 4 with it left in its normal
post-`SIDLE` state (oscillator running). This is suggestive, not conclusive — a 33% vs 0% split from
13 total trials does not rule out the improvement being partly coincidental, and the underlying
electrical mechanism (if real) is not characterized. The user was asked explicitly how to proceed given
this partial evidence and chose to implement the fix now, accepting the risk that CC1101 power-down is
only part of the root cause, rather than gathering more data first or leaving it a manual workaround.

## Decision

`RealNfcHAL.emulate()` takes an optional `cc1101_sleep`/`cc1101_wake` pair of zero-argument callables in
its constructor. When provided, `emulate()` calls `cc1101_sleep()` right before entering listen mode
and `cc1101_wake()` in its existing `finally` block, after `_exit_listen_mode()` — so the CC1101 is
left powered down for the entire time flint is actually listening for a reader, and is never left
asleep by an exception or early `stop()`.

`RealRfHAL` gains the two matching methods:

- **`sleep()`** — calls `self._ensure_hw()` (bringing the CC1101 up first if the Sub-GHz tool was never
  opened this session), strobes `SPWD` (0x39), and invalidates the cached `_mode`/`_freq_mhz` state.
- **`wake()`** — a no-op if the CC1101 was never brought up (`self._spi is None`); otherwise invalidates
  `_mode`/`_freq_mhz` only. It does **not** itself strobe or probe the chip.

Invalidating `_mode` is sufficient to "wake" the CC1101 safely: every real RF operation
(`scan_freq`/`rssi_at`/`receive`/`record`/`transmit`) already calls `_ensure_hw()` then `_configure()`,
and `_configure()` only re-runs the full `SRES` strobe + 150 ms settle + register reprogram
(`_reset_and_probe`'s sibling path) when `self._mode != mode`. Forcing that mismatch means the next
real Sub-GHz operation re-wakes and fully re-initializes the chip through a sequence already validated
on real hardware (SP3 Passo 1, 2026-09-25) — rather than this ADR inventing a new, hardware-timing-
sensitive wake procedure (CS-low pulse, oscillator-startup polling) that cannot be validated without
further device access. Concretely, **the CC1101 does not become active again the instant NFC emulation
stops** — it stays in `SPWD` until the next time something actually calls a Sub-GHz HAL operation, at
which point the existing reset path brings it fully back up before that operation proceeds. No code
currently polls the CC1101 while idle, so this lazy re-init is unobservable except as a few hundred
milliseconds of extra latency on the first Sub-GHz use after an NFC emulation session.

`flint/hal/assembly.py`'s `build_real_subhals()` wires this at construction time, binding
`RealNfcHAL(..., cc1101_sleep=rf_hal.sleep, cc1101_wake=rf_hal.wake)` since `rf_hal` (`RealRfHAL`) is
already constructed immediately before `nfc_hal` in that function. No new port/Protocol method is
added to `RfPort`/`NfcPort` in `flint/hal/ports.py`, and `MockRfHAL`/`MockNfcHAL` are untouched: the
coordination is a real-hardware-only concern with no observable mock behavior, and the existing direct
unit tests against `RealNfcHAL` (`tests/test_hal_real_nfc_emulate.py`) can verify the `sleep`/`wake`
calls with plain fake callables, consistent with how that constructor already takes `exec_fn`/`gpio`/
`ext5v`/`spi_factory` as plain optional callables/objects rather than typed ports.

## Consequences

- NFC card emulation keeps the CC1101 in `SPWD` for the full duration of listen mode, which the
  available evidence (3/9 vs 0/4) suggests improves, but does not guarantee, real-reader reception of
  short ACK/NAK frames. This must be re-validated on real hardware once deployed, and the design spec
  (`docs/superpowers/specs/2026-12-01-nfc-card-emulation-design.md`) must record whether the fix holds
  up outside the small diagnostic sample.
- The first Sub-GHz HAL operation after an NFC emulation session pays the existing ~150 ms `SRES`
  settle cost (the same cost already paid on a mode change today), instead of reusing whatever state
  the CC1101 was in before emulation started.
- If a future device profile's RF pins have no CC1101 (e.g. a board using a different sub-GHz
  transceiver, or `flipperone`'s no-keyboard profile), `cc1101_sleep`/`cc1101_wake` are simply omitted at
  the `assembly.py` call site and `RealNfcHAL.emulate()` runs exactly as it did before this ADR.
- This does not fully resolve issue #225's short-frame reception defect by itself (33% is not 100%);
  it is one contributing fix among what may be multiple causes, applied because the user explicitly
  chose to act on partial evidence rather than continue investigating before shipping anything.

## Alternatives Considered

1. **Gather more on-device trial data before deciding.** Rejected by explicit user choice: the user
   was asked and chose to implement now, accepting the risk that the CC1101 is only part of the cause,
   over spending more real-hardware sessions narrowing the confidence interval first.
2. **Leave it as a manual diagnostic workaround (run a separate script before starting flint).**
   Rejected: real-reader testing and any future on-device user of the Mimic feature would need to
   remember an undocumented manual step every time; folding it into `emulate()`'s own bring-up/teardown
   makes the mitigation unconditional instead of opt-in.
3. **Eagerly wake the CC1101 (full reset probe) as soon as `emulate()` exits, instead of lazily on next
   use.** Rejected: it would add a real but currently unvalidated hardware-timing sequence (immediate
   post-`SPWD` SPI access) for no behavioral benefit, since nothing reads from the CC1101 between
   emulation ending and the next genuine Sub-GHz use — the existing `_configure()` mode-mismatch path
   already handles that transition safely and is already proven on hardware.
