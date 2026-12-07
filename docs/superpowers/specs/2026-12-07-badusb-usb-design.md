# BadUSB via USB gadget — design

Status: approved for planning
Date: 2026-12-07
Resolves: [#92](https://github.com/flintdevices/flint/issues/92) `[13.1] BadUSB (DuckyScript)`
Related, not in scope here: [#123](https://github.com/flintdevices/flint/issues/123) `[22.1] BadUSB via BLE (BadKB)` — Phase 2, see "Non-goals" below.

## Summary

Add a `BadUSB` tool category that executes DuckyScript payloads against a USB-connected
target host, using the CardputerZero's dwc2 USB controller in peripheral (gadget) mode.
Payloads come from the user's own library or from a downloaded community database
(`UberGuidoZ/Flipper`'s `BadUSB/` folder, GPL-3.0, same source already used for IR and
Sub-GHz).

## Hardware prerequisite (confirmed on real hardware, 2026-12-07)

The CardputerZero has a single dwc2 USB 2.0 OTG controller (Broadcom/RPi CM0 SoC). By
default it drives the onboard GL852G USB hub (host mode), feeding USB-A, the left USB-C,
the HAT port, and the onboard Ethernet dongle. None of those connectors can carry gadget
(device) traffic in that mode — confirmed by binding a test HID gadget via configfs while
in this mode: the UDC stayed in `state: not attached` and the hub never dropped.

The board has a physical **Host/Slave USB switch on the left side** (undocumented in this
repo until now; found in the official M5Stack docs, not the schematic-derived docs under
`docs/cardputer/`). In **Slave** position, the dwc2 controller is wired directly to the
**right-side USB-C port** instead of the hub — the hub and everything behind it (USB-A,
left USB-C, HAT, Ethernet) goes dark. Confirmed live: with the switch in Slave and a real
computer plugged into the right-side USB-C, binding the same test gadget produced
`state: configured`, `new device is high-speed`, `new address N` in `dmesg`, and the host
computer enumerated it as a real HID keyboard (visually confirmed in Windows Device
Manager, `Bus reported device description: flint BadUSB test4`).

**User-facing consequence:** BadUSB only works with the switch in Slave and the cable in
the right-side USB-C port. The tool UI must state this as a precondition and detect/report
when `/dev/hidg0` is unavailable, rather than failing silently.

`config.txt` already has `dtoverlay=dwc2` active (bare, dual-role) — no device-tree change
needed. The mode selection is 100% physical (the switch), not something flint's software
decides or can override.

## Non-goals

- **BLE-based injection (BadKB, #123)** is a separate feature, tracked and scoped
  separately. Confirmed feasible on the real radio (BlueZ 5.82, BCM4343A2, live HCI
  `LE Set Advertise Enable → Status: Success`) — see the investigation comment on #123.
  It will reuse the DuckyScript parser, payload library, and tool UI shell from this spec,
  swapping only the HAL implementation (a new HOGP/GATT server, not yet written). Not
  designed here.
- Non-US keyboard layouts. The `layout` parameter on `hid_inject()` stays in the HAL
  signature for forward compatibility, but passing anything other than `"us"` raises
  `NotImplementedError` with a clear message — it must not silently behave as US like it
  does today.
- `USB Keylogger` (#93), `BadUSB Detector` (#94), `Auto-Clicker` (#95), `U2F Emulator`
  (#96), `USB Mass Storage` (#138) — all adjacent roadmap items that benefit from the
  gadget bring-up work done here (same dwc2/libcomposite/configfs foundation), but none
  are implemented by this spec.

## Architecture

```
tools/badusb/
  badusb.py       — @flint_tool, category "BadUSB": payload picker, download screen, run screen
  _ducky.py        — DuckyScript parser: script text -> abstract key-event sequence
  _payloaddb.py     — community payload downloader (extension layer, see below)

flint/core/
  _downloader.py    — base layer: generic chunked HTTP fetch, tarball extraction,
                       atomic directory replace, cancellation, typed errors
  _community_db.py  — extension layer: GitHub-specific fetch strategies built on
                       _downloader.py (tarball-whole-repo, tree-API-subdirectory)

flint/hal/
  ports.py          — HidPort protocol (unchanged shape, documented as the seam Phase 2 reuses)
  real/hid.py        — expanded USB HID usage-ID map (US layout)
  mock/hid.py         — mirrors the expanded coverage

tools/ir/_irdb.py    — refactored to a thin wrapper over _community_db.fetch_tarball
tools/rf/_subdb.py   — refactored to a thin wrapper over _community_db.fetch_tree_subdir
```

Imports follow the existing layer table: `tools/badusb/*` → `flint.hal.*`, `flint.ui.*`,
`flint.core.*`, same as every other tool category. `_ducky.py` has zero HAL/UI imports — it
only produces data and calls `ctx.hal.hid_inject(rendered_script, layout="us")`, which is
the exact seam Phase 2 (BLE) will reuse by providing a different `HidPort` implementation.

## Components

### 1. Downloader — base layer (`flint/core/_downloader.py`)

Extracted, behavior-preserving, from what `tools/ir/_irdb.py` and `tools/rf/_subdb.py`
already do today (no change to their observable behavior or existing tests):

- Chunked HTTP fetch with a byte-size ceiling and a progress callback
  (`on_progress(stage, done, total)`), used both for a single large file (tarball) and many
  small files (tree-API fetch)
- Tarball extraction with the existing safety guards: reject `..`/absolute/symlink/dotfile
  path segments, enforce per-file and total unpacked size limits
- Atomic destination replace: stage into a sibling temp dir, `rename()` into place, roll
  back to the previous tree on failure — exactly the `staging`/`old`/`rename` dance
  duplicated in both files today
- `DownloadError` (user-facing message) and `Cancelled`, raised the same way in both
  current call sites

This layer knows nothing about GitHub, commit refs, or file extensions.

### 2. Downloader — extension layer (`flint/core/_community_db.py`)

GitHub-specific fetch strategies, built on the base layer:

- `fetch_tarball(ref, url, dest, on_progress, should_stop, file_filter)` — whole-repo
  tarball via `codeload.github.com`, same strategy `_irdb.py` uses for
  `logickworkshop/Flipper-IRDB` today
- `fetch_tree_subdir(ref, subdir, tree_url, raw_base, dest, on_progress, should_stop, file_filter, workers=6)`
  — Git Trees API listing + per-file `raw.githubusercontent.com` fetch via a thread pool,
  same strategy `_subdb.py` uses for `UberGuidoZ/Flipper`'s `Sub-GHz/` today

`file_filter` replaces the hardcoded `.ir`/`.sub` suffix checks so each feature-specific
wrapper supplies its own (BadUSB's payload folder has no single consistent extension —
mixed `.txt`/no-extension DuckyScript files in the community repo).

### 3. Feature wrappers (unchanged behavior, new implementation)

- `tools/ir/_irdb.py` → calls `_community_db.fetch_tarball(...)` with its existing
  `IRDB_REF`/URL/`.ir` filter
- `tools/rf/_subdb.py` → calls `_community_db.fetch_tree_subdir(...)` with its existing
  `SUBDB_REF`/`Sub-GHz`/`.sub` filter
- `tools/badusb/_payloaddb.py` (new) → calls `_community_db.fetch_tree_subdir(...)`
  pointing at `UberGuidoZ/Flipper`'s `BadUSB/` folder, pinned to a commit ref, no single
  extension filter (accept regular files under a size cap, excluding the folder's own
  `ReadMe.md`)

Existing tests for `_irdb`/`_subdb` keep asserting the same observable behavior
(`download_database(dest, on_progress, should_stop) -> int`) — only their internals change
to delegate to the new layers.

### 4. HAL — `hid_inject()` expansion

`flint/hal/real/hid.py` and `flint/hal/mock/hid.py`:

- Extend the USB HID usage-ID table to the full US keyboard: digits `0`–`9`, punctuation
  (`-`, `=`, `[`, `]`, `\`, `;`, `'`, `,`, `.`, `/`, etc.), `F1`–`F12`, arrow keys,
  `INSERT`/`DELETE`/`HOME`/`END`/`PAGEUP`/`PAGEDOWN`/`CAPSLOCK`
- Support multiple modifiers combined with one key on a single DuckyScript line
  (`CTRL ALT DELETE`, `GUI r`, `ALT F4`) — the report byte already has a dedicated
  modifier byte, this is parser work (building the right 8-byte report) more than a HAL
  table change
- `layout` parameter: real HAL raises `NotImplementedError("only 'us' is supported")` for
  anything other than `"us"`, instead of silently ignoring it as today. Mock HAL keeps
  accepting any layout value (as today) since it is a no-op logger — this preserves
  `tests/test_hal_hid.py::test_mock_hid_inject_non_default_layout`.

`DEFAULT_DELAY`, `STRING_DELAY`, and `REPEAT` are DuckyScript-level timing/control
constructs, implemented in `tools/badusb/_ducky.py` (the parser calls `hid_inject()` once
per resolved line/string with delays already applied), not in the HAL.

### 5. USB gadget bring-up (packaging)

- New `flint-hid-gadget.service` (systemd oneshot, `Before=` the flint service), following
  the `flint-caps.service` pattern in `packaging/postinst`: creates the configfs gadget
  (generic idVendor/idProduct, one HID boot-keyboard function) and binds it to the UDC
  listed in `/sys/class/udc/`. Idempotent — checks whether the gadget directory already
  exists before recreating it.
- New udev rule `/lib/udev/rules.d/99-flint-hid.rules`: `KERNEL=="hidg*", MODE="0660", GROUP="flint-hid"`.
  New dedicated group (`groupadd --system flint-hid` in `postinst`, same place as the
  existing `for grp in video input tty gpio; do usermod -aG "$grp" ...` loop) — not reusing
  `input` or `gpio`, since this is a distinct capability.
- `docs/privilege-model.md`: new "Device-node access via udev" section (the doc only
  covers `setcap`/setuid/sudo today) plus a row for `flint-hid`.
- `docs/cardputer/hardware-cardputerzero.md`: new section documenting the Host/Slave USB
  switch (left side), its two positions, and which connector each one activates — this was
  missing from the schematic-derived docs entirely.

### 6. Tool / UI (`tools/badusb/badusb.py`)

- **Picker screen**: local payload library + downloaded community library, reusing the
  existing file-manager/library screen patterns (browse, rename, delete-with-confirm).
- **Download screen**: same inline state machine already used by `tools/rf/subghz.py`
  (`_key_download` / `_download_worker` / `confirm → running → done|error`, threaded
  worker posting progress into a dict the renderer reads) — no new widget, same pattern.
- **Precondition / run screen**: before allowing a run, the screen states the physical
  requirement in plain language ("Connect a cable to the right-side USB-C port. Flip the
  USB switch to Slave.") and checks whether `/dev/hidg0` is openable; if not, shows a
  `draw_alert` with that same guidance instead of a stack trace. During a run, a step
  indicator shows progress through the script lines.

## Data flow

```
Tool UI (selected payload)
  -> _ducky.parse(script_text) -> list of abstract events (press/release/string/delay)
  -> for each event: ctx.hal.hid_inject(rendered_line, layout="us")
  -> RealHidHAL / MockHidHAL
  -> /dev/hidg0 (real) or log line (mock)
```

## Error handling

- `/dev/hidg0` missing or not openable → `draw_alert` with the physical precondition
  (switch position + port), not a traceback or silent no-op.
- Download: the same three outcomes already used by Sub-GHz/IR — `Cancelled` (user backed
  out), `DownloadError` (shown as a message), any other exception (caught, shown as a
  message) — a run must never get stuck on "running".
- Invalid DuckyScript syntax → parse error surfaced before any key event is sent; never
  inject a partially-parsed script.

## Testing

- `FLINT_MOCK_HAL=1`, no hardware required:
  - `_ducky.py` parser: table of DuckyScript snippets → expected abstract event sequences,
    including multi-modifier lines and `DEFAULT_DELAY`/`REPEAT`
  - HAL contract: extend `tests/test_hal_hid.py` for the new key coverage and the
    `NotImplementedError` on non-`"us"` layout in the real HAL (mock keeps accepting any
    value)
  - `_downloader.py` / `_community_db.py`: the existing `_irdb`/`_subdb` test suites
    continue to pass unmodified against the refactored wrappers; new unit tests for the
    base layer's atomic-replace and cancellation behavior in isolation
  - Tool UI: picker/download/run screen navigation, `on_key` contract, action-bar label
    fit (`tests/test_action_bar_labels.py` coverage)
- Real hardware (per `docs/flint-cli.md`, CLI-first): the physical switch/port precondition
  was already validated manually in this investigation; `flint-cli` verification for this
  feature focuses on confirming `/dev/hidg0` detection and a real keystroke round-trip, not
  re-proving the hardware topology.

## Open questions carried into implementation (not blocking)

- Exact HID report format needs testing against a real host OS for multi-key rollover
  edge cases (holding `CTRL` across multiple subsequent key presses) — acceptable to
  discover during implementation, not a design blocker.
- Whether `flint-hid-gadget.service` should tear down the gadget on `flint`'s own shutdown,
  or leave it bound permanently (simpler, matches "the switch is the real on/off"). Leaning
  toward leaving it bound — implementation detail, not a design decision.
