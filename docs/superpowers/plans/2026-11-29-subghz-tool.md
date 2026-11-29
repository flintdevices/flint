# Sub-GHz Tool (subproject A) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace `rf_listen` with one Flipper-style `Sub-GHz` tool (Read with history, Read RAW with REC/STOP, Saved `.sub` browser) backed by a new `rf_record` HAL method.

**Architecture:** Pure, drawing-free helper modules in `tools/rf/` (`_subfile` parse/write, `_subsend` transmit rules, `_sublibrary` file storage, `_subhistory` Read history), one tool module `tools/rf/subghz.py` with a screen state machine modelled on `tools/ir/ir_remote.py`, and one new HAL call `rf_record` (real CC1101 + mock) for continuous capture. Workers are orphaned through a generation counter; all radio calls are serialised by a `_radio` lock.

**Tech Stack:** Python 3.11+, Pillow via the pixie widget kit, pytest, ruff, mypy, flint's guard linters (draw, raw-color, key-hint, daemon).

**Spec:** `docs/superpowers/specs/2026-11-29-subghz-tool-design.md`

---

## Working environment

All work happens in the worktree `/home/marivaldo/git/flint-subghz` on branch `feat/subghz-tool`. Never edit `/home/marivaldo/git/flint` (that checkout is `main`).

The main checkout's venv has an editable install that points at the main checkout. Always run tests with `PYTHONPATH=.` from the worktree root, so the worktree's code wins:

```bash
cd /home/marivaldo/git/flint-subghz
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYTHONPATH=. .venv/bin/pytest <path> -v
```

## Repository rules that bite in this plan

- The render parameter is named `c`, never `draw`. The draw-guard linter flags `draw.text(...)` and `draw.rectangle(...)` in `tools/`.
- No PIL imports in tools. Colours come from `Theme` (`t.fg`, `t.muted`, `t.accent`, `t.bg`) or `SUCCESS`/`WARNING` from `flint.display.theme`.
- Every `threading.Thread(...)` in `tools/` passes `daemon=True` (daemon-guard).
- Hint labels never say `KEY1`..`KEY5` (key-hint-guard). Accept `KEY2` as a backend token next to `F2`.
- Key priority (ADR-0012): OK → BACK → TAB → F1 (Help, reserved) → F2. At most 3 hints per footer, because `ToolScreen` adds F1 Help as the 4th.
- `init()` < 16 ms. `RealRfHAL.capabilities()` powers up and probes the chip (> 250 ms), so it must run on a worker thread, never in `init()`.
- Every HAL method has a real implementation and a mock.

## File map

| File | Status | Responsibility |
|---|---|---|
| `tools/rf/_subfile.py` | create | `SubFile` dataclass; parse/write Flipper `.sub` RAW and Key files; `from_signal()` |
| `tools/rf/_subsend.py` | create | Transmit rules: `signal_for(sub) -> (signal, reason)` |
| `tools/rf/_sublibrary.py` | create | `~/.flint/subghz` storage: listing, resolve, save, rename, delete, name suggestions |
| `tools/rf/_subhistory.py` | create | Read history: dedupe, counters, 50-entry cap, row labels |
| `tools/rf/_visuals.py` | modify | Add `clip()` and `fit()` text helpers |
| `flint/hal/ports.py` | modify | `RfPort.record` |
| `flint/hal/base.py` | modify | Abstract `rf_record` |
| `flint/hal/composite.py` | modify | `rf_record` passthrough |
| `flint/hal/mock/rf.py` | modify | `MockRfHAL.record` |
| `flint/hal/real/rf.py` | modify | `_merge_glitches()` helper and `RealRfHAL.record` |
| `tools/rf/subghz.py` | create | The `Sub-GHz` tool |
| `tools/rf/rf_listen.py` | delete | Replaced by Read |
| `tests/test_subghz_subfile.py`, `tests/test_subghz_subsend.py`, `tests/test_subghz_library.py`, `tests/test_subghz_history.py`, `tests/test_subghz_tool.py` | create | Tests |
| `tests/test_hal_rf.py`, `tests/test_hal_real_rf.py` | modify | `record` tests |
| `tests/test_rf_listen.py` | delete | Migrated to `tests/test_subghz_tool.py` |
| `tests/test_rf_visuals.py`, `tools/scripts/capture_screenshots.py`, `tools/CLAUDE.md` | modify | Point at `subghz` instead of `rf_listen` |

Spec amendments made by this plan (already folded into the spec in Task 0):
- Transmit rules live in their own module, `_subsend.py`.
- Saved names may be up to 32 characters. The suggested `Princeton_433.92_1129-1530` is 26 characters.
- Delete in Saved (browser and file view) is on **TAB**, with F2 kept as an alias. This matches the current IR tool and ADR-0012 (no F2 while TAB is idle).

---

### Task 0: Environment and spec amendments

**Files:**
- Modify: `docs/superpowers/specs/2026-11-29-subghz-tool-design.md`

- [ ] **Step 1: Create the worktree venv**

```bash
cd /home/marivaldo/git/flint-subghz && make setup
```
Expected: ends with `pygame OK`.

- [ ] **Step 2: Baseline test run**

```bash
cd /home/marivaldo/git/flint-subghz && FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYTHONPATH=. .venv/bin/pytest tests/ -q -x
```
Expected: all pass. `test_init_returns_under_16ms` is known to be flaky on WSL2: re-run once before treating it as a failure.

- [ ] **Step 3: Amend the spec**

In the spec's "Files" table, add this row after the `_sublibrary.py` row:

```
| `tools/rf/_subsend.py` | Transmit rules: which `SubFile`s can go on air and the exact timing string. Pure logic |
```

In "Save / Rename", replace `max 24 chars` with `max 32 chars`.

In "Saved", replace `F2 deletes` with `TAB deletes (F2 is an alias)`, and in the file view add: `TAB also deletes.`

- [ ] **Step 4: Commit**

```bash
git add docs/superpowers/specs/2026-11-29-subghz-tool-design.md
git commit -m "docs(rf): amend Sub-GHz spec with transmit module, name length and delete key

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 1: `.sub` file model, parser and writer

**Files:**
- Create: `tools/rf/_subfile.py`
- Test: `tests/test_subghz_subfile.py`

- [ ] **Step 1: Write the failing tests**

```python
"""Flipper .sub parse/write — RAW and Key files, round trips, errors."""
import pytest

from tools.rf._subfile import (
    DEFAULT_PRESET, KEY_FILETYPE, RAW_FILETYPE, RAW_VALUES_PER_LINE, SubFile, SubFileError,
    dumps, from_signal, is_princeton, load, parse, save,
)

RAW_TEXT = """Filetype: Flipper SubGhz RAW File
Version: 1
Frequency: 433920000
Preset: FuriHalSubGhzPresetOok650Async
Protocol: RAW
RAW_Data: 350 -1050 350 -1050
RAW_Data: 1050 -350
"""

KEY_TEXT = """Filetype: Flipper SubGhz Key File
Version: 1
Frequency: 433920000
Preset: FuriHalSubGhzPresetOok650Async
Protocol: Princeton
Bit: 24
Key: 00 00 00 00 00 95 D5 D4
TE: 400
Latitute: 38.7223
Longitude: -9.1393
"""

CUSTOM_TEXT = """Filetype: Flipper SubGhz RAW File
Version: 1
Frequency: 433920000
Preset: FuriHalSubGhzPresetCustom
Custom_preset_module: CC1101
Custom_preset_data: 02 0D 03 07
Protocol: RAW
RAW_Data: 100 -200
"""


def test_parse_raw_joins_every_raw_data_line():
    sub = parse(RAW_TEXT)
    assert sub.is_raw
    assert sub.frequency == 433_920_000
    assert sub.preset == DEFAULT_PRESET
    assert sub.raw == [350, -1050, 350, -1050, 1050, -350]


def test_parse_key_file():
    sub = parse(KEY_TEXT)
    assert not sub.is_raw
    assert sub.protocol == "Princeton"
    assert (sub.bits, sub.key, sub.te) == (24, 0x95D5D4, 400)


def test_unknown_fields_survive_a_round_trip():
    sub = parse(KEY_TEXT)
    assert ("Latitute", "38.7223") in sub.extra
    again = parse(dumps(sub))
    assert again.extra == sub.extra
    assert (again.key, again.bits, again.te) == (sub.key, sub.bits, sub.te)


def test_custom_preset_fields_stay_right_after_preset():
    text = dumps(parse(CUSTOM_TEXT))
    lines = text.splitlines()
    i = lines.index("Preset: FuriHalSubGhzPresetCustom")
    assert lines[i + 1].startswith("Custom_preset_module:")
    assert lines[i + 2].startswith("Custom_preset_data:")


def test_dumps_raw_splits_long_recordings_into_lines():
    sub = SubFile(frequency=433_920_000, raw=[100, -100] * RAW_VALUES_PER_LINE)
    text = dumps(sub)
    assert text.startswith(f"Filetype: {RAW_FILETYPE}\n")
    data_lines = [ln for ln in text.splitlines() if ln.startswith("RAW_Data:")]
    assert len(data_lines) == 2
    assert parse(text).raw == sub.raw


def test_dumps_key_writes_eight_hex_bytes():
    sub = SubFile(frequency=315_000_000, protocol="Princeton", bits=24, key=0xABCDE1, te=350)
    text = dumps(sub)
    assert f"Filetype: {KEY_FILETYPE}" in text
    assert "Key: 00 00 00 00 00 AB CD E1" in text


@pytest.mark.parametrize("text,needle", [
    ("Filetype: IR signals file\nVersion: 1\n", "Not a Sub-GHz file"),
    ("Filetype: Flipper SubGhz RAW File\nVersion: 1\nProtocol: RAW\nRAW_Data: 1 -1\n", "Frequency"),
    ("Filetype: Flipper SubGhz RAW File\nVersion: 1\nFrequency: 433920000\nProtocol: RAW\n", "RAW_Data"),
    ("Filetype: Flipper SubGhz RAW File\nVersion: 1\nFrequency: 433920000\nProtocol: RAW\nRAW_Data: 1 x\n", "RAW_Data"),
    ("Filetype: Flipper SubGhz Key File\nVersion: 1\nFrequency: 433920000\nProtocol: CAME\nBit: 12\n", "key"),
])
def test_malformed_files_raise_a_readable_error(text, needle):
    with pytest.raises(SubFileError) as exc:
        parse(text)
    assert needle.lower() in str(exc.value).lower()


def test_save_and_load_round_trip(tmp_path):
    path = tmp_path / "a" / "gate.sub"
    save(path, parse(KEY_TEXT))
    assert load(path).key == 0x95D5D4
    assert not (tmp_path / "a" / "gate.sub.tmp").exists()


def test_load_missing_file_raises_subfile_error(tmp_path):
    with pytest.raises(SubFileError):
        load(tmp_path / "nope.sub")


def test_from_signal_turns_a_princeton_decode_into_a_key_file():
    sig = {"freq_hz": 433_920_000, "protocol": "Princeton (EV1527)", "key": 0xABCDE1,
           "bit_len": 24, "te": 350, "data": "1 -1", "preset": "FuriHalSubGhzPresetOok650Async"}
    sub = from_signal(sig)
    assert (sub.protocol, sub.key, sub.bits, sub.te) == ("Princeton", 0xABCDE1, 24, 350)


def test_from_signal_keeps_undecoded_captures_as_raw_and_fixes_bogus_presets():
    sub = from_signal({"freq_hz": 315_000_000, "protocol": "RcSwitch", "preset": "1",
                       "data": "350 -1050 1050 -350"})
    assert sub.is_raw
    assert sub.raw == [350, -1050, 1050, -350]
    assert sub.preset == DEFAULT_PRESET


def test_is_princeton():
    assert is_princeton("Princeton")
    assert is_princeton("Princeton (EV1527)")
    assert not is_princeton("CAME")
```

- [ ] **Step 2: Run the tests and verify they fail**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_subghz_subfile.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'tools.rf._subfile'`

- [ ] **Step 3: Implement `tools/rf/_subfile.py`**

