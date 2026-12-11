# Radio Detector: RF Spectrum Band Switch Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give `tools/rf/rf_spectrum.py` a second curated frequency table for
the 779–928 MHz segment and a slot action to switch between it and the
existing 300–440 MHz table, so the tool covers both CC1101-supported ISM
regions the way Flipper One's Radio Detector switches between 2.4 GHz and
5 GHz.

**Architecture:** No HAL changes. `flint/hal/real/rf.py`'s `rf_rssi_at()` and
antenna-switch logic already work correctly across the full 280–928 MHz
range; this is a tool/UI-layer change only — one new curated table, one new
piece of tool state (`self._band`), and one new action-bar slot.

**Tech Stack:** Python, existing flint tool contract, pytest, mock HAL
(`FLINT_MOCK_HAL=1`).

See `docs/superpowers/specs/2026-12-11-radio-detector-design.md` for the full
investigation and design rationale (why 2.4 GHz is out of scope, why this is
the right scoped piece of work).

---

### Task 1: Add the high-band curated frequency table

**Files:**
- Modify: `tools/rf/ism_frequencies.py`
- Test: `tests/test_ism_frequencies.py` (new file)

- [ ] **Step 1: Write the failing test**

```python
# tests/test_ism_frequencies.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from tools.rf.ism_frequencies import (
    ISM_FREQUENCIES_MHZ,
    ISM_FREQUENCIES_HIGH_MHZ,
)


def test_high_band_table_is_sorted_and_nonempty():
    assert len(ISM_FREQUENCIES_HIGH_MHZ) > 0
    assert list(ISM_FREQUENCIES_HIGH_MHZ) == sorted(ISM_FREQUENCIES_HIGH_MHZ)


def test_high_band_table_stays_within_cc1101_upper_bands():
    # flint/hal/real/rf.py's _BANDS: (779, 899, ...) and (900, 928, ...) —
    # the two upper physical bands the CC1101 HAL already tunes correctly.
    for f in ISM_FREQUENCIES_HIGH_MHZ:
        assert 779.0 <= f <= 928.0


def test_high_band_table_includes_868_and_915_presets():
    # BAND_PRESETS_MHZ already names these as the common high-band remotes;
    # the sweep table must actually sample at or very near them.
    assert any(abs(f - 868.35) < 0.5 for f in ISM_FREQUENCIES_HIGH_MHZ)
    assert any(abs(f - 915.0) < 0.5 for f in ISM_FREQUENCIES_HIGH_MHZ)


def test_low_band_table_is_unchanged():
    # Regression guard: rf_scan.py and subghz_wardriving.py depend on this
    # exact name/content for the low band only — this change must not
    # touch it.
    assert ISM_FREQUENCIES_MHZ[0] == 300.000
    assert ISM_FREQUENCIES_MHZ[-1] == 440.175
    assert len(ISM_FREQUENCIES_MHZ) == 46
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_ism_frequencies.py -v`
Expected: FAIL — `ImportError: cannot import name 'ISM_FREQUENCIES_HIGH_MHZ'`

- [ ] **Step 3: Add the table**

Add to `tools/rf/ism_frequencies.py`, directly after the existing
`ISM_FREQUENCIES_MHZ` tuple (do not modify `ISM_FREQUENCIES_MHZ` itself):

```python
# Second curated sweep grid: the CC1101's upper two physical bands
# (779-899 and 900-928 MHz — see flint/hal/real/rf.py's _BANDS), for
# RF Spectrum's band-switch. Same density/spacing approach as the table
# above: real-world 868/915 MHz remotes and sensors cluster on a handful
# of known points rather than a continuum.
ISM_FREQUENCIES_HIGH_MHZ: tuple[float, ...] = (
    779.000, 783.000, 787.000, 791.000, 795.000, 799.000, 803.000, 807.000,
    811.000, 815.000, 819.000, 823.000, 827.000, 831.000, 835.000, 839.000,
    843.000, 847.000, 851.000, 855.000, 859.000, 863.000, 865.000, 866.000,
    867.000, 868.000, 868.300, 868.350, 868.500, 869.000, 873.000, 877.000,
    881.000, 885.000, 889.000, 893.000, 897.000, 902.000, 906.000, 908.000,
    910.000, 912.000, 914.000, 914.500, 915.000, 915.500, 916.000, 918.000,
    920.000, 922.000, 924.000, 926.000, 928.000,
)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_ism_frequencies.py -v`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add tools/rf/ism_frequencies.py tests/test_ism_frequencies.py
git commit -m "feat(rf): add high-band (779-928 MHz) curated sweep table"
```

---

### Task 2: Band-aware sweep state in `RfSpectrumTool`

**Files:**
- Modify: `tools/rf/rf_spectrum.py`
- Test: `tests/test_rf_spectrum.py`

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_rf_spectrum.py` (keep the existing import line and add a
second one below it):

