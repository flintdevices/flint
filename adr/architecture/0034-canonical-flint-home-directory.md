# ADR-0034

Title: Canonical on-disk root — everything flint writes lives under ~/.flint
Status: Accepted
Category: Architecture
Tags: [storage, loot, filesystem, user-data, paths]
Keywords: flint_home, loot_dir, canonical directory, storage path, XDG, ~/.flint
Summary: All flint data outside its install directory — preferences,
hw_config, user libraries (NFC/IR/BadKB/Sub-GHz), the CLI auth token, the
key-value storage database, and loot — now lives under a single root,
`~/.flint`, resolved by `flint.core.paths.flint_home()`. Replaces three
parallel conventions (`~/.flint`, `~/flint` with no dot, and a hardcoded
`/root/loot` with a `~/loot` fallback) found while building Sprint 1's
Packet Sniffer and Loot Browser tools. Clean cutover, no migration of
existing on-disk data.
Related: ADR-0001 (HAL ports — StoragePort is a key/value store, not a
file-path accessor, which is why this lives outside the HAL)
Date: 2026-12-11

---

## Context

While building two new tools in the same sprint — Packet Sniffer (PCAP save)
and Loot Browser (reading everything other tools save) — both independently
needed "the directory flint saves captures to" and found there was no single
answer. Auditing the whole codebase turned up **three parallel conventions**
already in use, none of them backed by a HAL method:

1. **`~/.flint/...`** (dot-prefixed) — the majority convention, used by:
   - `flint/core/prefs.py` → `~/.flint/prefs.json`
   - `flint/core/hw_config.py` → `~/.flint/hw_config.json`
   - `tools/badkb/_config.py`, `_library.py` → `~/.flint/badkb/...`
   - `tools/ir/_library.py` → `~/.flint/ir`
   - `tools/nfc/_library.py`, `_keys.py` → `~/.flint/nfc/...`
   - `tools/rf/_sublibrary.py` → `~/.flint/subghz`
   - `tools/scripts/capture_*.py` (dev tooling) → `~/.flint/prefs.json`

2. **`~/flint/loot/...`** (no dot) — used only for loot, by:
   - `tools/wifi/probe_scan.py` → `~/flint/loot/ProbesDump`
   - `tools/wifi/multissid_tracker.py` → `~/flint/loot/MultiSSIDTracker`

3. **`/root/loot/...`**, hardcoded absolute, with a `~/loot/...` fallback on
   `PermissionError`/`OSError` — used by:
   - `tools/wifi/handshake_capture.py` → `/root/loot/Handshakes`
   - `tools/wifi/wpa_crack.py` → `/root/loot/CrackedWPA`,
     `/root/loot/Handshakes`, `/root/loot/wordlists`

Two more paths already followed the XDG Base Directory convention instead:
`flint/hal/real/storage.py`'s `storage.db` (`~/.local/share/flint/`) and
`flint/cli/main.py`'s auth token (`~/.config/flint/`).

Nothing in `flint/hal/ports.py`'s `StoragePort` protocol covers this:
`storage_get`/`storage_set`/`storage_delete` are a per-tool string key/value
store (used e.g. by `cctv_scanner.py` for small JSON blobs), not a
file-path accessor for arbitrary saves like a PCAP or a saved `.nfc` file.
Every tool above resorted to its own `Path.home()`-based constant because
there was nothing to call instead.

Convention #3's hardcoding of `/root/loot` (rather than something
`Path.home()`-relative) is itself a latent bug, not a deliberate choice: on
a real device flint runs as root, where `Path.home()` already resolves to
`/root`, so the absolute literal and the fallback existed only to paper over
non-root dev/emulator runs (WSL, CI) tripping `PermissionError` on `/root`.

## Decision

**`~/.flint` is the one canonical root for everything flint writes outside
its install directory**, resolved through a new tiny module,
`flint/core/paths.py`:

```python
def flint_home() -> Path:
    """$FLINT_HOME override, else ~/.flint."""

def loot_dir(*parts: str) -> Path:
    """<flint_home>/loot/<parts...>, created on demand."""
```

`$FLINT_HOME` exists purely as a test/dev override; production code calls
`flint_home()` and never reads the env var directly.

Rationale for `~/.flint` over the alternatives considered:

- It was already the majority convention (7 call sites vs. 2 for the no-dot
  loot variant and 2 for the hardcoded `/root/loot` variant).
- flint runs as a single-user appliance process (CardputerZero / RPi) with
  no other user-facing app sharing its home directory — the XDG split
  between `~/.config` and `~/.local/share` buys nothing here and would have
  meant touching the *same* number of call sites for no behavioral gain.
- `Path.home()`-relative was already how the two latent bugs under
  convention #3 should have been written from the start — `flint_home()`
  on its own fixes the dev/non-root case without the fallback-on-exception
  logic `handshake_capture.py` carried.

Resulting layout:

```
~/.flint/
  prefs.json
  hw_config.json
  token                       # flint CLI auth token (was ~/.config/flint/token)
  storage.db                  # StoragePort key/value store (was ~/.local/share/flint/)
  nfc/, ir/, badkb/, subghz/  # user libraries (unchanged — already canonical)
  loot/
    PacketSniffer/
    ProbesDump/
    MultiSSIDTracker/
    Handshakes/
    CrackedWPA/
    wordlists/
```

**Pwnagotchi's own handshake directory (`/root/loot/Pwnagotchi/handshakes`,
read by `wpa_crack.py`) is explicitly excluded.** That is a different
application's on-disk layout, not flint's own data — folding it into
`flint_home()` would be wrong regardless of which root flint picks for
itself.

**Clean cutover, no migration tooling.** Devices already in the field may
have data under the old paths; this ADR does not add migration logic to
read or move it. A user who needs the old data can move it manually. This
matches the project's standing preference against backwards-compatibility
shims — and avoids adding permanent migration code for what should be a
one-time transition.

## Consequences

- `tests/test_canonical_paths.py` greps `tools/` and `flint/` for the three
  banned patterns (`Path.home() / "flint"` without a dot, `~/.config/flint`,
  `~/.local/share/flint`, and any `/root/loot` literal outside a
  Pwnagotchi-related line) and fails CI if one reappears — the same
  enforcement style as `key-hint-guard`/`draw-guard`.
- `handshake_capture.py` loses its `_LOOT_DIR_FALLBACK` branch entirely;
  `flint_home()` being `Path.home()`-relative makes the root-vs-non-root
  distinction it existed for moot.
- `storage.db`'s and the CLI token's defaults move, but both already
  supported (`FLINT_STORAGE_PATH`) or need no override — only their
  *default* path changed, not their override mechanism.
- Future tools needing a save location must use `flint_home()`/`loot_dir()`
  from `flint.core.paths` rather than inventing a fourth convention.
