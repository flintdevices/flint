# Radio Detector (issue #175) — Hardware Spike Findings & Design

## Summary

flintdevices/issues-internal#175 asked whether flint can replicate Flipper One's
"Radio Detector": a raw-RF, per-channel energy view that finds a transmitter by
signal strength alone, independent of any packet decoding or network identity.
This document records the hardware investigation performed to answer that, and
the resulting design decision.

**Conclusion: a true 2.4 GHz Wi-Fi raw-RF detector is not implementable on this
hardware today.** But the underlying *feature* — a live per-frequency RSSI
sweep used to physically locate a transmitter — already exists in flint for
the Sub-GHz bands, shipped as `tools/rf/rf_spectrum.py`. The real, buildable
work in this issue is extending that existing tool's frequency coverage and
adding a band-switch control, not building anything new from scratch.

## Investigation: CYW43439 raw per-channel RF energy

The device's Wi-Fi chip (CYW43439, confirmed via `nexutil -V`) was investigated
for any IOVAR exposing raw per-channel energy (the `chanim_stats`-style
telemetry some Broadcom chips expose), reachable without decoding 802.11
frames — the mechanism Flipper One's screen is built on for 2.4 GHz.

Performed on a real CardputerZero device (`pi@cpz`), with safety as the
overriding concern given this chip's documented SDIO-bus-hang risk
(`nexmon_swap()`'s stock-firmware guard in `flint/hal/real/wifi.py`):

1. Confirmed the device was running **stock** firmware (`sha256sum` mismatch
   against the bundled nexmon-patched build) — any nexmon-specific ioctl
   against stock firmware is the documented hang risk, so no custom IOVAR was
   probed until this was fixed.
2. Activated nexmon firmware via the project's own safe helper
   (`flint-nexmon-activate` + reboot) and confirmed via `nexutil -V` /
   `dmesg` that the nexmon-patched build (`7.95.49 ... nexmon.org`) was
   actually loaded before probing anything.
3. Probed `chanim_stats` via `nexutil -g107 -vchanim_stats -l1024 -r`:
   response was zeroed/garbled.
4. **Control probes** with universally-supported standard IOVARs (`ver`,
   `cur_etheraddr`) returned the **identical garbled pattern** — proving the
   failure is not specific to `chanim_stats`. `nexutil`'s generic
   `WLC_GET_VAR` passthrough (`-g107`) does not reliably round-trip data on
   this chip/driver/firmware combination, and the tool never checks the
   ioctl's return code, so it can't even report *why*.
5. One further probe (`nexutil -w`, the dedicated `wl_cnt` counter dump —
   not the generic passthrough) hung the userspace process for the full
   120 s timeout. Verified via a second concurrent SSH session that the
   **SDIO bus itself did not hang** (`wlan0` stayed `UP`, the device stayed
   fully responsive) — only that one process was stuck in interruptible
   sleep and was safely killed (`kill -9`).
6. Firmware was reverted to stock and the device rebooted back to its normal
   idle state (hash-verified) before ending the investigation.

**Why this is a dead end for now:** nexmon was built against Android's
proprietary `bcmdhd` driver, which exposes a generic priv-ioctl passthrough
for arbitrary `WLC_GET_VAR` calls. The in-kernel mainline `brcmfmac` driver
used here needs a companion shim (`brcmfmac_cyw`, confirmed loaded via
`lsmod`) to provide any passthrough at all, and that shim's generic-IOVAR
path is evidently broken or incomplete — it works for nexmon's own
purpose-built options (`-V` revinfo, `-k` chanspec, `-m` monitor), which use
dedicated ioctl codes, but not for arbitrary named IOVARs. Getting a
definitive yes/no on `chanim_stats` support would require writing and
flashing a custom nexmon firmware patch that calls the IOVAR directly inside
the firmware/driver and surfaces the result via `dmesg` — real patch
development, not a spike, and still only ever answerable for the exact
firmware/driver combination on this one chip.

**Recommendation:** do not pursue CYW43439 channel-energy telemetry further
under this issue. If someone wants this specific capability later, it should
be its own tracked spike/issue scoped as nexmon firmware patch work, not UI
or tool work.

## What already exists: `rf_spectrum.py`

While investigating what hardware flint has that *can* do a raw-RF,
no-decoding sweep, `tools/rf/rf_spectrum.py` (CC1101 Sub-GHz) turned out to
already implement almost exactly Flipper One's Radio Detector UX, just for a
different band:

- Live bar-chart sweep of RSSI across a curated frequency table
  (`SpectrumBars` widget), continuously refreshed — the direct equivalent of
  the Flipper's live trace.
- "Lock" (`OK`/slot 1) stops the sweep and fine-tunes onto the current peak
  — the direct equivalent of homing in on "the sharp spike."
- `SignalMeter` + `FreqDial` give the plain-language strength/frequency
  readout the Flipper screen shows as a number.
- It is explicitly the reference implementation for "rich visuals" in
  `tools/CLAUDE.md`.

The gap against the Flipper screenshots is coverage, not concept: the sweep
table (`ISM_FREQUENCIES_MHZ` in `tools/rf/ism_frequencies.py`) only covers
300–440 MHz, while the CC1101 HAL (`flint/hal/real/rf.py`) already tunes and
antenna-switches correctly across four physical bands: 280–348, 378–464,
779–899, and 900–928 MHz (`_BANDS` in `rf.py`; antenna switch pins already
set per band in `_set_frequency`). `rf_rssi_at()` already works end-to-end
at any frequency in that full range — nothing new needed at the HAL layer.

`BAND_PRESETS_MHZ` (315.0, 433.92, 868.35, 915.0) and `_BAND_NOTES` already
describe all four bands in plain language, for a different tool (RF
Listen's single-frequency tuning) — RF Spectrum just never sweeps the upper
two.

## Design: Band switching for RF Spectrum

Extend `rf_spectrum.py` so it can sweep either of two curated bands and
switch between them with a key, directly matching the Flipper screenshots'
"5 GHz" band-switch button (ours: "868/915" vs "300-440" MHz, since flint has
no 2.4/5 GHz raw-RF source — see above):

1. **New low-band table**: add a curated `ISM_FREQUENCIES_HIGH_MHZ` tuple to
   `tools/rf/ism_frequencies.py` covering the 779–928 MHz segment (mirroring
   the existing 300–440 MHz table's density/spacing), alongside the existing
   `ISM_FREQUENCIES_MHZ` (renamed in spirit to "low band" but kept as the
   existing name for backward compatibility — other callers, `rf_scan.py`
   and `subghz_wardriving.py`, already depend on that exact name and must
   keep sweeping the low band only, unaffected by this change).
2. **Band selection state** in `RfSpectrumTool`: `self._band: int` (0 = low,
   1 = high), used to pick which table `_sweep_once`/`_axis_labels`
   operate on.
3. **New action-bar slot** ("Band") toggles `self._band` and calls
   `_reset_sweep()` (ADR-0022: a slot action, not `OK`/`TAB` — this is a
   mode toggle). The existing three slots are already Lock/Unlock (mirrors
   `OK`) and Reset; the unlocked view currently renders exactly two slots
   (`["Lock", "Reset"]`) so there is room for one more before the 5-slot
   cap. The locked view currently renders `["Unlock", "Reset"]` and does not
   need a Band slot (band switching only makes sense while sweeping).
4. **Header/body**: show which band is active next to the "RF SPECTRUM"
   title or just above the bars (plain text, no new widget) — e.g.
   "300–440 MHz" / "779–928 MHz" — since `_axis_labels()` already changes
   per band, a reader needs to know which one is on screen.
5. Switching bands clears `self._peak_idx`/`self._peak_rssi` and
   `self._rssi_by_freq` (same as the existing Reset action) so stale
   low-band peak data never displays while sweeping the high band.

No HAL changes — `rf_rssi_at()` and `_BANDS`-based antenna switching in
`flint/hal/real/rf.py` already cover both tables' frequencies correctly;
this is purely a tool/UI-layer change.

## Out of scope

- 2.4 GHz / 5 GHz Wi-Fi raw-RF detection (CYW43439 channel-energy telemetry)
  — confirmed infeasible without new nexmon firmware patch work; not
  pursued further here (see Investigation above).
- A waterfall (scrolling energy-over-time) view, shown in one of the Flipper
  screenshots underneath the live trace. `rf_spectrum.py`'s live bar chart
  already answers "where is the signal" each refresh; a waterfall is a
  separate, additive visualization with its own design questions (how much
  history, how it's drawn in the limited screen height) and is not blocking
  for a usable Radio Detector. Could be a future enhancement, not part of
  this change.
- A true continuous/arbitrary-frequency sweep (vs. the curated table
  approach `rf_spectrum.py` already uses) — the curated-table approach is
  an established, working pattern shared with `rf_scan.py` and
  `subghz_wardriving.py`; changing that approach project-wide is out of
  scope for this issue.

## Testing plan

- `tests/test_ism_frequencies.py` (new): assert the new high-band table is
  non-empty, sorted, and inside 779–928 MHz; assert the existing low-band
  table/behavior is untouched (regression guard for `rf_scan.py`/
  `subghz_wardriving.py`, which must keep using the low-band table only).
- `tests/test_rf_spectrum.py` (extend): band-toggle switches which table
  `_sweep_once` reads from; toggling resets `_rssi_by_freq`/`_peak_idx`;
  action bar shows the expected 3-slot label set in the unlocked view;
  existing tests (full-sweep, lock-refinement) keep passing unmodified —
  they exercise the low band, which keeps its current default-selected
  behavior.
- Manual verification on real hardware (flint-cli or headless run, per
  `AGENTS.md`'s CLI-first verification order) is not required for this
  change: it reuses the already-hardware-verified `rf_rssi_at()` path at
  frequencies within the CC1101's already-hardware-verified band table —
  no new HAL behavior to confirm.

## Tools affected (for PR description)

- **Directly affected:** `tools/rf/rf_spectrum.py` (new band-switch slot,
  band-aware sweep/axis logic).
- **Indirectly affected:** none — `tools/rf/ism_frequencies.py` gains a new
  table but its existing `ISM_FREQUENCIES_MHZ` export, consumed by
  `tools/rf/rf_scan.py` and `tools/rf/subghz_wardriving.py`, is unchanged.