```python
from tools.rf.ism_frequencies import ISM_FREQUENCIES_MHZ, ISM_FREQUENCIES_HIGH_MHZ


def test_defaults_to_low_band(tool):
    assert tool._band == 0
    assert tool._active_table() == ISM_FREQUENCIES_MHZ


def test_toggle_band_switches_table_and_resets_sweep(tool, ctx):
    tool.init(ctx)
    import time
    time.sleep(0.05)  # let the worker populate some rssi values
    assert any(v is not None for v in tool._rssi_by_freq)

    tool._toggle_band()

    assert tool._band == 1
    assert tool._active_table() == ISM_FREQUENCIES_HIGH_MHZ
    assert all(v is None for v in tool._rssi_by_freq)
    assert len(tool._rssi_by_freq) == len(ISM_FREQUENCIES_HIGH_MHZ)
    assert tool._peak_idx is None
    assert tool._peak_rssi is None
    tool.deinit(ctx)


def test_toggle_band_twice_returns_to_low_band(tool, ctx):
    tool.init(ctx)
    tool._toggle_band()
    tool._toggle_band()
    assert tool._band == 0
    assert tool._active_table() == ISM_FREQUENCIES_MHZ
    tool.deinit(ctx)


def test_worker_sweeps_the_full_high_band_table_after_toggle(tool, ctx):
    tool.init(ctx)
    tool._toggle_band()
    import time
    deadline = time.time() + 2.0
    while time.time() < deadline and any(v is None for v in tool._rssi_by_freq):
        time.sleep(0.02)
    tool.deinit(ctx)
    assert all(v is not None for v in tool._rssi_by_freq)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_rf_spectrum.py -v -k band`
Expected: FAIL — `AttributeError: 'RfSpectrumTool' object has no attribute '_band'`

- [ ] **Step 3: Implement band state**

In `tools/rf/rf_spectrum.py`, update the import line:

```python
from tools.rf.ism_frequencies import (
    BAND_PRESETS_MHZ,
    ISM_FREQUENCIES_MHZ,
    ISM_FREQUENCIES_HIGH_MHZ,
    describe_frequency,
)
```

In `__init__`, add after `self._rssi_by_freq = ...`:

```python
        self._band = 0  # 0 = 300-440 MHz, 1 = 779-928 MHz
```

Add a new method, placed near `_reset_sweep`:

```python
    def _active_table(self) -> tuple[float, ...]:
        return ISM_FREQUENCIES_HIGH_MHZ if self._band else ISM_FREQUENCIES_MHZ

    def _toggle_band(self) -> None:
        self._band = 1 - self._band
        self._reset_sweep()
```

Update `_reset_sweep` to size the arrays from the *active* table instead of
the hardcoded low-band one:

```python
    def _reset_sweep(self) -> None:
        self._rssi_by_freq = [None] * len(self._active_table())
        self._peak_idx = None
        self._peak_rssi = None
```

Update `_sweep_once` and `_lock` to read from `self._active_table()` instead
of the module-level `ISM_FREQUENCIES_MHZ` constant — replace every
`ISM_FREQUENCIES_MHZ` reference *inside these two methods only* with
`self._active_table()`:

```python
    def _sweep_once(self) -> None:
        """One coarse pass across the curated ISM table."""
        if self._ctx is None:
            return
        table = self._active_table()
        for i, freq in enumerate(table):
            if not self._running or self._locked:
                return
            self._probe_idx = i
            rssi = self._ctx.hal.rf_rssi_at(freq)
            self._rssi_by_freq[i] = rssi
            if self._peak_rssi is None or rssi > self._peak_rssi:
                self._peak_idx = i
                self._peak_rssi = rssi

    def _lock(self) -> None:
        """Stop the live sweep and refine toward the current peak."""
        if self._ctx is None or self._peak_idx is None:
            return
        self._locked = True
        base_freq = self._active_table()[self._peak_idx]

        steps = int(_FINE_HALF_SPAN_MHZ / _FINE_STEP_MHZ)
        best_freq = base_freq
        best_rssi = self._ctx.hal.rf_rssi_at(base_freq)
        for k in range(-steps, steps + 1):
            freq = base_freq + k * _FINE_STEP_MHZ
            rssi = self._ctx.hal.rf_rssi_at(freq)
            if rssi > best_rssi:
                best_rssi = rssi
                best_freq = freq

        self._locked_freq = best_freq
        self._locked_rssi = best_rssi
```