```python
"""Flipper ``.sub`` files: parse and write (no drawing, no hardware).

Two file types are supported, both ``Version: 1``:

* ``Flipper SubGhz RAW File``: ``RAW_Data`` lines of signed microsecond durations
  (positive = carrier on, negative = off), the same format as flint's signal["data"].
* ``Flipper SubGhz Key File``: ``Protocol`` / ``Bit`` / ``Key`` / ``TE``.

Unknown fields are kept in order and written back, so Momentum extras such as
GPS coordinates survive a round trip.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

RAW_FILETYPE = "Flipper SubGhz RAW File"
KEY_FILETYPE = "Flipper SubGhz Key File"
DEFAULT_PRESET = "FuriHalSubGhzPresetOok650Async"
RAW_VALUES_PER_LINE = 512
_KNOWN = {"Filetype", "Version", "Frequency", "Preset", "Protocol", "RAW_Data", "Bit", "Key", "TE"}
_PRESET_PREFIX = "FuriHalSubGhzPreset"


class SubFileError(Exception):
    """A .sub file flint cannot read. The message is fit for the user."""


@dataclass
class SubFile:
    frequency: int                                   # Hz
    preset: str = DEFAULT_PRESET
    protocol: str = "RAW"
    raw: list[int] = field(default_factory=list)     # RAW files only
    bits: int | None = None                          # Key files only
    key: int | None = None
    te: int | None = None
    extra: list[tuple[str, str]] = field(default_factory=list)

    @property
    def is_raw(self) -> bool:
        return self.protocol == "RAW"

    @property
    def freq_mhz(self) -> float:
        return self.frequency / 1_000_000


def is_princeton(protocol: str) -> bool:
    return protocol.split(" ")[0] == "Princeton"


def parse(text: str) -> SubFile:
    fields: list[tuple[str, str]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, _, val = line.partition(":")
        fields.append((key.strip(), val.strip()))
    scalars = {k: v for k, v in fields if k != "RAW_Data"}
    filetype = scalars.get("Filetype", "")
    if filetype not in (RAW_FILETYPE, KEY_FILETYPE):
        raise SubFileError(f"Not a Sub-GHz file ({filetype or 'no Filetype'}).")
    try:
        frequency = int(scalars["Frequency"])
    except (KeyError, ValueError):
        raise SubFileError("Missing or bad Frequency.") from None
    sub = SubFile(frequency=frequency, preset=scalars.get("Preset", DEFAULT_PRESET),
                  protocol=scalars.get("Protocol", "RAW"))
    if sub.is_raw:
        try:
            sub.raw = [int(x) for k, v in fields if k == "RAW_Data" for x in v.split()]
        except ValueError:
            raise SubFileError("Bad RAW_Data values.") from None
        if not sub.raw:
            raise SubFileError("RAW file has no RAW_Data.")
    else:
        try:
            sub.bits = int(scalars["Bit"])
            sub.key = int(scalars["Key"].replace(" ", ""), 16)
            sub.te = int(scalars["TE"]) if "TE" in scalars else None
        except (KeyError, ValueError):
            raise SubFileError(f"Bad {sub.protocol} key data.") from None
    sub.extra = [(k, v) for k, v in fields if k not in _KNOWN]
    return sub


def dumps(sub: SubFile) -> str:
    lines = [
        f"Filetype: {RAW_FILETYPE if sub.is_raw else KEY_FILETYPE}",
        "Version: 1",
        f"Frequency: {sub.frequency}",
        f"Preset: {sub.preset}",
    ]
    lines += [f"{k}: {v}" for k, v in sub.extra if k.startswith("Custom_preset")]
    lines.append(f"Protocol: {sub.protocol}")
    if sub.is_raw:
        for i in range(0, len(sub.raw), RAW_VALUES_PER_LINE):
            chunk = sub.raw[i:i + RAW_VALUES_PER_LINE]
            lines.append("RAW_Data: " + " ".join(str(d) for d in chunk))
    else:
        lines.append(f"Bit: {sub.bits}")
        key_bytes = (sub.key or 0).to_bytes(8, "big")
        lines.append("Key: " + " ".join(f"{b:02X}" for b in key_bytes))
        if sub.te is not None:
            lines.append(f"TE: {sub.te}")
    lines += [f"{k}: {v}" for k, v in sub.extra if not k.startswith("Custom_preset")]
    return "\n".join(lines) + "\n"


def load(path: Path) -> SubFile:
    try:
        text = path.read_text(errors="replace")
    except OSError as exc:
        raise SubFileError(f"Can't read file: {exc.strerror or exc}") from None
    return parse(text)


def save(path: Path, sub: SubFile) -> None:
    """Write atomically (tmp file + replace)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(dumps(sub))
    tmp.replace(path)


def from_signal(signal: dict) -> SubFile:
    """A HAL signal dict (after try_decode) as a SubFile: Princeton → Key file, else RAW."""
    freq = int(signal.get("freq_hz") or 433_920_000)
    preset = str(signal.get("preset") or "")
    if not preset.startswith(_PRESET_PREFIX):
        preset = DEFAULT_PRESET
    if is_princeton(str(signal.get("protocol", ""))) and signal.get("key") is not None:
        return SubFile(frequency=freq, preset=preset, protocol="Princeton",
                       bits=int(signal.get("bit_len") or 24), key=int(signal["key"]),
                       te=int(signal.get("te") or 350))
    try:
        raw = [int(x) for x in str(signal.get("data", "")).split()]
    except ValueError:
        raw = []
    return SubFile(frequency=freq, preset=preset, protocol="RAW", raw=raw)
```

- [ ] **Step 4: Run the tests and verify they pass**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_subghz_subfile.py -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add tools/rf/_subfile.py tests/test_subghz_subfile.py
git commit -m "feat(rf): parse and write Flipper .sub RAW and Key files

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 2: Transmit rules

**Files:**
- Create: `tools/rf/_subsend.py`
- Test: `tests/test_subghz_subsend.py`

- [ ] **Step 1: Write the failing tests**

```python
"""What a SubFile puts on the air."""
from tools.rf import _subsend
from tools.rf._subfile import SubFile
from tools.rf.protocols import encode_princeton


def _raw(**kw):
    return SubFile(frequency=433_920_000, raw=[350, -1050, 1050, -350], **kw)


def test_raw_goes_out_exactly_as_recorded_in_one_pass():
    signal, reason = _subsend.signal_for(_raw())
    assert reason is None
    assert signal["data"] == "350 -1050 1050 -350"
    assert signal["freq_hz"] == 433_920_000


def test_princeton_key_is_encoded_and_repeated_ten_times():
    sub = SubFile(frequency=433_920_000, protocol="Princeton", bits=24, key=0xABCDE1, te=400)
    signal, reason = _subsend.signal_for(sub)
    assert reason is None
    frame = encode_princeton(0xABCDE1, te=400)
    assert signal["data"] == " ".join([frame] * _subsend.PRINCETON_REPEATS)
    assert _subsend.PRINCETON_REPEATS == 10


def test_princeton_with_a_bit_count_we_cannot_encode_is_blocked():
    sub = SubFile(frequency=433_920_000, protocol="Princeton", bits=12, key=1, te=400)
    signal, reason = _subsend.signal_for(sub)
    assert signal is None and "Princeton" in reason


def test_other_protocols_are_blocked_with_their_name():
    sub = SubFile(frequency=433_920_000, protocol="CAME", bits=12, key=1, te=320)
    signal, reason = _subsend.signal_for(sub)
    assert signal is None
    assert reason == "Protocol not supported yet: CAME"


def test_fsk_presets_are_blocked():
    signal, reason = _subsend.signal_for(_raw(preset="FuriHalSubGhzPreset2FSKDev476Async"))
    assert signal is None and reason == _subsend.REASON_FSK


def test_custom_presets_are_blocked():
    signal, reason = _subsend.signal_for(_raw(preset="FuriHalSubGhzPresetCustom"))
    assert signal is None and reason == _subsend.REASON_CUSTOM


def test_empty_raw_is_blocked():
    signal, reason = _subsend.signal_for(SubFile(frequency=433_920_000))
    assert signal is None and reason == _subsend.REASON_EMPTY
```

- [ ] **Step 2: Run the tests and verify they fail**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_subghz_subsend.py -v`
Expected: FAIL with `ImportError: cannot import name '_subsend'`

- [ ] **Step 3: Implement `tools/rf/_subsend.py`**

```python
"""Transmit rules for .sub files: what goes on air, or why it can't (no hardware).

* RAW: sent exactly as stored, one pass. A REC/STOP recording already holds the repeats.
* Princeton 24-bit key: encoded frame repeated PRINCETON_REPEATS times (Flipper's default).
* Everything else (other protocols, FSK or custom presets) is blocked with a reason
  the UI shows as is. The CC1101 HAL is OOK-only today.
"""
from __future__ import annotations

from tools.rf._subfile import SubFile, is_princeton
from tools.rf.protocols import encode_princeton

PRINCETON_REPEATS = 10
REASON_FSK = "This remote uses FSK, which flint can't send yet."
REASON_CUSTOM = "This file uses a custom radio preset flint can't send yet."
REASON_EMPTY = "This recording is empty."
_REASON_PROTOCOL = "Protocol not supported yet: {}"


def signal_for(sub: SubFile) -> tuple[dict | None, str | None]:
    """(HAL signal dict, None) when sendable, else (None, user-facing reason)."""
    if "Custom" in sub.preset:
        return None, REASON_CUSTOM
    if "Ook" not in sub.preset:
        return None, REASON_FSK
    if sub.is_raw:
        if not sub.raw:
            return None, REASON_EMPTY
        data = " ".join(str(d) for d in sub.raw)
    elif is_princeton(sub.protocol) and sub.key is not None and sub.bits in (None, 24):
        frame = encode_princeton(sub.key, te=sub.te or 350)
        data = " ".join([frame] * PRINCETON_REPEATS)
    else:
        return None, _REASON_PROTOCOL.format(sub.protocol)
    return {
        "freq_hz": sub.frequency,
        "protocol": sub.protocol,
        "preset": sub.preset,
        "key": sub.key or 0,
        "bit_len": sub.bits or 0,
        "te": sub.te or 0,
        "data": data,
        "manufacturer": "Unknown",
    }, None
```

- [ ] **Step 4: Run the tests and verify they pass**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_subghz_subsend.py -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add tools/rf/_subsend.py tests/test_subghz_subsend.py
git commit -m "feat(rf): add Sub-GHz transmit rules for RAW and Princeton files

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 3: File library

**Files:**
- Create: `tools/rf/_sublibrary.py`
- Test: `tests/test_subghz_library.py`

- [ ] **Step 1: Write the failing tests**

```python
"""~/.flint/subghz storage: listing, names, save/rename/delete, traversal guard."""
import time

import pytest

from tools.rf._subfile import SubFile, load
from tools.rf._sublibrary import MAX_NAME, SubLibrary, clean_name, suggest_name


def _sub():
    return SubFile(frequency=433_920_000, raw=[350, -1050])


def test_clean_name_strips_unsafe_characters_and_caps_length():
    assert clean_name("  ../gate/../x  ") == "..gate..x"
    assert clean_name("a" * 50) == "a" * MAX_NAME
    assert MAX_NAME == 32


def test_suggest_name_uses_protocol_frequency_and_time():
    when = time.mktime((2026, 11, 29, 15, 30, 0, 0, 0, -1))
    assert suggest_name(_sub(), when) == "RAW_433.92_1129-1530"
    key = SubFile(frequency=315_000_000, protocol="Princeton", bits=24, key=1, te=350)
    assert suggest_name(key, when) == "Princeton_315.00_1129-1530"


def test_save_then_listing_and_resolve(tmp_path):
    lib = SubLibrary(tmp_path)
    path = lib.save(_sub(), "Gate")
    assert path == tmp_path / "Gate.sub"
    (tmp_path / "Flipper").mkdir()
    (tmp_path / "notes.txt").write_text("x")
    assert lib.listing() == (["Flipper"], ["Gate.sub"])
    assert lib.resolve((), "Gate.sub") == path
    assert load(path).raw == [350, -1050]


def test_save_refuses_to_overwrite_unless_asked(tmp_path):
    lib = SubLibrary(tmp_path)
    lib.save(_sub(), "Gate")
    with pytest.raises(FileExistsError):
        lib.save(_sub(), "Gate")
    lib.save(SubFile(frequency=315_000_000, raw=[1, -1]), "Gate", overwrite=True)
    assert load(tmp_path / "Gate.sub").frequency == 315_000_000


def test_save_rejects_an_empty_name(tmp_path):
    with pytest.raises(ValueError):
        SubLibrary(tmp_path).save(_sub(), "///")


def test_rename_keeps_content_and_refuses_collisions(tmp_path):
    lib = SubLibrary(tmp_path)
    a = lib.save(_sub(), "A")
    lib.save(_sub(), "B")
    with pytest.raises(FileExistsError):
        lib.rename(a, "B")
    new = lib.rename(a, "Front gate")
    assert new == tmp_path / "Front gate.sub" and not a.exists()
    assert load(new).raw == [350, -1050]


