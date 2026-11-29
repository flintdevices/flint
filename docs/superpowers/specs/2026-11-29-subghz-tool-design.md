# Sub-GHz tool (subproject A): design

**Date:** 2026-11-29
**Status:** approved design, pending implementation plan
**Follow-ups:** #216 (B, protocols / Read decode), #217 (C, Add Manually), #218 (D, Frequency Analyzer), #219 (E, `.sub` database download), #220 (Geo tagging)

## Goal

Replace the scattered Sub-GHz capture/replay flow with a single Flipper-style **Sub-GHz** tool.
It is modelled on the `IR Remote` tool (`tools/ir/ir_remote.py`), and it takes its interaction
patterns from stock Flipper and Momentum firmware (`~/git/Momentum-Firmware`, commit `d3ba597`).

Subproject A delivers:

- **Read**: continuous listening with a signal history list (Momentum style).
- **Read RAW**: REC/STOP recording with a live waveform.
- **Saved**: a browser for Flipper `.sub` files in `~/.flint/subghz`, with Send / Rename / Delete.
- A Flipper `.sub` parser/writer, so files move freely between flint and Flipper/Momentum.
- One new HAL method, `rf_record`, for continuous capture.
- Removal of `tools/rf/rf_listen.py`. Its behaviour lives on in Read.

Out of scope for A, each tracked in its own issue: protocol decoders beyond Princeton,
Add Manually, Frequency Analyzer, database download, and GPS tagging. `rf_scan`,
`rf_spectrum`, `rf_signal_gen`, `rf_bruteforce` and `subghz_wardriving` are not changed.

## Hardware status (must be read first)

The CC1101 HAL (`flint/hal/real/rf.py`) was rewritten on 2026-11-28 as a port of Bruce's OOK
async modem. Its register state matches Bruce byte for byte, but **over-the-air RX/TX has never
been validated**. This tool will be the first real OTA test. Known hardware constraints:

- **OOK only.** FSK presets cannot be transmitted.
- **No live RSSI while receiving.** The OOK RX preset pins RSSI through AGC, so the UI shows
  no signal-strength meter during Listen/REC, and Read RAW has no RSSI threshold (Momentum has one).
- **Noise edge rate unknown.** The number of edges GDO0 produces with no signal present has not
  been measured. It bounds how long a REC can run (see `rf_record` limits).

## Architecture

### Files

| File | Responsibility |
|---|---|
| `tools/rf/subghz.py` | The `Sub-GHz` tool (`id = "subghz"`, category RF): screens, keys, worker threads |
| `tools/rf/_subfile.py` | Parse/write Flipper `.sub` files (RAW File and Key File). No drawing, no I/O beyond the path given |
| `tools/rf/_sublibrary.py` | Folder browsing under `~/.flint/subghz`, safe names, path-traversal guard, rename, delete. Mirrors `tools/ir/_library.py` |
| `tools/rf/_subsend.py` | Transmit rules: which `SubFile`s can go on air and the exact timing string. Pure logic |
| `tools/rf/_subhistory.py` | Read history: dedupe, counters, 50-entry cap. Pure logic |
| `flint/hal/ports.py`, `base.py`, `composite.py`, `real/rf.py`, `mock/rf.py` | New `record` method on `RfPort`, plus a `rf_record` passthrough |

Reused as-is: `tools/rf/protocols.py` (`try_decode`, `encode_princeton`), `tools/rf/_visuals.py`,
`tools/rf/ism_frequencies.py`, and the pixie widgets `StepTracker`, `FreqDial`, `RadarPulse`,
`ProgressBar`, `PulseTrain`, `ButtonPad`, `StringEditor` and `Modal`.

Removed: `tools/rf/rf_listen.py` and `tests/test_rf_listen.py`. References in `tests/test_rf_visuals.py`,
`tools/scripts/capture_screenshots.py` and `tools/CLAUDE.md` move to the new tool.

### HAL: `rf_record`

```python
def record(
    self,
    freq_mhz: float,
    stop: Callable[[], bool],
    on_pulses: Callable[[list[int]], None],
    max_s: float = 60.0,
) -> dict | None: ...
```

- Enters OOK RX at `freq_mhz` and converts GDO0 edges into signed µs durations until `stop()` is
  true, `max_s` elapses, or a pulse cap (`MAX_RECORD_PULSES = 200_000`) is reached.