Leave `render()`'s `peak_freq = ISM_FREQUENCIES_MHZ[self._peak_idx]` line
(in the non-locked branch) — fix it in Task 3 alongside the axis labels,
since both need the same "which table is active" logic and belong together
in the render pass.

- [ ] **Step 4: Run tests to verify they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_rf_spectrum.py -v`
Expected: PASS (all tests, old and new — `test_worker_sweeps_the_full_ism_table`
and `test_lock_refines_toward_the_strongest_frequency` still pass because the
tool still defaults to `self._band == 0`, i.e. the unchanged low-band table).

- [ ] **Step 5: Commit**

```bash
git add tools/rf/rf_spectrum.py tests/test_rf_spectrum.py
git commit -m "feat(rf): band-aware sweep state in RF Spectrum"
```

---

### Task 3: Band-aware render (axis labels, peak frequency, band label)

**Files:**
- Modify: `tools/rf/rf_spectrum.py`
- Test: `tests/test_rf_spectrum.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_rf_spectrum.py`:

```python
def test_render_does_not_raise_on_high_band(tool, ctx):
    tool.init(ctx)
    tool._toggle_band()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_axis_labels_differ_by_band(tool):
    low_labels = tool._axis_labels()
    tool._band = 1
    high_labels = tool._axis_labels()
    assert low_labels != high_labels
    assert len(high_labels) > 0
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_rf_spectrum.py -v -k "high_band or axis_labels"`
Expected: FAIL — `_axis_labels` is currently a module-level function, not a
bound method, and the low-band `peak_freq` line will raise an `IndexError`
once `self._peak_idx` is sized for the (longer) high-band table but indexed
into the (shorter) low-band constant.

- [ ] **Step 3: Make `_axis_labels` a band-aware method**

Replace the module-level `_axis_labels()` function with a method on
`RfSpectrumTool` (remove the standalone function entirely):

```python
    def _axis_labels(self) -> list[tuple[int, str]]:
        """Frequency labels under the bars: a few recognisable points for
        whichever band is currently active."""
        table = self._active_table()
        if self._band:
            marks = {868.350: "868", 915.000: "915"}
        else:
            marks = {300.0: "300", 315.0: "315", 433.92: "434", 440.175: "440"}
        return [(table.index(f), t) for f, t in marks.items() if f in table]
```

Update the call site in `render()` from `_axis_labels()` to `self._axis_labels()`.

Update `render()`'s non-locked branch to use the active table consistently.
Replace:

```python
        n = len(ISM_FREQUENCIES_MHZ)
```

with:

```python
        table = self._active_table()
        n = len(table)
```

and replace:

```python
            peak_freq = ISM_FREQUENCIES_MHZ[self._peak_idx]
```

with:

```python
            peak_freq = table[self._peak_idx]
```

Add a one-line band indicator next to the "Sweeping..." text so the active
band is visible — change:

```python
            c.text((_PAD_X, info_y + 14), "Sweeping 300-440 MHz...", font=small, fill=_t.muted)
```

to:

```python
            band_range = "779-928 MHz" if self._band else "300-440 MHz"
            c.text((_PAD_X, info_y + 14), f"Sweeping {band_range}...", font=small, fill=_t.muted)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_rf_spectrum.py -v`
Expected: PASS (all tests)

- [ ] **Step 5: Commit**

```bash
git add tools/rf/rf_spectrum.py tests/test_rf_spectrum.py
git commit -m "feat(rf): band-aware axis labels and sweep text in RF Spectrum"
```

---

### Task 4: Band-switch action-bar slot

**Files:**
- Modify: `tools/rf/rf_spectrum.py`
- Test: `tests/test_rf_spectrum.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_rf_spectrum.py`:

```python
from pixie.keys import KEY3


def test_key3_toggles_band(tool, ctx):
    tool.init(ctx)
    assert tool._band == 0
    tool.on_key(ctx, KEY3)
    assert tool._band == 1
    tool.on_key(ctx, KEY3)
    assert tool._band == 0
    tool.deinit(ctx)


def test_key3_does_nothing_while_locked(tool, ctx):
    tool.init(ctx)
    import time
    time.sleep(0.05)
    tool.on_key(ctx, "OK")  # Lock
    assert tool._locked
    tool.on_key(ctx, KEY3)
    assert tool._band == 0  # unchanged — band switch only applies while sweeping
    tool.deinit(ctx)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_rf_spectrum.py -v -k key3`
Expected: FAIL — `KEY3` press currently falls through `on_key` and does
nothing, so `tool._band` never changes.

- [ ] **Step 3: Wire the new slot**

Update the `KEY1`/`KEY2` import line:

```python
from pixie.keys import KEY1, KEY2, KEY3
```

In `on_key()`, add a branch after the `KEY2` block (before the `BACK`
check):

```python
        if key == KEY3:
            if not self._locked:
                self._toggle_band()
            return None