def test_resolve_blocks_path_traversal(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (tmp_path / "secret.sub").write_text("x")
    lib = SubLibrary(root)
    assert lib.resolve((), "../secret.sub") is None
    assert lib.resolve(("..",), "secret.sub") is None


def test_delete_only_touches_files_inside_the_root(tmp_path):
    root = tmp_path / "root"
    lib = SubLibrary(root)
    inside = lib.save(_sub(), "A")
    outside = tmp_path / "keep.sub"
    outside.write_text("x")
    lib.delete(outside)
    lib.delete(inside)
    assert outside.exists() and not inside.exists()
```

- [ ] **Step 2: Run the tests and verify they fail**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_subghz_library.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'tools.rf._sublibrary'`

- [ ] **Step 3: Implement `tools/rf/_sublibrary.py`**

```python
"""Saved Sub-GHz signals: a browsable tree of Flipper ``.sub`` files (no drawing).

Everything lives under ``~/.flint/subghz``. New captures are saved at the top level;
sub-folders (e.g. files copied from a Flipper) are browsable. Files are plain Flipper
``.sub``, so they can be copied to and from a Flipper or Momentum.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from tools.rf._subfile import SubFile, save

USER_ROOT = Path.home() / ".flint" / "subghz"
MAX_NAME = 32
_SAFE = re.compile(r"[^A-Za-z0-9 ._()+-]")


def clean_name(name: str) -> str:
    return " ".join(_SAFE.sub("", name).split())[:MAX_NAME]


def suggest_name(sub: SubFile, when: float | None = None) -> str:
    stamp = time.strftime("%m%d-%H%M", time.localtime(when))
    proto = "RAW" if sub.is_raw else sub.protocol.split(" ")[0]
    return clean_name(f"{proto}_{sub.freq_mhz:.2f}_{stamp}")


class SubLibrary:
    def __init__(self, user_root: Path | None = None) -> None:
        self.user_root = USER_ROOT if user_root is None else user_root

    def _inside(self, path: Path) -> bool:
        return self.user_root.resolve() in path.resolve().parents

    def listing(self, rel: tuple[str, ...] = ()) -> tuple[list[str], list[str]]:
        """(folders, .sub files) at ``rel``, case-insensitively sorted."""
        d = self.user_root.joinpath(*rel)
        if not d.is_dir() or (rel and not self._inside(d / "x")):
            return [], []
        folders = [p.name for p in d.iterdir() if p.is_dir() and not p.name.startswith(".")]
        files = [p.name for p in d.iterdir()
                 if p.is_file() and p.suffix.lower() == ".sub" and not p.name.startswith(".")]
        return sorted(folders, key=str.lower), sorted(files, key=str.lower)

    def resolve(self, rel: tuple[str, ...], filename: str) -> Path | None:
        p = self.user_root.joinpath(*rel, filename)
        if p.is_file() and self._inside(p):
            return p
        return None

    def path_for(self, name: str) -> Path:
        clean = clean_name(name)
        if not clean:
            raise ValueError("name must not be empty")
        return self.user_root / f"{clean}.sub"

    def save(self, sub: SubFile, name: str, *, overwrite: bool = False) -> Path:
        path = self.path_for(name)
        if path.exists() and not overwrite:
            raise FileExistsError(path.name)
        save(path, sub)
        return path

    def rename(self, path: Path, name: str) -> Path:
        clean = clean_name(name)
        if not clean:
            raise ValueError("name must not be empty")
        new = path.with_name(f"{clean}.sub")
        if new == path:
            return path
        if new.exists():
            raise FileExistsError(new.name)
        path.rename(new)
        return new

    def delete(self, path: Path) -> None:
        if self._inside(path):
            path.unlink(missing_ok=True)
```

- [ ] **Step 4: Run the tests and verify they pass**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_subghz_library.py -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add tools/rf/_sublibrary.py tests/test_subghz_library.py
git commit -m "feat(rf): add ~/.flint/subghz library for saved .sub files

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 4: Read history

**Files:**
- Create: `tools/rf/_subhistory.py`
- Modify: `tools/rf/_visuals.py` (add `clip`, `fit`)
- Test: `tests/test_subghz_history.py`

- [ ] **Step 1: Write the failing tests**

```python
"""Read history: dedupe, counters, cap, labels."""
from tools.rf._subhistory import SignalHistory, entry_label, entry_tag, same_signal
from tools.rf._visuals import clip


def _key(k):
    return {"protocol": "Princeton (EV1527)", "key": k, "bit_len": 24, "te": 350,
            "data": "350 -10850"}


def _raw(*d):
    return {"protocol": "RAW", "key": 0, "data": " ".join(str(x) for x in d)}


def test_same_key_is_a_duplicate_other_key_is_not():
    assert same_signal(_key(1), _key(1))
    assert not same_signal(_key(1), _key(2))


def test_raw_duplicates_tolerate_twenty_percent():
    assert same_signal(_raw(350, -1050, 1050), _raw(400, -1000, 1100))
    assert not same_signal(_raw(350, -1050, 1050), _raw(500, -1050, 1050))
    assert not same_signal(_raw(350, -1050), _raw(350, -1050, 1050))
    assert not same_signal(_raw(350, -1050), _raw(-350, 1050))


def test_add_dedupes_counts_and_moves_to_top():
    h = SignalHistory()
    h.add(_key(1), 1.0)
    h.add(_key(2), 2.0)
    e = h.add(_key(1), 3.0)
    assert len(h) == 2
    assert h.entries[0] is e and e.count == 2 and e.last_seen == 3.0


def test_cap_evicts_the_oldest():
    h = SignalHistory(cap=3)
    for k in range(5):
        h.add(_key(k), float(k))
    assert [e.signal["key"] for e in h.entries] == [4, 3, 2]


def test_unsaved_tracking_and_clear():
    h = SignalHistory()
    assert not h.has_unsaved()
    e = h.add(_key(1), 0.0)
    assert h.has_unsaved()
    e.saved = True
    assert not h.has_unsaved()
    h.clear()
    assert len(h) == 0


def test_labels_and_tags():
    h = SignalHistory()
    e = h.add(_key(0x95D5D4), 0.0)
    assert entry_label(e) == "Princeton 95D5D4"
    assert entry_tag(e, 5.0) == "5s"
    h.add(_key(0x95D5D4), 0.0)
    assert entry_tag(e, 125.0) == "x2 2m"
    r = h.add(_raw(350, -1050, 1050), 0.0)
    assert entry_label(r) == "RAW 3 pulses"


def test_clip():
    assert clip("abcdef", 4) == "abc…"
    assert clip("abc", 4) == "abc"
```

- [ ] **Step 2: Run the tests and verify they fail**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_subghz_history.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'tools.rf._subhistory'`

- [ ] **Step 3: Add `clip` and `fit` to `tools/rf/_visuals.py`**

Append to the end of `tools/rf/_visuals.py`:

```python


def clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: max(0, limit - 1)] + "…"