- New pulses are passed to `on_pulses` in batches (from the calling worker thread) so the
  tool can draw a live waveform.
- Unlike `receive`, it does **not** split frames. Silences between repeats are kept, capped at
  100 ms each, and glitches under 60 µs are merged, as in `_build_frames`.
- Returns the same signal dict shape as `receive` (`protocol: "RAW"`, `preset`, `freq_hz`, `te`,
  `data`), plus `"truncated": True` when a limit stopped it. Returns `None` if nothing was captured.
- Returns the radio to IDLE in a `finally` block.
- The mock emits a deterministic pulse pattern in a few batches, honours `stop`, and returns a dict.

Two alternatives were rejected. Calling `rf_receive` in a loop from the tool loses edges between
calls and the timing between repeats, so it is not a real RAW. Exposing raw GPIO edges to the tool
would break the HAL boundary.

### `.sub` format

Two file types, both version 1:

```
Filetype: Flipper SubGhz RAW File
Version: 1
Frequency: 433920000
Preset: FuriHalSubGhzPresetOok650Async
Protocol: RAW
RAW_Data: 350 -1050 ...        (repeated lines, max 512 values per line)
```

```
Filetype: Flipper SubGhz Key File
Version: 1
Frequency: 433920000
Preset: FuriHalSubGhzPresetOok650Async
Protocol: Princeton
Bit: 24
Key: 00 00 00 00 00 95 D5 D4
TE: 400
```

- Unknown fields are preserved on rewrite (e.g. rename), so Momentum extras such as GPS
  coordinates survive a round trip.
- Malformed files raise `SubFileError` with a user-facing message. In the browser they are listed
  as "unreadable" and show the reason when opened.
- Custom presets (`FuriHalSubGhzPresetCustom` + `Custom_preset_data`) are parsed and treated as
  not transmittable in A.

### Transmit rules