```

In `render()`, update the unlocked-view action bar call from:

```python
        render_action_bar(c, img, ["Lock", "Reset"], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)   # keys 4, 5
```

to:

```python
        band_label = "865-928" if self._band == 0 else "300-440"
        render_action_bar(c, img, ["Lock", "Reset", band_label], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)   # keys 4, 5, 6
```

(The slot label shows the band you'd switch *to*, matching the Flipper
screenshot's own "5 GHz" button convention — it names the destination, not
the current state, since the band you're currently on is already shown in
the sweeping-text/header above.)

The locked view's action bar (`["Unlock", "Reset"]`) is unchanged — band
switching is intentionally unavailable while locked (Step 1's second test).

- [ ] **Step 4: Run the action-bar label-width guard**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_action_bar_labels.py -v`
Expected: PASS — `"865-928"` and `"300-440"` are each 7 characters.
**If this fails** (label too wide for the real TTF metrics), shorten to
`"865+"` / `"<440"` and re-run.

- [ ] **Step 5: Run full tool test suite**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_rf_spectrum.py tests/test_ism_frequencies.py tests/test_action_bar_labels.py -v`
Expected: PASS (all tests)

- [ ] **Step 6: Commit**

```bash
git add tools/rf/rf_spectrum.py tests/test_rf_spectrum.py
git commit -m "feat(rf): add Band slot (KEY3) to RF Spectrum action bar"
```

---

### Task 5: Update help text and docs

**Files:**
- Modify: `tools/rf/rf_spectrum.py` (`help_text`)
- Modify: `docs/roadmap-features.md` (if RF Spectrum / Radio Detector is tracked there — check first)

- [ ] **Step 1: Update `help_text`**

In `tools/rf/rf_spectrum.py`, change:

```python
    help_text = """# RF Spectrum
A live picture of the radio bands (300-440 MHz) using the CC1101 module.
Each bar is one frequency; the taller the bar, the stronger the signal there.
The orange bar is the strongest. Press your remote and watch it jump.
Use it to find an active channel before recording with RF Scan.

# Controls
OK      Lock onto the strongest frequency / unlock
5       Reset: restart the live sweep (4 = Lock/Unlock)
ESC     Exit
"""
```

to:

```python
    help_text = """# RF Spectrum
A live picture of the radio bands using the CC1101 module.
Each bar is one frequency; the taller the bar, the stronger the signal there.
The orange bar is the strongest. Press your remote and watch it jump.
Use it to find an active channel before recording with RF Scan.
Switch between the 300-440 MHz band and the 779-928 MHz band with 6.

# Controls
OK      Lock onto the strongest frequency / unlock
5       Reset: restart the live sweep (4 = Lock/Unlock)
6       Switch band (only while sweeping)
ESC     Exit
"""
```

- [ ] **Step 2: Check `docs/roadmap-features.md` for a Radio Detector row**

Run: `grep -n -i "radio detector\|rf_spectrum" docs/roadmap-features.md`

If a row references this issue/feature as planned/backlog, update it to
point at `rf_spectrum.py`'s band switch and note the 2.4 GHz scope decision
(link to the spec doc). If no such row exists, skip this step.

- [ ] **Step 3: Commit**

```bash
git add tools/rf/rf_spectrum.py docs/roadmap-features.md
git commit -m "docs(rf): document RF Spectrum band switch in help text"
```

(If Step 2 found no row to update, drop `docs/roadmap-features.md` from the
`git add`.)

---

### Task 6: Final verification

- [ ] **Step 1: Run full test suite**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest -q` (or the main
checkout's `.venv` per `feedback-worktree-pythonpath` if this worktree has
no venv of its own)
Expected: all tests pass, 0 failures.

- [ ] **Step 2: Run lint**

Run: `make lint`
Expected: clean (ruff, mypy, import-linter, custom guards).

- [ ] **Step 3: Update PR description checklist**

Note for the PR: **directly affected** — `tools/rf/rf_spectrum.py`.
**Indirectly affected** — none (`tools/rf/ism_frequencies.py` only gains a
new export; its existing `ISM_FREQUENCIES_MHZ` table, consumed by
`tools/rf/rf_scan.py` and `tools/rf/subghz_wardriving.py`, is unchanged).

- [ ] **Step 4: Update issue #175**

Comment on `flintdevices/issues-internal#175` linking the PR, summarizing:
2.4 GHz confirmed infeasible on current hardware (link spec doc's
Investigation section); shipped the 779-928 MHz band switch on RF Spectrum
instead, covering the other CC1101-supported ISM region with the same
proximity-hunt UX. Close the issue once the PR merges.