def fit(font, text: str, width: int) -> str:
    """Clip text so it fits `width` pixels in a monospace `font`."""
    return clip(text, max(1, int(width // max(1.0, font.getlength("M")))))
```

- [ ] **Step 4: Implement `tools/rf/_subhistory.py`**

```python
"""Read history (Momentum-style): every signal heard while listening, newest first.

Duplicates (same protocol + key, or for RAW the same pulse shape within ±20 %)
collapse into one row with a counter. Pure logic, no drawing, no hardware.
"""
from __future__ import annotations

from dataclasses import dataclass

from tools.rf._visuals import durations_of

HISTORY_CAP = 50
_RAW_TOLERANCE = 0.20


@dataclass
class HistoryEntry:
    signal: dict
    count: int = 1
    last_seen: float = 0.0
    saved: bool = False


def same_signal(a: dict, b: dict) -> bool:
    pa, pb = a.get("protocol", "RAW"), b.get("protocol", "RAW")
    if pa != pb:
        return False
    if pa != "RAW":
        return a.get("key") == b.get("key") and a.get("bit_len") == b.get("bit_len")
    da, db = durations_of(a), durations_of(b)
    if not da or len(da) != len(db):
        return False
    return all(
        (x > 0) == (y > 0) and abs(abs(x) - abs(y)) <= _RAW_TOLERANCE * max(abs(x), abs(y))
        for x, y in zip(da, db)
    )


class SignalHistory:
    def __init__(self, cap: int = HISTORY_CAP) -> None:
        self.cap = cap
        self.entries: list[HistoryEntry] = []

    def __len__(self) -> int:
        return len(self.entries)

    def add(self, signal: dict, now: float) -> HistoryEntry:
        for i, e in enumerate(self.entries):
            if same_signal(e.signal, signal):
                e.count += 1
                e.last_seen = now
                self.entries.insert(0, self.entries.pop(i))
                return e
        entry = HistoryEntry(signal=signal, last_seen=now)
        self.entries.insert(0, entry)
        del self.entries[self.cap:]
        return entry

    def has_unsaved(self) -> bool:
        return any(not e.saved for e in self.entries)

    def clear(self) -> None:
        self.entries = []


def entry_label(e: HistoryEntry) -> str:
    sig = e.signal
    proto = str(sig.get("protocol", "RAW"))
    if proto == "RAW":
        return f"RAW {len(durations_of(sig))} pulses"
    return f"{proto.split(' ')[0]} {int(sig.get('key') or 0):X}"


def entry_tag(e: HistoryEntry, now: float) -> str:
    age = max(0, int(now - e.last_seen))
    when = f"{age}s" if age < 60 else f"{age // 60}m"
    return f"x{e.count} {when}" if e.count > 1 else when
```

- [ ] **Step 5: Run the tests and verify they pass**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_subghz_history.py tests/test_rf_visuals.py -v`
Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add tools/rf/_subhistory.py tools/rf/_visuals.py tests/test_subghz_history.py
git commit -m "feat(rf): add Read signal history with duplicate folding

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 5: HAL `rf_record` (port, base, composite, mock)

**Files:**
- Modify: `flint/hal/ports.py:87-92`
- Modify: `flint/hal/base.py` (after `rf_transmit`, around line 403)
- Modify: `flint/hal/composite.py:118`
- Modify: `flint/hal/mock/rf.py`
- Test: `tests/test_hal_rf.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_hal_rf.py`:

```python


def test_rf_record_abstract_on_base():
    assert getattr(inspect.getattr_static(FlintHAL, "rf_record"), "__isabstractmethod__", False)


def test_mock_rf_record_streams_until_stopped():
    hal = get_hal()
    batches = []
    calls = iter([False, False, False, True])
    sig = hal.rf_record(433.92, stop=lambda: next(calls, True), on_pulses=batches.append)
    assert sig is not None
    assert _SIGNAL_KEYS <= set(sig)
    assert sig["protocol"] == "RAW"
    assert len(batches) == 3
    assert [int(x) for x in sig["data"].split()] == [d for b in batches for d in b]
    assert sig["truncated"] is False


def test_mock_rf_record_returns_none_when_stopped_immediately():
    assert get_hal().rf_record(433.92, stop=lambda: True, on_pulses=lambda b: None) is None


def test_mock_rf_record_honours_max_s():
    sig = get_hal().rf_record(433.92, stop=lambda: False, on_pulses=lambda b: None, max_s=0.05)
    assert sig is not None and sig["truncated"] is True
```

- [ ] **Step 2: Run the tests and verify they fail**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_hal_rf.py -v`
Expected: the new tests FAIL (`AttributeError: ... rf_record`)

- [ ] **Step 3: Add `record` to `RfPort` in `flint/hal/ports.py`**

Replace:
```python
    def receive(self, freq_mhz: float, timeout_s: float = 10.0) -> dict | None: ...
    def transmit(self, signal: dict, freq_mhz: float) -> None: ...
```
with:
```python
    def receive(self, freq_mhz: float, timeout_s: float = 10.0) -> dict | None: ...
    def record(self, freq_mhz: float, stop: Callable[[], bool], on_pulses: Callable[[list[int]], None], max_s: float = 60.0) -> dict | None: ...
    def transmit(self, signal: dict, freq_mhz: float) -> None: ...
```
(`Callable` is already imported in `ports.py`.)

- [ ] **Step 4: Add the abstract method to `flint/hal/base.py`**

Insert right after the `rf_transmit` abstract method:

```python
    @abstractmethod
    def rf_record(
        self,
        freq_mhz: float,
        stop: "Callable[[], bool]",
        on_pulses: "Callable[[list[int]], None]",
        max_s: float = 60.0,
    ) -> "dict | None":
        """Record everything on freq_mhz until stop() is true (Read RAW).

        Unlike rf_receive, frames are not split: silences between repeats are kept
        (capped at 100 ms each). New pulses are passed to on_pulses in batches, from
        the calling thread, for a live waveform. Stops by itself after max_s seconds
        or a pulse cap, setting "truncated": True. Returns the rf_receive signal dict
        (protocol "RAW") plus "truncated", or None if nothing was captured.
        """
        ...
```
If `Callable` is not yet imported in `base.py`, add `from typing import Callable` to its imports (check with `grep -n "^from typing\|^import" flint/hal/base.py`).

- [ ] **Step 5: Add the passthrough to `flint/hal/composite.py`**

After the `rf_transmit` line (118), add:

```python
    def rf_record(self, freq_mhz, stop, on_pulses, max_s=60.0):              return self._rf.record(freq_mhz, stop, on_pulses, max_s)
```

- [ ] **Step 6: Implement `MockRfHAL.record` in `flint/hal/mock/rf.py`**

Add `from typing import Callable` under `import time`, then add this method after `receive`:

```python
    def record(
        self,
        freq_mhz: float,
        stop: Callable[[], bool],
        on_pulses: Callable[[list[int]], None],
        max_s: float = 60.0,
    ) -> "dict | None":
        pattern = [int(x) for x in _MOCK_SIGNAL["data"].split()] + [-10000]
        out: list[int] = []
        truncated = False
        deadline = time.monotonic() + max_s
        while not stop():
            if time.monotonic() >= deadline:
                truncated = True
                break
            out += pattern
            on_pulses(list(pattern))
            time.sleep(0.01)
        if not out:
            return None
        return {
            "freq_hz": int(freq_mhz * 1e6),
            "protocol": "RAW",
            "preset": "FuriHalSubGhzPresetOok650Async",
            "key": 0,
            "bit_len": len(out),
            "te": _MOCK_SIGNAL["te"],
            "data": " ".join(str(d) for d in out),
            "manufacturer": "Unknown",
            "truncated": truncated,
        }
```

Note: `RealRfHAL` does not have `record` yet, so `test_hal_ports.py` still passes (it only checks mocks), but mypy will flag `RealRfHAL(RfPort)`. Task 6 adds it. Do not run `make lint` until Task 6 is done.

- [ ] **Step 7: Run the tests and verify they pass**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_hal_rf.py tests/test_hal_ports.py tests/test_hal_composite.py -v`
Expected: all PASS. If `test_hal_composite.py` has a stub `FlintHAL` subclass that is now abstract, add `def rf_record(self, *a, **k): return None` to it.

- [ ] **Step 8: Commit**

```bash
git add flint/hal/ports.py flint/hal/base.py flint/hal/composite.py flint/hal/mock/rf.py tests/test_hal_rf.py tests/test_hal_composite.py
git commit -m "feat(hal): add rf_record port and mock for continuous Sub-GHz capture

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 6: `RealRfHAL.record`

**Files:**
- Modify: `flint/hal/real/rf.py` (constants near line 120, `_build_frames` at line 175, new method after `receive`)
- Test: `tests/test_hal_real_rf.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_hal_real_rf.py`:

```python


# --- record (Read RAW) ---------------------------------------------------------

def _stop_after(n):
    calls = iter([False] * n)
    return lambda: next(calls, True)


def test_merge_glitches_is_shared_with_build_frames():
    assert rf_mod._merge_glitches([300, -290, 20, -290, 300]) == [300, -580, 300]


def test_record_streams_every_edge_without_splitting_frames(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, ext5v, spi = _make_hal()
    a = _edges([350, 1050] * 20)
    b = _edges([350, 1050] * 20, start_ns=a[-1][0] + 50_000_000)   # 50 ms gap
    gpio.push_edges(15, a + b)
    batches = []
    sig = hal.record(433.92, stop=_stop_after(3), on_pulses=batches.append)
    assert sig is not None and sig["protocol"] == "RAW"
    parts = [int(x) for x in sig["data"].split()]
    # the 50 ms gap is kept (merged with the 1050 us low before it), not split on
    assert any(-52_000 < p < -50_000 for p in parts)
    assert sum(len(b) for b in batches) >= len(parts)
    assert sig["truncated"] is False
    assert spi.marc == 0x01                                 # radio back to IDLE


def test_record_caps_long_silences(monkeypatch):
    _fast(monkeypatch)
    hal, gpio, *_ = _make_hal()
    a = _edges([350, 1050] * 20)
    b = _edges([350, 1050] * 20, start_ns=a[-1][0] + 2_000_000_000)  # 2 s gap
    gpio.push_edges(15, a + b)
    sig = hal.record(433.92, stop=_stop_after(3), on_pulses=lambda b: None)
    # capped at 100 ms, then merged with the 1050 us low that precedes it
    longest = min(int(x) for x in sig["data"].split())
    assert -rf_mod._RECORD_GAP_CAP_US - 2_000 < longest <= -rf_mod._RECORD_GAP_CAP_US


def test_record_stops_at_the_pulse_cap(monkeypatch):
    _fast(monkeypatch)
    monkeypatch.setattr(rf_mod, "MAX_RECORD_PULSES", 20)
    hal, gpio, *_ = _make_hal()
    gpio.push_edges(15, _edges([350, 1050] * 40))
    sig = hal.record(433.92, stop=lambda: False, on_pulses=lambda b: None)
    assert sig is not None and sig["truncated"] is True


def test_record_returns_none_on_silence(monkeypatch):
    _fast(monkeypatch)
    hal, *_ = _make_hal()
    assert hal.record(433.92, stop=_stop_after(2), on_pulses=lambda b: None) is None
```

- [ ] **Step 2: Run the tests and verify they fail**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_hal_real_rf.py -v -k "record or merge"`
Expected: FAIL (`AttributeError: module 'flint.hal.real.rf' has no attribute '_merge_glitches'`)

- [ ] **Step 3: Add the constants**

In `flint/hal/real/rf.py`, after `_MAX_DURATIONS   = 8192`, add:

```python
_RECORD_GAP_CAP_US = 100_000   # Read RAW keeps silences between repeats, capped at 100 ms
MAX_RECORD_PULSES  = 200_000   # Read RAW pulse cap; provisional until noise is measured on device
_RECORD_POLL_S     = 0.05      # read_edges() wait per loop, so stop() is checked often
```

- [ ] **Step 4: Extract `_merge_glitches` and use it in `_build_frames`**

Insert above `def _build_frames`:

```python
def _merge_glitches(durations: "list[int]") -> "list[int]":
    """Drop spikes shorter than _GLITCH_US and merge the same-level neighbours they split."""
    merged: "list[int]" = []
    for d in durations:
        if -_GLITCH_US < d < _GLITCH_US:
            continue
        if merged and (merged[-1] > 0) == (d > 0):
            merged[-1] += d
        else:
            merged.append(d)
    return merged
```

Inside `_build_frames`, replace the body of `finish()`:

```python
    def finish() -> None:
        merged: "list[int]" = []
        for d in cur:
            if -_GLITCH_US < d < _GLITCH_US:
                continue
            if merged and (merged[-1] > 0) == (d > 0):
                merged[-1] += d
            else:
                merged.append(d)
        if len(merged) >= _MIN_TRANSITIONS:
            frames.append(merged)
```
with:
```python
    def finish() -> None:
        merged = _merge_glitches(cur)
        if len(merged) >= _MIN_TRANSITIONS:
            frames.append(merged)
```

- [ ] **Step 5: Add `RealRfHAL.record` after `receive`**

```python
    def record(
        self,
        freq_mhz: float,
        stop: "Callable[[], bool]",
        on_pulses: "Callable[[list[int]], None]",
        max_s: float = 60.0,
    ) -> "dict | None":
        """Read RAW: stream GDO0 edges as signed us durations until stop().

        Frames are not split; silences are capped at _RECORD_GAP_CAP_US. Glitches are
        merged once at the end (on_pulses gets the unfiltered batches, which is fine
        for a live picture).
        """
        self._ensure_hw()
        self._enter_rx(freq_mhz)
        g0 = self._pins.g0_pin
        self._gpio.request_input(g0, edge="both")  # drop edges queued before RX settled

        raw: "list[int]" = []
        last_ns: "int | None" = None
        truncated = False
        deadline = time.monotonic() + max_s
        try:
            while not stop():
                if time.monotonic() >= deadline or len(raw) >= MAX_RECORD_PULSES:
                    truncated = True
                    break
                batch: "list[int]" = []
                for ts, rising in self._gpio.read_edges(g0, _RECORD_POLL_S):
                    if last_ns is not None:
                        us = min(max(1, (ts - last_ns) // 1000), _RECORD_GAP_CAP_US)
                        batch.append(-us if rising else us)  # rising ends a LOW interval
                    last_ns = ts
                if batch:
                    raw.extend(batch)
                    on_pulses(batch)
        finally:
            self._strobe(_CMD_SIDLE)

        frame = _merge_glitches(raw[:MAX_RECORD_PULSES])
        if len(frame) < _MIN_TRANSITIONS:
            return None
        return {
            "freq_hz": int(freq_mhz * 1e6),
            "protocol": "RAW",
            "preset": "FuriHalSubGhzPresetOok650Async",
            "key": 0,
            "bit_len": len(frame),
            "te": _estimate_te(frame),
            "data": " ".join(str(d) for d in frame),
            "manufacturer": "Unknown",
            "truncated": truncated,
        }
```

- [ ] **Step 6: Run the tests and verify they pass**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_hal_real_rf.py tests/test_hal_rf.py tests/test_hal_ports.py -v`
Expected: all PASS (including the existing `_build_frames` tests)

- [ ] **Step 7: Lint**

Run: `make lint`
Expected: clean

- [ ] **Step 8: Commit**

```bash
git add flint/hal/real/rf.py tests/test_hal_real_rf.py
git commit -m "feat(hal): record continuous OOK captures on the CC1101 for Read RAW

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 7: Tool skeleton (contract, Home, naming, sending)

**Files:**
- Create: `tools/rf/subghz.py`
- Test: `tests/test_subghz_tool.py`

- [ ] **Step 1: Write the failing tests**

```python
"""Sub-GHz tool: contract, Home, and the screens added in later tasks."""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time

import pytest
from PIL import Image

from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from tools.rf._subfile import SubFile
from tools.rf._sublibrary import SubLibrary


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def lib(tmp_path):
    return SubLibrary(tmp_path)


@pytest.fixture
def tool(ctx, lib):
    from tools.rf.subghz import SubGhzTool
    t = SubGhzTool(library=lib)
    t.init(ctx)
    yield t
    t.deinit(ctx)


def _render(t):
    img = Image.new("RGB", (320, 170))
    t.render(ScaledDraw(img), img)
    return img


def _wait(pred, timeout=2.0):
    end = time.time() + timeout
    while not pred() and time.time() < end:
        time.sleep(0.01)
    return pred()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("subghz")
    assert t is not None and t.category == "RF" and t.name == "Sub-GHz"


def test_init_returns_under_16ms(ctx, lib):
    from tools.rf.subghz import SubGhzTool
    t = SubGhzTool(library=lib)
    start = time.perf_counter()
    t.init(ctx)
    elapsed = time.perf_counter() - start
    t.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed * 1000:.1f}ms"


def test_deinit_idempotent(tool, ctx):
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_home_renders_and_back_exits(tool, ctx):
    _render(tool)
    assert tool.on_key(ctx, "BACK") == "BACK"


@pytest.mark.xfail(strict=True, reason="Read/Read RAW handlers land in Tasks 9-10")
def test_home_navigation_opens_each_screen(tool, ctx):
    from tools.rf import subghz
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._READ
    tool.on_key(ctx, "BACK")
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._RAW
    tool.on_key(ctx, "BACK")
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._BROWSE


def test_home_shows_a_no_radio_alert(tool, ctx):
    assert _wait(lambda: tool._has_radio is not None)   # let the probe worker finish first
    before = _render(tool).tobytes()
    tool._has_radio = False
    assert _render(tool).tobytes() != before
    tool.on_key(ctx, "OK")                       # Read is disabled
    from tools.rf import subghz
    assert tool._screen == subghz._HOME


def test_send_marks_sent_and_blocks_unsupported(tool, ctx):
    tool._start_send(SubFile(frequency=433_920_000, raw=[350, -1050]))
    assert tool._sending
    assert _wait(lambda: not tool._sending)
    assert tool._sent_at is not None
    tool._start_send(SubFile(frequency=433_920_000, protocol="CAME", bits=12, key=1))
    assert not tool._sending and "CAME" in tool._notice


def test_save_name_flow_writes_a_file_and_asks_before_replacing(tool, ctx, lib, tmp_path):
    from tools.rf import subghz
    from pixie.widgets.string_editor import StringEditor
    sub = SubFile(frequency=433_920_000, raw=[350, -1050])
    saved = []
    tool._ask_name(sub, "Gate", subghz._HOME, on_saved=saved.append)
    assert tool._screen == subghz._NAME
    _render(tool)
    tool.on_key(ctx, "OK")
    assert (tmp_path / "Gate.sub").exists() and saved and tool._screen == subghz._HOME
    tool._ask_name(sub, "Gate", subghz._HOME)
    tool.on_key(ctx, "OK")
    assert tool._modal is not None                  # replace?
    tool.on_key(ctx, "OK")                          # YES is focused first
    assert tool._screen == subghz._HOME
```

- [ ] **Step 2: Run the tests and verify they fail**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_subghz_tool.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'tools.rf.subghz'`

- [ ] **Step 3: Create `tools/rf/subghz.py` with the skeleton**

```python
"""Sub-GHz: Flipper-style Read, Read RAW and Saved (.sub files) on the CC1101."""
from __future__ import annotations

import threading
import time
from functools import partial
from pathlib import Path
from typing import Any, Callable

from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import SUCCESS, WARNING
from flint.ui.key_hints import HINT_H, render_key_hints
from flint.ui.primitives import HEADER_H, draw_alert, draw_badge, draw_tool_header
from flint.ui.theme import Theme
from pixie.keys import KEY2
from pixie.widgets import (
    ROW_H, ButtonPad, FreqDial, Modal, PadButton, ProgressBar, PulseTrain, RadarPulse,
    StepTracker, draw_scrollbar,
)
from pixie.widgets.string_editor import StringEditor
from tools.rf import _subsend
from tools.rf._subfile import SubFile, SubFileError, from_signal, load
from tools.rf._subhistory import HistoryEntry, SignalHistory, entry_label, entry_tag
from tools.rf._sublibrary import SubLibrary, clean_name, suggest_name
from tools.rf._visuals import anim_phase, clip, durations_of, fit, protocol_label, signal_detail
from tools.rf.ism_frequencies import (
    DEFAULT_FREQ_MHZ, ISM_FREQUENCIES_MHZ, describe_frequency, next_preset,
)
from tools.rf.protocols import try_decode

_PAD_X = 4
_PAD_Y = 4
_STEPS_H = 30
_SCROLL_W = 4
_DEL_KEYS = ("TAB", "F2", KEY2)
_TUNE_STEP_MHZ = 0.05            # matches Bruce's rf_listen.cpp UP/DOWN step
_FREQ_MIN_MHZ = 300.0
_FREQ_MAX_MHZ = 928.0
_LISTEN_SLICE_S = 1.0            # rf_receive timeout per loop, so BACK is honoured quickly
_LISTEN_PACE_S = 0.05            # breather after each hit (mocks return instantly)
_REC_MAX_S = 60.0                # provisional until GDO0 noise is measured on device
_LIVE_TAIL = 400                 # pulses kept for the scrolling REC waveform
_SENT_FLASH_S = 2.0

_HOME, _READ, _DETAIL, _RAW, _BROWSE, _FILE, _NAME = (
    "home", "read", "detail", "raw", "browse", "file", "name",
)
_HOME_ROWS = ("Read", "Read RAW", "Saved")
_HOME_BLURBS = (
    "Catch a remote and see its code",
    "Record anything, replay it exactly",
    "Your recordings and keys",
)
_READ_STEPS = ["Tune", "Listen", "Pick"]
_RAW_STEPS = ["Tune", "Record", "Result"]


@flint_tool
class SubGhzTool:
    id = "subghz"
    name = "Sub-GHz"
    category = "RF"
    icon = ""  # fa-satellite-dish
    help_text = """# Sub-GHz
Record remotes for gates, garages, sockets and sensors, keep them as
Flipper .sub files, and send them again.

# Read
Listens on one frequency and lists every signal it hears. Open one
to send it or save it.

# Read RAW
Records everything on the frequency until you stop. Press the remote
a few times while recording, then save or send the recording.

# Saved
Your .sub files in ~/.flint/subghz. Copy files from a Flipper there.

# Controls
Arrows   Move / tune (LEFT/RIGHT 50 kHz, UP/DOWN band)
OK       Open / start / stop / run the selected action
TAB      Save after a capture; Delete in Saved
BACK     Back / stop / exit
"""

    def __init__(self, library: SubLibrary | None = None) -> None:
        self._lib = library or SubLibrary()
        self._ctx: Any = None
        self._lock = threading.Lock()       # state shared with worker threads
        self._radio = threading.Lock()      # one HAL radio call at a time
        self._gen = 0                       # bumped to orphan running workers
        self._screen = _HOME
        self._sel = 0
        self._modal: Modal | None = None
        self._notice: str | None = None
        self._notice_variant = "error"
        self._freq_mhz = DEFAULT_FREQ_MHZ
        self._has_radio: bool | None = None  # None until the probe worker answers
        # sending
        self._sending = False
        self._sent_at: float | None = None
        # one-row action bar (detail / raw result / file view)
        self._actions = ButtonPad([])
        # save / rename
        self._editor = StringEditor("")
        self._pending: SubFile | None = None
        self._rename: Path | None = None
        self._after_name = _HOME
        self._name_prev_sel = 0
        self._on_saved: Callable[[Path], None] | None = None
        # read
        self._history = SignalHistory()
        self._listening = False
        self._detail: HistoryEntry | None = None
        self._read_sel = 0
        # read raw
        self._recording = False
        self._rec_stop = threading.Event()
        self._rec_started = 0.0
        self._rec_elapsed = 0.0
        self._live: list[int] = []
        self._live_count = 0
        self._recorded: SubFile | None = None
        self._rec_truncated = False
        self._rec_saved = False
        # saved
        self._rel: tuple[str, ...] = ()
        self._folders: list[str] = []
        self._files: list[str] = []
        self._tags: dict[Path, str] = {}
        self._path: Path | None = None
        self._file: SubFile | None = None
        self._file_error: str | None = None

    # ------------------------------------------------------------------ #
    # Contract                                                            #
    # ------------------------------------------------------------------ #

    def init(self, ctx: Any) -> None:
        gen = self._orphan()
        self._ctx = ctx
        self._screen, self._sel, self._modal, self._notice = _HOME, 0, None, None
        self._sending = self._listening = self._recording = False
        self._sent_at = None
        self._history.clear()
        self._has_radio = None
        # capabilities() powers up and probes the CC1101 (> 250 ms): never in init().
        threading.Thread(target=self._probe_worker, args=(gen,), daemon=True).start()

    def deinit(self, ctx: Any) -> None:
        self._orphan()
        self._rec_stop.set()
        self._sending = self._listening = self._recording = False

    def _orphan(self) -> int:
        with self._lock:
            self._gen += 1
            return self._gen

    def _probe_worker(self, gen: int) -> None:
        try:
            with self._radio:
                ok = bool(self._ctx.hal.rf_capabilities().get("has_cc1101"))
        except Exception:  # noqa: BLE001 — treated as "no radio"
            ok = False
        with self._lock:
            if gen == self._gen:
                self._has_radio = ok

    # ------------------------------------------------------------------ #
    # Input                                                               #
    # ------------------------------------------------------------------ #

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self._modal is not None and self._modal.active:
            self._modal.on_key(key)
            if not self._modal.active:
                self._modal = None
            return None
        handler = {
            _HOME: self._key_home, _NAME: self._key_name,
        }[self._screen]
        return handler(key)

    def _move(self, key: str, count: int) -> None:
        if count and key == "UP":
            self._sel = (self._sel - 1) % count
        elif count and key == "DOWN":
            self._sel = (self._sel + 1) % count
        elif count and key == "LEFT":
            self._sel = max(0, self._sel - 5)
        elif count and key == "RIGHT":
            self._sel = min(count - 1, self._sel + 5)

    def _goto(self, screen: str, sel: int = 0) -> None:
        self._screen, self._sel, self._notice = screen, sel, None
        self._notice_variant = "error"

    def _tune(self, key: str) -> bool:
        if key in ("LEFT", "RIGHT"):
            step = _TUNE_STEP_MHZ if key == "RIGHT" else -_TUNE_STEP_MHZ
            self._freq_mhz = round(
                min(_FREQ_MAX_MHZ, max(_FREQ_MIN_MHZ, self._freq_mhz + step)), 3)
            return True
        if key in ("UP", "DOWN"):
            self._freq_mhz = next_preset(self._freq_mhz, 1 if key == "UP" else -1)
            return True
        return False

    def _set_actions(self, labels: list[str]) -> None:
        self._actions = ButtonPad([PadButton(key=lbl, label=lbl, col=i)
                                   for i, lbl in enumerate(labels)])

    def _action_key(self, key: str) -> str | None:
        """LEFT/RIGHT move the action bar; OK returns the focused action."""
        if key in ("LEFT", "RIGHT"):
            self._actions.move(key)
            return None
        return self._actions.focus if key == "OK" else None

    def _leave_unsaved(self, unsaved: bool, then: Callable[[], None]) -> None:
        if not unsaved:
            then()
            return
        self._modal = Modal("Discard?", "Not saved yet.",
                            on_result=lambda yes: then() if yes else None)

    # --- home --------------------------------------------------------------

    def _key_home(self, key: str) -> str | None:
        if key in ("UP", "DOWN"):
            self._move(key, len(_HOME_ROWS))
        elif key == "OK":
            if self._sel in (0, 1) and self._has_radio is False:
                return None                  # the alert on screen says why
            if self._sel == 0:
                self._enter_read()
            elif self._sel == 1:
                self._enter_raw()
            else:
                self._rel = ()
                self._open_dir()
                self._goto(_BROWSE)
        elif key == "BACK":
            return "BACK"
        return None

    # Filled in by Tasks 8-10. Kept as no-ops so Home is testable on its own.
    def _enter_read(self) -> None:
        self._goto(_READ)

    def _enter_raw(self) -> None:
        self._goto(_RAW)

    def _open_dir(self) -> None:
        self._folders, self._files = self._lib.listing(self._rel)

    # --- naming (save / rename) -------------------------------------------

    def _ask_name(self, sub: SubFile | None, initial: str, back_to: str, *,
                  rename: Path | None = None,
                  on_saved: Callable[[Path], None] | None = None) -> None:
        self._pending, self._rename, self._after_name = sub, rename, back_to
        self._on_saved, self._name_prev_sel = on_saved, self._sel
        self._editor = StringEditor(initial)
        self._goto(_NAME)

    def _key_name(self, key: str) -> str | None:
        result = self._editor.on_key(key)
        if result is True:
            name = clean_name(self._editor.value)
            if name:
                self._commit_name(name, overwrite=False)
        elif result is False:
            self._goto(self._after_name, self._name_prev_sel)
        return None

    def _commit_name(self, name: str, *, overwrite: bool) -> None:
        try:
            if self._rename is not None:
                path = self._lib.rename(self._rename, name)
            elif self._pending is not None:
                path = self._lib.save(self._pending, name, overwrite=overwrite)
            else:
                return
        except FileExistsError:
            if self._rename is not None:
                self._notice, self._notice_variant = "A file with that name exists.", "warning"
            else:
                self._modal = Modal("Replace file?", clip(name, 24),
                                    on_result=partial(self._replace_answer, name=name))
            return
        except (OSError, ValueError) as exc:
            self._notice, self._notice_variant = f"Could not save: {exc}", "error"
            return
        renamed = self._rename is not None
        self._goto(self._after_name, self._name_prev_sel)
        if self._on_saved is not None:
            self._on_saved(path)
        self._notice = f"Renamed to {path.stem}" if renamed else f"Saved to ~/.flint/subghz/{path.name}"
        self._notice_variant = "success"

    def _replace_answer(self, yes: bool, *, name: str) -> None:
        if yes:
            self._commit_name(name, overwrite=True)

    # --- sending (shared by every screen) ---------------------------------

    def _start_send(self, sub: SubFile, resume_listen: bool = False) -> None:
        if self._sending:
            return
        signal, reason = _subsend.signal_for(sub)
        if signal is None:
            self._notice, self._notice_variant = reason, "warning"
            return
        gen = self._orphan()                 # pauses a running listen loop (one radio)
        self._listening = False
        self._sending, self._sent_at, self._notice = True, None, None
        threading.Thread(target=self._send_worker,
                         args=(gen, signal, sub.freq_mhz, resume_listen), daemon=True).start()

    def _send_worker(self, gen: int, signal: dict, freq_mhz: float, resume_listen: bool) -> None:
        error = None
        try:
            with self._radio:
                self._ctx.hal.rf_transmit(signal, freq_mhz)
        except Exception as exc:  # noqa: BLE001 — shown on screen
            error = str(exc) or type(exc).__name__
        with self._lock:
            if gen != self._gen:
                return
            self._sending = False
            if error:
                self._notice, self._notice_variant = f"Send failed: {error}", "error"
            else:
                self._sent_at = time.monotonic()
            if resume_listen:
                self._listening = True
        if resume_listen:
            self._listen_loop(gen)

    def _listen_loop(self, gen: int) -> None:   # replaced in Task 10
        return None

    def _sent_recently(self) -> bool:
        return self._sent_at is not None and time.monotonic() - self._sent_at < _SENT_FLASH_S

    # ------------------------------------------------------------------ #
    # Render                                                              #
    # ------------------------------------------------------------------ #

    def render(self, c, img, theme=None) -> None:
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, "SUB-GHZ", title_color=t.accent, bg_color=t.status_bg)
        top = HEADER_H + _PAD_Y
        body = (_PAD_X, top, w - 2 * _PAD_X, h - HINT_H - _PAD_Y - top)
        {
            _HOME: self._render_home, _NAME: self._render_name,
        }.get(self._screen, self._render_home)(c, img, t, body)
        if self._modal is not None and self._modal.active:
            self._modal.render(c, img)

    def _hints(self, c, img, t, hints) -> None:
        render_key_hints(c, img, hints=hints, text_color=t.muted)

    def _badge(self, c, img, t, label: str) -> None:
        bw = int(_default_font(t.font_size_xs).getlength(label)) + 8
        draw_badge(img, (img.width - bw - 4, 3, img.width - 4, HEADER_H - 3), label,
                   draw=c, variant="cyan")

    def _render_list(self, c, t, body, rows: list[tuple[str, str]], sel: int) -> None:
        x, y, w, h = body
        font, xs = _default_font(t.font_size_sm), _default_font(t.font_size_xs)
        visible = max(1, h // (ROW_H + 2))
        start = max(0, min(sel - visible // 2, len(rows) - visible))
        if len(rows) > visible:
            draw_scrollbar(c, x=x + w - 2, y_top=y, height=visible * (ROW_H + 2) - 2,
                           total=len(rows), visible=visible, offset=start,
                           accent=t.accent, track=t.muted)
            w -= _SCROLL_W
        for i, (label, tag) in enumerate(rows[start:start + visible]):
            ry = y + i * (ROW_H + 2)
            active = start + i == sel
            if active:
                c.rectangle([(x, ry), (x + w - 1, ry + ROW_H)], outline=t.accent)
            tag_w = int(xs.getlength(tag)) + 8 if tag else 0
            c.text((x + 4, ry + 2), fit(font, label, w - 8 - tag_w), font=font,
                   fill=t.accent if active else t.fg)
            if tag:
                c.text((x + w - 4 - int(xs.getlength(tag)), ry + 3), tag, font=xs, fill=t.muted)

    def _notice_bar(self, c, img, t, body) -> None:
        x, y, w, h = body
        if self._notice:
            font = _default_font(t.font_size_sm)
            draw_alert(img, (x, y + h - 18, x + w, y + h), fit(font, self._notice, w - 8),
                       draw=c, variant=self._notice_variant)

    def _send_status(self, c, img, t, x: int, y: int, w: int, idle: str) -> None:
        box = (x, y, x + w, y + 18)
        if self._sending:
            draw_alert(img, (x, y, x + w - 22, y + 18), "Sending...", draw=c, variant="warning")
            RadarPulse(anim_phase(0.9), color=WARNING, bg=t.bg).render(
                c, img, (x + w - 18, y, 18, 18))
        elif self._sent_recently():
            draw_alert(img, box, "Sent! Check your receiver.", draw=c, variant="success")
        else:
            xs = _default_font(t.font_size_xs)
            c.text((x, y + 3), fit(xs, idle, w), font=xs, fill=t.muted)

    def _render_tune(self, c, img, t, x: int, y: int, w: int, prompt: str) -> None:
        """FreqDial + plain-language band note + what to do next (Read and Read RAW)."""
        FreqDial(self._freq_mhz, 20.0, list(ISM_FREQUENCIES_MHZ)).render(c, img, (x, y, w, 46))
        xs = _default_font(t.font_size_xs)
        note = describe_frequency(self._freq_mhz)
        c.text((x + (w - int(xs.getlength(note))) // 2, y + 48), note, font=xs, fill=t.muted)
        draw_alert(img, (x, y + 64, x + w, y + 82), prompt, draw=c, variant="info")

    # --- home --------------------------------------------------------------

    def _render_home(self, c, img, t, body) -> None:
        x, y, w, h = body
        radio_ok = self._has_radio is not False
        tags = ("", "", "") if radio_ok else ("no radio", "no radio", "")
        self._render_list(c, t, (x, y, w, 3 * (ROW_H + 2)), list(zip(_HOME_ROWS, tags)), self._sel)
        xs = _default_font(t.font_size_xs)
        c.text((x + 4, y + 3 * (ROW_H + 2) + 6), _HOME_BLURBS[self._sel], font=xs, fill=t.muted)
        if not radio_ok:
            draw_alert(img, (x, y + h - 32, x + w, y + h - 14), "Sub-GHz radio not found.",
                       draw=c, variant="error")
            c.text((x, y + h - 11), fit(xs, "Attach the Cap CC1101, then check RF > Settings.", w),
                   font=xs, fill=t.muted)
        self._hints(c, img, t, [("OK", "Open"), ("BACK", "Exit")])

    # --- naming ------------------------------------------------------------

    def _render_name(self, c, img, t, body) -> None:
        x, y, w, h = body
        xs = _default_font(t.font_size_xs)
        title = "Rename file" if self._rename is not None else "Save signal"
        c.text((x, y + 2), title, font=_default_font(t.font_size_sm), fill=t.fg)
        c.rectangle([(x, y + 22), (x + w - 1, y + 44)], outline=t.accent)
        c.text((x + 6, y + 27), fit(_default_font(t.font_size_md), self._editor.display, w - 12),
               font=_default_font(t.font_size_md), fill=t.fg)
        c.text((x, y + 52), "Type a name, or UP/DOWN to pick letters.", font=xs, fill=t.muted)
        c.text((x, y + 64), "Kept in ~/.flint/subghz as a Flipper .sub.", font=xs, fill=t.muted)
        self._notice_bar(c, img, t, body)
        self._hints(c, img, t, [("OK", "Save"), ("BACK", "Cancel")])
```

- [ ] **Step 4: Run the tests and verify the skeleton ones pass**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_subghz_tool.py -v`
Expected: all PASS, and `test_home_navigation_opens_each_screen` reports XFAIL (BACK from `_READ`/`_RAW` has no handler until Tasks 9-10). Task 10 removes the marker.

- [ ] **Step 5: Type-check only**

Run: `.venv/bin/mypy tools/rf/subghz.py tools/rf/_sub*.py`
Expected: clean. Do **not** run `make lint` yet: ruff flags the imports that only Tasks 8-10 use (`SubFileError`, `load`, `from_signal`, `try_decode`, `durations_of`, `protocol_label`, `signal_detail`, `PulseTrain`, `ProgressBar`, `StepTracker`, `HistoryEntry`, `SUCCESS`). Do not add `# noqa`; full lint runs in Task 10, Step 8. If `SUCCESS` is still unused after Task 10, delete that import then.

- [ ] **Step 6: Commit**

```bash
git add tools/rf/subghz.py tests/test_subghz_tool.py
git commit -m "feat(rf): add Sub-GHz tool skeleton with Home, naming and sending

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 8: Saved (browser and file view)

**Files:**
- Modify: `tools/rf/subghz.py`
- Test: `tests/test_subghz_tool.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_subghz_tool.py`:

```python


def _open_saved(tool, ctx):
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")


def test_saved_empty_state_renders(tool, ctx):
    _open_saved(tool, ctx)
    _render(tool)
    tool.on_key(ctx, "BACK")
    from tools.rf import subghz
    assert tool._screen == subghz._HOME


def test_saved_open_send_and_back(tool, ctx, lib):
    from tools.rf import subghz
    lib.save(SubFile(frequency=433_920_000, raw=[350, -1050]), "Gate")
    _open_saved(tool, ctx)
    before = _render(tool).tobytes()
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._FILE
    assert tool._actions.focus == "Send"
    assert _render(tool).tobytes() != before
    tool.on_key(ctx, "OK")
    assert _wait(lambda: tool._sent_at is not None)
    tool.on_key(ctx, "BACK")
    assert tool._screen == subghz._BROWSE


def test_saved_unsupported_file_has_no_send_and_explains_why(tool, ctx, lib):
    lib.save(SubFile(frequency=433_920_000, protocol="CAME", bits=12, key=5, te=320), "Came")
    _open_saved(tool, ctx)
    tool.on_key(ctx, "OK")
    assert tool._actions.focus == "Rename"
    _render(tool)


def test_saved_unreadable_file_opens_with_the_reason(tool, ctx, tmp_path):
    (tmp_path / "Broken.sub").write_text("Filetype: nope\n")
    _open_saved(tool, ctx)
    _render(tool)                                   # tag shows "unreadable"
    tool.on_key(ctx, "OK")
    assert tool._file is None and "Not a Sub-GHz file" in tool._file_error
    _render(tool)


def test_saved_delete_with_tab_asks_first(tool, ctx, lib, tmp_path):
    lib.save(SubFile(frequency=433_920_000, raw=[350, -1050]), "Gate")
    _open_saved(tool, ctx)
    tool.on_key(ctx, "TAB")
    assert tool._modal is not None
    tool.on_key(ctx, "BACK")                        # NO
    assert (tmp_path / "Gate.sub").exists()
    tool.on_key(ctx, "TAB")
    tool.on_key(ctx, "OK")                          # YES
    assert not (tmp_path / "Gate.sub").exists()


def test_saved_rename_from_the_file_view(tool, ctx, lib, tmp_path):
    from pixie.widgets.string_editor import StringEditor
    from tools.rf import subghz
    lib.save(SubFile(frequency=433_920_000, raw=[350, -1050]), "Gate")
    _open_saved(tool, ctx)
    tool.on_key(ctx, "OK")
    tool.on_key(ctx, "RIGHT")                       # Send -> Rename
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._NAME
    tool._editor = StringEditor("Front gate")
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._FILE
    assert (tmp_path / "Front gate.sub").exists() and not (tmp_path / "Gate.sub").exists()


def test_saved_folders_navigate(tool, ctx, lib, tmp_path):
    (tmp_path / "Flipper").mkdir()
    lib.save(SubFile(frequency=433_920_000, raw=[1, -1]), "Top")
    _open_saved(tool, ctx)
    tool.on_key(ctx, "OK")                          # folders come first
    assert tool._rel == ("Flipper",)
    tool.on_key(ctx, "BACK")
    assert tool._rel == () and tool._sel == 0
```

- [ ] **Step 2: Run the tests and verify they fail**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_subghz_tool.py -v -k saved`
Expected: FAIL with `KeyError: 'browse'`

- [ ] **Step 3: Register the handlers and renderers**

In `on_key`, change the handler dict to:
```python
        handler = {
            _HOME: self._key_home, _NAME: self._key_name,
            _BROWSE: self._key_browse, _FILE: self._key_file,
        }[self._screen]
```
In `render`, change the dict to:
```python
        {
            _HOME: self._render_home, _NAME: self._render_name,
            _BROWSE: self._render_browse, _FILE: self._render_file,
        }.get(self._screen, self._render_home)(c, img, t, body)
```

- [ ] **Step 4: Add the Saved input methods**

Add after `_open_dir`:

```python
    def _browse_rows(self) -> list[str]:
        return [f + "/" for f in self._folders] + self._files

    def _key_browse(self, key: str) -> str | None:
        rows = self._browse_rows()
        nf = len(self._folders)
        if key in ("UP", "DOWN", "LEFT", "RIGHT"):
            self._move(key, len(rows))
        elif len(key) == 1 and key.isalpha() and rows:      # jump to next entry with that letter
            order = list(range(self._sel + 1, len(rows))) + list(range(0, self._sel + 1))
            self._sel = next((i for i in order if rows[i].lower().startswith(key.lower())),
                             self._sel)
        elif key == "OK" and rows:
            if self._sel < nf:
                self._rel += (self._folders[self._sel],)
                self._open_dir()
                self._sel = 0
            else:
                path = self._lib.resolve(self._rel, self._files[self._sel - nf])
                if path is not None:
                    self._open_file(path)
        elif key in _DEL_KEYS and rows and self._sel >= nf:
            path = self._lib.resolve(self._rel, self._files[self._sel - nf])
            if path is not None:
                self._confirm_delete(path)
        elif key == "BACK":
            if self._rel:
                prev = self._rel[-1]
                self._rel = self._rel[:-1]
                self._open_dir()
                self._sel = self._folders.index(prev) if prev in self._folders else 0
            else:
                self._goto(_HOME, 2)
        return None

    def _file_tag(self, path: Path) -> str:
        tag = self._tags.get(path)
        if tag is None:
            try:
                sub = load(path)
                _, reason = _subsend.signal_for(sub)
                kind = "RAW" if sub.is_raw else "KEY"
                tag = f"{sub.freq_mhz:.2f} {kind}" + (" !" if reason else "")
            except SubFileError:
                tag = "unreadable"
            self._tags[path] = tag
        return tag

    def _open_file(self, path: Path) -> None:
        self._path = path
        try:
            self._file, self._file_error = load(path), None
        except SubFileError as exc:
            self._file, self._file_error = None, str(exc)
        labels = ["Rename", "Delete"]
        if self._file is not None and _subsend.signal_for(self._file)[0] is not None:
            labels.insert(0, "Send")
        self._set_actions(labels)
        self._sent_at = None
        self._goto(_FILE)

    def _key_file(self, key: str) -> str | None:
        if key == "BACK":
            self._orphan()
            self._sending = False
            self._open_dir()
            name = self._path.name if self._path else ""
            self._goto(_BROWSE, len(self._folders)
                       + (self._files.index(name) if name in self._files else 0))
            return None
        if self._sending or self._path is None:
            return None
        if key in _DEL_KEYS:
            self._confirm_delete(self._path)
            return None
        action = self._action_key(key)
        if action == "Send" and self._file is not None:
            self._start_send(self._file)
        elif action == "Rename":
            self._ask_name(None, self._path.stem, _FILE, rename=self._path,
                           on_saved=self._renamed)
        elif action == "Delete":
            self._confirm_delete(self._path)
        return None

    def _renamed(self, path: Path) -> None:
        self._path = path
        self._tags.clear()

    def _confirm_delete(self, path: Path) -> None:
        self._modal = Modal("Delete file?", clip(path.stem, 24),
                            on_result=partial(self._do_delete, path=path))

    def _do_delete(self, yes: bool, *, path: Path) -> None:
        if not yes:
            return
        self._lib.delete(path)
        self._tags.pop(path, None)
        self._open_dir()
        self._goto(_BROWSE, min(self._sel, max(0, len(self._browse_rows()) - 1)))
```

- [ ] **Step 5: Add the Saved renderers**

Add after `_render_home`:

```python
    # --- saved -------------------------------------------------------------

    def _render_browse(self, c, img, t, body) -> None:
        x, y, w, h = body
        self._badge(c, img, t, clip("/".join(self._rel) or "Saved", 18))
        rows = self._browse_rows()
        nf = len(self._folders)
        if not rows:
            xs = _default_font(t.font_size_xs)
            msg = "This folder is empty." if self._rel else "No recordings yet."
            draw_alert(img, (x, y, x + w, y + 18), msg, draw=c, variant="info")
            for i, line in enumerate(("Use Read or Read RAW to catch a remote,",
                                      "or copy .sub files from a Flipper",
                                      "to ~/.flint/subghz.")):
                c.text((x, y + 26 + i * 12), fit(xs, line, w), font=xs, fill=t.muted)
        else:
            tagged: list[tuple[str, str]] = []
            for i, r in enumerate(rows):
                if i < nf:
                    tagged.append((r, ""))
                    continue
                p = self._lib.resolve(self._rel, r)
                tagged.append((r[:-4], self._file_tag(p) if p is not None else ""))
            self._render_list(c, t, (x, y, w, h - (18 if self._notice else 0)), tagged, self._sel)
        self._notice_bar(c, img, t, body)
        self._hints(c, img, t, [("OK", "Open"), ("TAB", "Delete"), ("BACK", "Back")])

    def _render_file(self, c, img, t, body) -> None:
        x, y, w, h = body
        sm, xs = _default_font(t.font_size_sm), _default_font(t.font_size_xs)
        self._badge(c, img, t, clip(self._path.stem if self._path else "", 18))
        if self._file is None:
            draw_alert(img, (x, y, x + w, y + 18), "Can't read this file.", draw=c, variant="error")
            c.text((x, y + 26), fit(xs, self._file_error or "", w), font=xs, fill=t.fg)
            c.text((x, y + 38), "Is it a Flipper Sub-GHz .sub file?", font=xs, fill=t.muted)
            self._actions.render(c, img, (x, y + 56, w, 22), accent=t.accent)
        else:
            sub = self._file
            signal, reason = _subsend.signal_for(sub)
            preview = durations_of(signal) if signal is not None else sub.raw
            if preview:
                PulseTrain(preview, color=t.accent).render(c, img, (x, y, w, 30))
            kind = "RAW recording" if sub.is_raw else f"{sub.protocol} · {sub.bits} bit"
            c.text((x, y + 34), fit(sm, f"{sub.freq_mhz:.2f} MHz · {kind}", w), font=sm, fill=t.fg)
            c.text((x, y + 50), fit(xs, describe_frequency(sub.freq_mhz), w), font=xs, fill=t.muted)
            self._actions.render(c, img, (x, y + 66, w, 22), accent=t.accent)
            if reason:
                draw_alert(img, (x, y + 92, x + w, y + 110), fit(sm, reason, w - 8),
                           draw=c, variant="warning")
            else:
                self._send_status(c, img, t, x, y + 92, w, "OK sends it. Stand near the receiver.")
        self._notice_bar(c, img, t, body)
        self._hints(c, img, t, [("OK", "Run"), ("TAB", "Delete"), ("BACK", "Back")])
```

- [ ] **Step 6: Run the tests and verify they pass**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_subghz_tool.py -v`
Expected: all PASS (except the `xfail` navigation test)

- [ ] **Step 7: Commit**

```bash
git add tools/rf/subghz.py tests/test_subghz_tool.py
git commit -m "feat(rf): browse, send, rename and delete saved .sub files

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 9: Read RAW

**Files:**
- Modify: `tools/rf/subghz.py`
- Test: `tests/test_subghz_tool.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_subghz_tool.py`:

```python


def _open_raw(tool, ctx):
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")


def test_raw_tune_record_stop_and_save(tool, ctx, tmp_path):
    from tools.rf import subghz
    _open_raw(tool, ctx)
    idle = _render(tool).tobytes()
    tool.on_key(ctx, "RIGHT")
    assert tool._freq_mhz == pytest.approx(433.97)
    tool.on_key(ctx, "OK")
    assert tool._recording
    assert _wait(lambda: tool._live_count > 0)
    rec = _render(tool).tobytes()
    tool.on_key(ctx, "OK")                           # STOP
    assert _wait(lambda: not tool._recording)
    assert tool._recorded is not None and tool._recorded.is_raw
    assert tool._actions.focus == "Send"
    done = _render(tool).tobytes()
    assert len({idle, rec, done}) == 3
    tool.on_key(ctx, "TAB")                          # Save shortcut
    assert tool._screen == subghz._NAME
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._RAW and tool._rec_saved
    assert list(tmp_path.glob("RAW_433.97_*.sub"))


def test_raw_back_while_recording_discards(tool, ctx):
    _open_raw(tool, ctx)
    tool.on_key(ctx, "OK")
    tool.on_key(ctx, "BACK")
    assert not tool._recording and tool._recorded is None


def test_raw_back_with_unsaved_recording_asks(tool, ctx):
    from tools.rf import subghz
    _open_raw(tool, ctx)
    tool.on_key(ctx, "OK")
    _wait(lambda: tool._live_count > 0)
    tool.on_key(ctx, "OK")
    _wait(lambda: not tool._recording)
    tool.on_key(ctx, "BACK")
    assert tool._modal is not None
    tool.on_key(ctx, "OK")                           # YES, discard
    assert tool._screen == subghz._HOME


def test_raw_send_recording(tool, ctx):
    _open_raw(tool, ctx)
    tool.on_key(ctx, "OK")
    _wait(lambda: tool._live_count > 0)
    tool.on_key(ctx, "OK")
    _wait(lambda: not tool._recording)
    tool.on_key(ctx, "OK")                           # Send is focused
    assert _wait(lambda: tool._sent_at is not None)
```

- [ ] **Step 2: Run the tests and verify they fail**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_subghz_tool.py -v -k raw`
Expected: FAIL with `KeyError: 'raw'`

- [ ] **Step 3: Register the handler and renderer**

Add `_RAW: self._key_raw,` to the `on_key` dict and `_RAW: self._render_raw,` to the `render` dict.

- [ ] **Step 4: Replace `_enter_raw` and add the Read RAW input and worker**

Replace the placeholder `_enter_raw` with:

```python
    def _enter_raw(self) -> None:
        self._recorded, self._recording, self._rec_saved = None, False, False
        self._live, self._live_count = [], 0
        self._goto(_RAW)

    def _key_raw(self, key: str) -> str | None:
        if self._recording:
            if key == "OK":
                self._rec_stop.set()
            elif key == "BACK":
                self._orphan()
                self._rec_stop.set()
                self._recording, self._recorded, self._live = False, None, []
            return None
        if self._recorded is None:                       # idle: tune, then REC
            if self._sending or self._tune(key):
                return None
            if key == "OK":
                self._start_record()
            elif key == "BACK":
                self._goto(_HOME, 1)
            return None
        if key == "BACK":                                # stopped
            self._leave_unsaved(not self._rec_saved, lambda: self._goto(_HOME, 1))
            return None
        if self._sending:
            return None
        if key == "TAB":
            self._save_recording()
            return None
        action = self._action_key(key)
        if action == "Send":
            self._start_send(self._recorded)
        elif action == "Save":
            self._save_recording()
        elif action == "New":
            self._leave_unsaved(not self._rec_saved, self._enter_raw)
        return None

    def _save_recording(self) -> None:
        if self._recorded is not None:
            self._ask_name(self._recorded, suggest_name(self._recorded), _RAW,
                           on_saved=self._recording_saved)

    def _recording_saved(self, path: Path) -> None:
        self._rec_saved = True

    def _start_record(self) -> None:
        gen = self._orphan()
        self._rec_stop = threading.Event()
        self._recording, self._recorded, self._rec_truncated, self._rec_saved = True, None, False, False
        self._live, self._live_count, self._notice = [], 0, None
        self._rec_started = time.monotonic()
        threading.Thread(target=self._record_worker,
                         args=(gen, self._rec_stop, self._freq_mhz), daemon=True).start()

    def _record_worker(self, gen: int, stop_ev: threading.Event, freq_mhz: float) -> None:
        def on_pulses(batch: list[int]) -> None:
            with self._lock:
                if gen == self._gen:
                    self._live.extend(batch)
                    del self._live[:-_LIVE_TAIL]
                    self._live_count += len(batch)

        sig, error = None, None
        try:
            with self._radio:
                sig = self._ctx.hal.rf_record(
                    freq_mhz, stop=lambda: stop_ev.is_set() or gen != self._gen,
                    on_pulses=on_pulses, max_s=_REC_MAX_S)
        except Exception as exc:  # noqa: BLE001 — shown on screen
            error = str(exc) or type(exc).__name__
        with self._lock:
            if gen != self._gen:
                return
            self._recording = False
            self._rec_elapsed = time.monotonic() - self._rec_started
            if sig:
                self._recorded = from_signal(sig)
                self._rec_truncated = bool(sig.get("truncated"))
                self._set_actions(["Send", "Save", "New"])
            elif error:
                self._notice, self._notice_variant = f"Record failed: {error}", "error"
            else:
                self._notice = "Nothing recorded. Press the remote while recording."
                self._notice_variant = "warning"
```

- [ ] **Step 5: Add the Read RAW renderer**

Add after `_render_file`:

```python
    # --- read raw ----------------------------------------------------------

    def _render_raw(self, c, img, t, body) -> None:
        x, y, w, h = body
        sm, xs = _default_font(t.font_size_sm), _default_font(t.font_size_xs)
        self._badge(c, img, t, f"{self._freq_mhz:.2f} MHz")
        step = 1 if self._recording else (2 if self._recorded is not None else 0)
        StepTracker(_RAW_STEPS, step).render(c, img, (x, y, w, _STEPS_H))
        y, h = y + _STEPS_H, h - _STEPS_H
        if self._recording:
            elapsed = time.monotonic() - self._rec_started
            if anim_phase(1.0) < 0.5:                    # blinking REC dot
                c.ellipse([(x, y + 3), (x + 9, y + 12)], fill=WARNING)
            c.text((x + 14, y + 1), f"REC {elapsed:4.1f}s", font=sm, fill=WARNING)
            count = f"{self._live_count:,} pulses"
            c.text((x + w - int(xs.getlength(count)), y + 3), count, font=xs, fill=t.muted)
            PulseTrain(list(self._live), color=t.accent).render(c, img, (x, y + 18, w, 30))
            ProgressBar(min(1.0, elapsed / _REC_MAX_S), color=WARNING).render(
                c, img, (x, y + 52, w, 6))
            c.text((x, y + 62), "Press your remote a few times,", font=xs, fill=t.fg)
            c.text((x, y + 74), "then OK to stop.", font=xs, fill=t.muted)
            hints = [("OK", "Stop"), ("BACK", "Discard")]
        elif self._recorded is not None:
            rec = self._recorded
            PulseTrain(rec.raw, color=t.accent).render(c, img, (x, y, w, 24))
            c.text((x, y + 27), fit(sm, f"{self._rec_elapsed:.1f} s · {len(rec.raw):,} pulses", w),
                   font=sm, fill=t.fg)
            if self._rec_truncated:
                c.text((x, y + 41), "Recording limit reached", font=xs, fill=WARNING)
            self._actions.render(c, img, (x, y + 53, w, 20), accent=t.accent)
            idle = "Saved." if self._rec_saved else "Send it now, or save it for later."
            self._send_status(c, img, t, x, y + 76, w, idle)
            hints = [("OK", "Run"), ("TAB", "Save"), ("BACK", "Back")]
        else:
            self._render_tune(c, img, t, x, y, w, "OK records. Press the remote a few times.")
            hints = [("OK", "Record"), ("BACK", "Back")]
        self._notice_bar(c, img, t, (x, y, w, h))
        self._hints(c, img, t, hints)
```

- [ ] **Step 6: Run the tests and verify they pass**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_subghz_tool.py -v`
Expected: all PASS (except the `xfail` navigation test)

- [ ] **Step 7: Commit**

```bash
git add tools/rf/subghz.py tests/test_subghz_tool.py
git commit -m "feat(rf): add Read RAW with REC/STOP and a live waveform

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 10: Read (listen with history)

**Files:**
- Modify: `tools/rf/subghz.py`
- Test: `tests/test_subghz_tool.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_subghz_tool.py`:

```python


def _start_read(tool, ctx):
    tool.on_key(ctx, "OK")          # Home -> Read (tune)
    tool.on_key(ctx, "OK")          # start listening


def test_read_collects_a_deduplicated_history(tool, ctx):
    from tools.rf import subghz
    tune = _render(tool).tobytes()
    _start_read(tool, ctx)
    assert tool._listening
    assert _wait(lambda: len(tool._history) >= 2)    # mock returns two distinct shapes
    assert len(tool._history) <= 3
    assert any(e.count > 1 for e in tool._history.entries)
    assert _render(tool).tobytes() != tune
    tool.on_key(ctx, "BACK")
    assert tool._modal is not None                    # unsaved signals
    tool.on_key(ctx, "OK")
    assert not tool._listening and len(tool._history) == 0
    assert tool._screen == subghz._READ


def test_read_detail_send_pauses_and_resumes_listening(tool, ctx):
    from tools.rf import subghz
    _start_read(tool, ctx)
    _wait(lambda: len(tool._history) >= 1)
    tool.on_key(ctx, "OK")                            # open newest
    assert tool._screen == subghz._DETAIL
    _render(tool)
    tool.on_key(ctx, "OK")                            # Send
    assert _wait(lambda: tool._sent_at is not None)
    assert _wait(lambda: tool._listening)
    tool.on_key(ctx, "BACK")
    assert tool._screen == subghz._READ


def test_read_detail_save_marks_entry_saved(tool, ctx, tmp_path):
    from tools.rf import subghz
    _start_read(tool, ctx)
    _wait(lambda: len(tool._history) >= 1)
    tool.on_key(ctx, "OK")
    entry = tool._detail
    tool.on_key(ctx, "TAB")
    assert tool._screen == subghz._NAME
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._DETAIL and entry.saved
    assert list(tmp_path.glob("*.sub"))


def test_read_ignores_tuning_while_listening(tool, ctx):
    _start_read(tool, ctx)
    before = tool._freq_mhz
    tool.on_key(ctx, "RIGHT")
    assert tool._freq_mhz == before
```

- [ ] **Step 2: Run the tests and verify they fail**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_subghz_tool.py -v -k read`
Expected: FAIL with `KeyError: 'read'`

- [ ] **Step 3: Register the handlers and renderers**

The final `on_key` dict:
```python
        handler = {
            _HOME: self._key_home, _NAME: self._key_name,
            _BROWSE: self._key_browse, _FILE: self._key_file,
            _RAW: self._key_raw, _READ: self._key_read, _DETAIL: self._key_detail,
        }[self._screen]
```
The final `render` dict (drop the `.get(..., self._render_home)` fallback now that every screen exists):
```python
        {
            _HOME: self._render_home, _NAME: self._render_name,
            _BROWSE: self._render_browse, _FILE: self._render_file,
            _RAW: self._render_raw, _READ: self._render_read, _DETAIL: self._render_detail,
        }[self._screen](c, img, t, body)
```

- [ ] **Step 4: Replace `_enter_read` and the `_listen_loop` placeholder, add the Read input**

Replace the placeholder `_enter_read` with:

```python
    def _enter_read(self) -> None:
        self._history.clear()
        self._listening = False
        self._goto(_READ)

    def _key_read(self, key: str) -> str | None:
        if not self._listening:
            if self._sending or self._tune(key):
                return None
            if key == "OK":
                self._start_listen()
            elif key == "BACK":
                self._goto(_HOME, 0)
            return None
        n = len(self._history)
        if key in ("UP", "DOWN"):
            self._move(key, n)
        elif key == "OK" and n:
            self._open_detail(min(self._sel, n - 1))
        elif key == "BACK":
            self._leave_unsaved(self._history.has_unsaved(), self._stop_listen)
        return None

    def _stop_listen(self) -> None:
        self._orphan()
        self._listening = False
        self._history.clear()
        self._sel = 0

    def _start_listen(self) -> None:
        gen = self._orphan()
        self._listening, self._notice = True, None
        threading.Thread(target=self._listen_loop, args=(gen,), daemon=True).start()

    def _open_detail(self, i: int) -> None:
        self._read_sel = i
        self._detail = self._history.entries[i]
        self._set_actions(["Send", "Save"])
        self._sent_at = None
        self._goto(_DETAIL)

    def _key_detail(self, key: str) -> str | None:
        e = self._detail
        if key == "BACK":
            self._goto(_READ, self._read_sel)
            return None
        if self._sending or e is None:
            return None
        if key == "TAB":
            self._save_entry(e)
            return None
        action = self._action_key(key)
        if action == "Send":
            self._start_send(from_signal(e.signal), resume_listen=self._listening)
        elif action == "Save":
            self._save_entry(e)
        return None

    def _save_entry(self, e: HistoryEntry) -> None:
        sub = from_signal(e.signal)

        def mark(path: Path) -> None:
            e.saved = True

        self._ask_name(sub, suggest_name(sub), _DETAIL, on_saved=mark)
```

Replace the placeholder `_listen_loop` (the one returning `None`) with:

```python
    def _listen_loop(self, gen: int) -> None:
        """Read: keep calling rf_receive and fold every hit into the history."""
        while True:
            with self._lock:
                if gen != self._gen:
                    return
            try:
                with self._radio:
                    if gen != self._gen:
                        return
                    sig = self._ctx.hal.rf_receive(self._freq_mhz, timeout_s=_LISTEN_SLICE_S)
            except Exception as exc:  # noqa: BLE001 — shown on screen
                with self._lock:
                    if gen == self._gen:
                        self._listening = False
                        self._notice = f"Receive failed: {str(exc) or type(exc).__name__}"
                        self._notice_variant = "error"
                return
            if sig:
                decoded = try_decode(sig)
                with self._lock:
                    if gen == self._gen:
                        self._history.add(decoded, time.monotonic())
                time.sleep(_LISTEN_PACE_S)
```

- [ ] **Step 5: Add the Read renderers**

Add after `_render_raw`:

```python
    # --- read --------------------------------------------------------------

    def _render_read(self, c, img, t, body) -> None:
        x, y, w, h = body
        sm, xs = _default_font(t.font_size_sm), _default_font(t.font_size_xs)
        self._badge(c, img, t, f"{self._freq_mhz:.2f} MHz")
        StepTracker(_READ_STEPS, 1 if self._listening else 0).render(c, img, (x, y, w, _STEPS_H))
        y, h = y + _STEPS_H, h - _STEPS_H
        if not self._listening:
            self._render_tune(c, img, t, x, y, w, "Press OK, then press your remote.")
            hints = [("OK", "Listen"), ("BACK", "Back")]
        else:
            RadarPulse(anim_phase(), color=t.accent, bg=t.bg).render(c, img, (x, y, 20, 20))
            c.text((x + 26, y + 3), f"Listening on {self._freq_mhz:.2f} MHz", font=sm, fill=WARNING)
            now = time.monotonic()
            rows = [(entry_label(e), entry_tag(e, now)) for e in self._history.entries]
            list_h = h - 24 - (18 if self._notice else 0)
            if rows:
                self._render_list(c, t, (x, y + 24, w, list_h), rows, self._sel)
                hints = [("OK", "Open"), ("BACK", "Stop")]
            else:
                draw_alert(img, (x, y + 26, x + w, y + 44), "Press buttons on your remote.",
                           draw=c, variant="info")
                c.text((x, y + 50), "Each signal it hears shows up here.", font=xs, fill=t.muted)
                hints = [("BACK", "Stop")]
        self._notice_bar(c, img, t, (x, y, w, h))
        self._hints(c, img, t, hints)

    def _render_detail(self, c, img, t, body) -> None:
        x, y, w, h = body
        sm, xs = _default_font(t.font_size_sm), _default_font(t.font_size_xs)
        self._badge(c, img, t, f"{self._freq_mhz:.2f} MHz")
        StepTracker(_READ_STEPS, 2).render(c, img, (x, y, w, _STEPS_H))
        y, h = y + _STEPS_H, h - _STEPS_H
        e = self._detail
        if e is not None:
            sig = e.signal
            PulseTrain(durations_of(sig), color=t.accent).render(c, img, (x, y, w, 22))
            c.text((x, y + 24), fit(sm, protocol_label(sig), w), font=sm, fill=t.fg)
            more = f"  heard x{e.count}" if e.count > 1 else ""
            c.text((x, y + 38), fit(xs, signal_detail(sig) + more, w), font=xs, fill=t.muted)
            self._actions.render(c, img, (x, y + 52, w, 20), accent=t.accent)
            idle = "Saved." if e.saved else "Send it, or save it for later."
            self._send_status(c, img, t, x, y + 75, w, idle)
        self._notice_bar(c, img, t, (x, y, w, h))
        self._hints(c, img, t, [("OK", "Run"), ("TAB", "Save"), ("BACK", "List")])
```

- [ ] **Step 6: Remove the `xfail` marker**

Delete the `@pytest.mark.xfail(...)` line on `test_home_navigation_opens_each_screen` if it was added in Task 7.

- [ ] **Step 7: Run the tests and verify they pass**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_subghz_tool.py -v`
Expected: all PASS

- [ ] **Step 8: Lint**

Run: `make lint`
Expected: clean. If ruff reports an unused import (e.g. `SUCCESS`), delete it.

- [ ] **Step 9: Commit**

```bash
git add tools/rf/subghz.py tests/test_subghz_tool.py
git commit -m "feat(rf): add Read with a Momentum-style signal history

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 11: Remove `rf_listen` and migrate references

**Files:**
- Delete: `tools/rf/rf_listen.py`, `tests/test_rf_listen.py`
- Modify: `tests/test_rf_visuals.py:188-252`
- Modify: `tools/scripts/capture_screenshots.py:606-614`
- Modify: `tools/CLAUDE.md:144`

- [ ] **Step 1: Delete the old tool and its tests**

```bash
git rm tools/rf/rf_listen.py tests/test_rf_listen.py
```

- [ ] **Step 2: Migrate `tests/test_rf_visuals.py`**

In the `test_capture_screens_have_a_distinct_picture_per_state` parametrize list, delete the line:
```python
    ("tools.rf.rf_listen", "RfListenTool"),
```
Delete the three tests `test_listen_up_down_jumps_between_band_presets`, `test_listen_replay_shows_sending_then_sent` and `test_listen_ignores_keys_that_would_interrupt_a_listen`. Their behaviour is covered by `test_raw_tune_record_stop_and_save` (tuning), `test_read_detail_send_pauses_and_resumes_listening` (send) and `test_read_ignores_tuning_while_listening`. Then add this test, which keeps the "distinct picture per state" guarantee for the new tool:

```python
def test_subghz_read_and_raw_have_a_distinct_picture_per_state(ctx, tmp_path):
    from tools.rf.subghz import SubGhzTool
    from tools.rf._sublibrary import SubLibrary
    from tools.rf._subfile import SubFile
    tool = SubGhzTool(library=SubLibrary(tmp_path))
    tool.init(ctx)
    tool._enter_read()
    tune = _render(tool)
    tool._listening = True
    listening_empty = _render(tool)
    tool._history.add(_SIG, time.monotonic())
    listening = _render(tool)
    tool._listening = False
    tool._enter_raw()
    raw_idle = _render(tool)
    tool._recorded = SubFile(frequency=433_920_000, raw=[int(x) for x in _SIG["data"].split()])
    tool._set_actions(["Send", "Save", "New"])
    raw_done = _render(tool)
    tool._sent_at = time.monotonic()
    raw_sent = _render(tool)
    tool.deinit(ctx)
    states = [tune, listening_empty, listening, raw_idle, raw_done, raw_sent]
    for i, a in enumerate(states):
        for b in states[i + 1:]:
            assert _diff(a, b)
```

If the parametrized test becomes single-case, keep the parametrize decorator with the remaining `rf_scan` entry. Its `busy_attr` / `_error` branches for `RfListenTool` can be simplified to the `rf_scan` values.

- [ ] **Step 3: Update the screenshot entry**

In `tools/scripts/capture_screenshots.py`, replace the `40_rf_listen` shot with:

```python
    (
        Shot(
            slug="40_subghz",
            title="Sub-GHz",
            description="Sub-GHz Read: listening on 433.92 MHz with a history of captured remotes.",
            screen_type="ToolScreen",
            category="RF",
            tags=["rf", "subghz", "read", "replay"],
        ),
        nav_to("RF", "subghz") + ["OK", "OK"],
    ),
```

Then search for leftovers: `grep -rn "40_rf_listen\|rf_listen" --include=*.py --include=*.md --include=*.json --include=*.html . | grep -v docs/superpowers`. Update or remove each hit. Old screenshot files under the landing/store folders can stay until the next `docs(screenshots)` refresh. Say so in the PR description.

- [ ] **Step 4: Update `tools/CLAUDE.md`**

Replace:
```
**Reference implementation:** the RF tools (`tools/rf/rf_listen.py`, `rf_scan.py`,
`rf_spectrum.py`).
```
with:
```
**Reference implementation:** the RF tools (`tools/rf/subghz.py`, `rf_scan.py`,
`rf_spectrum.py`).
```

- [ ] **Step 5: Run the full suite and lint**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYTHONPATH=. .venv/bin/pytest tests/ -q
make lint
```
Expected: all pass, lint clean. Re-run `test_init_returns_under_16ms` once if it fails (known WSL2 flake).

- [ ] **Step 6: Commit**

```bash
git add -A tests/test_rf_visuals.py tools/scripts/capture_screenshots.py tools/CLAUDE.md
git commit -m "refactor(rf): replace RF Listen with the Sub-GHz tool

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 12: UI review and hand-off

**Files:**
- Possibly modify: `tools/rf/subghz.py` (layout fixes from the review)

- [ ] **Step 1: Run the `ui-review` skill on `tools/rf/subghz.py`**

Invoke the `ui-review` skill. It renders every state to PNG and audits against the rich-visuals requirement and the design system. States to cover: Home (radio OK / no radio), Read tune / listening empty / listening with rows / detail (idle, sending, sent), Read RAW idle / recording / stopped (+ truncated), Saved empty / list / file (sendable, blocked, unreadable), Name (save, rename), and every modal.

- [ ] **Step 2: Fix every severity-high finding (text that does not fit, missing next-step guidance)**

Adjust only the y-offsets and strings in the `_render_*` methods. Re-run `FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_subghz_tool.py tests/test_rf_visuals.py -q` and `make lint` after each change.

- [ ] **Step 3: Commit**

```bash
git add tools/rf/subghz.py
git commit -m "fix(rf): fit Sub-GHz screens after UI review

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 4: Hand the on-device validation to the user**

These steps cannot be automated (single radio, no external transmitter). Report them as **not done**:

1. With no remote nearby: Read RAW REC for 10 s. Note pulses/s (shown on screen) and CPU (`top`). Adjust `_REC_MAX_S` and `MAX_RECORD_PULSES` if needed.
2. Read on 433.92: press a real remote; rows must appear (decoded if Princeton).
3. Read RAW → Save → Saved → Send: the receiver must react.
4. Copy a `.sub` from a Flipper/Momentum into `~/.flint/subghz`, open it and send it.

If over-the-air fails, diff against Bruce (`bruce_cardputerzero --rf-info 433.92`, `~/git/bruce-cpz/src/platform/rf/rf_capture.cpp`) before changing the tool.