| Source | What goes on air |
|---|---|
| RAW file / Read RAW recording | `RAW_Data` exactly as stored, one pass. The recording already contains the repeats |
| Princeton Key file / Read result decoded as Princeton | `encode_princeton(key, te)` frame repeated 10 times |
| Read result not decoded (single RAW frame) | That frame as is, the same as `rf_listen` today. No invented repeats |
| Key file with any other protocol | Blocked: "Protocol not supported yet" (see #216) |
| FSK or custom preset | Blocked: "This remote uses FSK, which flint can't send yet" |

Saving a Read result writes a **Key File** when it decoded as Princeton, and a **RAW File** otherwise.

Transmission runs on a worker thread. A second Send is ignored until the first one finishes.
While Read is listening, a Send pauses listening and resumes it afterwards (there is only one radio).

## Screens and keys

Key rules follow ADR-0012. F1 is reserved for Help, and every action is reachable with
OK + BACK + arrows. Post-capture actions use a one-row `ButtonPad` action bar (LEFT/RIGHT to
select, OK to run). TAB and F2 are shortcuts only.

Each screen answers the three beginner questions from `tools/CLAUDE.md` ("Rich visuals for
beginners"): where am I, what is the device doing, what did I get / what next.

### Home

A list with one plain-language line per entry:

- **Read**: "Catch a remote and see its code"
- **Read RAW**: "Record anything, replay it exactly"
- **Saved**: "Your recordings and keys"

Without a CC1101 (`has_cc1101=False`), a `draw_alert` reads "Sub-GHz radio not found. Attach the
Cap CC1101 and check RF Settings." Read and Read RAW are disabled, and Saved stays browsable.

### Read

| State | Visual | Keys |
|---|---|---|
| Tune | `StepTracker` Tune → Listen → Pick; `FreqDial` + `describe_frequency` line; "Press OK, then press your remote" | LEFT/RIGHT ±50 kHz, UP/DOWN band preset, OK listen, BACK home |
| Listening + history | Small `RadarPulse` + "Listening on 433.92…"; history list, newest first: protocol · short key · `×N` · age. Empty: "Press buttons on your remote. Each signal shows up here." | UP/DOWN select, OK open, BACK stop listening (confirm if any unsaved) |
| Signal detail | `PulseTrain`, protocol/key/bits/TE line, action bar **Send / Save** | OK run, TAB Save, BACK back to list (listening continues) |

History rules (`_subhistory.py`):

- Two entries are duplicates when they have the same protocol and key, or, for RAW, the same
  pulse count with every duration within ±20 %. A duplicate increments `×N` and refreshes the age.
- The cap is 50 entries. When it is full, the oldest entry is evicted.
- The listen worker calls `rf_receive` in a loop with a short timeout, so `stop` is checked
  frequently.

### Read RAW

| State | Visual | Keys |
|---|---|---|
| Idle | `StepTracker` Tune → Record → Result; `FreqDial`; "OK starts recording. Press your remote a few times, then OK to stop." | tuning as in Read, OK REC, BACK home |
| Recording | Blinking "REC" dot (`anim_phase`); scrolling `PulseTrain` of the tail of received pulses; elapsed time; `ProgressBar` toward `max_s` | OK stop, BACK stop and discard |
| Stopped | `PulseTrain` of the whole recording; "3.2 s · 1,840 pulses"; action bar **Send / Save / New** | OK run, TAB Save, BACK home (confirm if unsaved) |

When a limit stops the recording, the stopped screen shows "Recording limit reached".

### Sending (every screen)

A "SENDING" badge and an outward `RadarPulse` while the worker transmits, then a 2 s "Sent ✓" flash.

### Save / Rename

A `StringEditor` prefilled with a suggestion (`RAW_433.92_1129-1530` or `Princeton_433.92_…`).
OK saves and shows the notice "Saved to ~/.flint/subghz/…". BACK cancels. Names go through the
same sanitising rule as IR (`[A-Za-z0-9 ._()+-]`, max 32 chars). A name collision asks before
overwriting.

### Saved

- **Browser:** same navigation as the IR library (OK enters a folder or opens a file, BACK goes up,
  a letter jumps to the next item starting with it, TAB deletes, F2 is an alias). Each row shows a type icon
  (RAW / key / blocked) and the frequency on the right. When empty: "No recordings yet. Use Read or
  Read RAW, or copy .sub files to ~/.flint/subghz."
- **File view:** the filename as the header; a "433.92 MHz · Princeton · 24 bit" line; a `PulseTrain`
  preview (for Princeton, the encoded frame); action bar **Send / Rename / Delete** (TAB also deletes). If the file
  can't be sent, the reason replaces the Send button in plain language.

## Error handling

- HAL exceptions in RX/TX become a one-line notice, and the screen returns to its previous state.
- Errors never crash the tool. Every worker body is wrapped, and the error is posted back to the
  main thread through the tool's lock.
- Workers are orphaned through a generation counter (`_gen`, as in the IR tool), so a worker that
  finishes after `deinit` changes nothing.

## Testing

Automated (mock HAL, `make test`):

- `_subfile`: round-trip of RAW and Key files; fixtures from real Flipper and Momentum `.sub`
  files; multi-line `RAW_Data`; unknown fields preserved; malformed input raises `SubFileError`.
- `_sublibrary`: safe names, path-traversal rejection, rename collision, delete.
- `_subhistory`: dedupe (key and RAW tolerance), counter, cap and eviction.
- Transmit rules: RAW in one pass, Princeton ×10, FSK / unknown protocol / custom preset blocked
  with the right reason.
- `MockRfHAL.record`: honours `stop`, `max_s` and the pulse cap; `on_pulses` is called.
  `RealRfHAL.record` is tested against a fake GPIO that injects edges (gap capping, glitch merge,
  `truncated`).
- Tool contract: `init` < 16 ms, `deinit` idempotent, workers orphaned after `deinit`, Send pauses
  and resumes Read listening.
- The migrated `rf_listen` tests, `test_rf_visuals` entries and screenshot script entries.
- `make lint` clean; `ui-review` over every rendered state.

On device (needs a real 433 MHz remote, run by the user):

1. REC 10 s with no signal: record pulses per second and CPU use, then confirm or adjust `max_s` and
   `MAX_RECORD_PULSES`.
2. Read: pressing the remote produces history entries (decoded when it is Princeton).
3. Read RAW → Save → Saved → Send: the receiver reacts.
4. A `.sub` file captured on a Flipper or Momentum opens and transmits.

If OTA fails, diff against Bruce (`--rf-info`, `rf_capture.cpp`) before changing the tool. The
radio, not the UI, is the unvalidated layer.
