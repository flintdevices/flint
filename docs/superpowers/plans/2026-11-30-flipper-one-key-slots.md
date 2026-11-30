# Flipper One Key-Slot Compatibility Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the action-bar / `KEY1`–`KEY5` contract (ADR-0022) board-aware, so the 21 tools and
3 shared pixie screens that already use it keep working byte-for-byte on the CardputerZero while
also working on Flipper One's 4 real slot buttons, with zero invented behavior for hardware this
repo has no profile for.

**Architecture:** Slot geometry and slot count move from a `pixie`-global constant into
`DeviceCapabilities`/`BoardProfile`, flowing through the existing `ctx.capabilities` /
`_FlintCapabilities` adapter path. `render_action_bar` gains an optional `base_centers` override
that is still proportionally scaled by the existing width-scaling helper, so every call site that
doesn't pass it keeps today's exact output. A new `FlipperNavFilter`, selected by `FLINT_TARGET`
alongside the existing `CardputerNavFilter`, maps Flipper's 4 buttons and menu key to
`KEY1`–`KEY4`/`HELP`. One hand-rolled screen (`rf_signal_gen.py`) gets a `TAB`-less fallback.

**Tech Stack:** Python 3.13, pytest, Pillow (pixie rendering), dataclasses for capability/profile
objects.

**Design doc:** `docs/superpowers/specs/2026-11-30-flipper-one-key-slots-design.md`

---

## Running tests in this worktree

This worktree has no `.venv` of its own; it shares the main checkout's. Always run:

```bash
cd /home/marivaldo/git/flint/.claude/worktrees/key-slots-flipper-one
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD \
  /home/marivaldo/git/flint/.venv/bin/pytest <args>
```

`PYTHONPATH=$PWD` is required — without it, pytest picks up the main checkout's editable install
instead of this worktree's files.

---

### Task 1: `render_action_bar` accepts a board-specific base geometry

**Files:**
- Modify: `pixie/action_bar.py`
- Test: `tests/test_action_bar.py`

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_action_bar.py` (after `test_slot_centers_scale_with_width`):

```python
def test_base_centers_override_changes_slot_count_and_position():
    img, d = _img()
    render_action_bar(d, img, ["A", "B", "C", "D"], base_centers=(49, 105, 161, 217))
    # 5th Cardputer slot (x=273) must be untouched — no tick, no box.
    assert img.getpixel((273, 169)) == (0, 0, 0)


def test_base_centers_truncates_actions_to_the_given_count():
    img, d = _img()
    # 5 actions supplied, but only 4 centers given: 5th is silently dropped.
    render_action_bar(d, img, ["A", "B", "C", "D", "E"], base_centers=(49, 105, 161, 217))
    assert img.getpixel((273, 169)) == (0, 0, 0)


def test_base_centers_none_keeps_default_cardputer_geometry():
    img, d = _img()
    render_action_bar(d, img, ["Save"])
    cx = SLOT_CENTERS[0]
    tick_rows = [y for y in range(170 - ACTION_BAR_H, 170) if img.getpixel((cx, y)) != (0, 0, 0)]
    assert 169 in tick_rows
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_action_bar.py -v`
Expected: the two new `base_centers` tests FAIL with `TypeError: render_action_bar() got an unexpected keyword argument 'base_centers'`. The third passes already (it doesn't use the new kwarg) — that's fine, it documents the no-op default.

- [ ] **Step 3: Implement**

In `pixie/action_bar.py`, replace the `slot_centers` function and `render_action_bar` signature:

```python
def _scale_centers(centers: Sequence[int], width: int) -> tuple[int, ...]:
    """Scale *centers* (defined at the ``_REF_W`` px reference canvas) to *width*."""
    if width == _REF_W:
        return tuple(centers)
    return tuple(round(c * width / _REF_W) for c in centers)


def slot_centers(width: int) -> tuple[int, ...]:
    """Slot x-centers for a canvas *width* px wide (the Cardputer's 5 slots)."""
    return _scale_centers(SLOT_CENTERS, width)
```

Then change `render_action_bar`'s signature and body:

```python
def render_action_bar(
    draw: "RenderTarget",
    img: "ImageType",
    actions: Sequence[str | None],
    *,
    base_centers: Sequence[int] | None = None,
    eink: bool = False,
) -> None:
    """Draw the positional action bar at the bottom of *img*.

    *actions* lists the labels for slots 1..N (``KEY1``...) left to right.
    ``None`` (or a missing entry) leaves a slot unused: only its tick is
    drawn, dimmed, so the key mapping stays visible.

    *base_centers* overrides the 5-slot Cardputer geometry with a board's own
    slot x-centers (e.g. a 4-slot board), defined at the ``_REF_W`` px
    reference canvas like :data:`SLOT_CENTERS`. ``None`` (the default) keeps
    today's exact Cardputer behavior. Extra entries in *actions* beyond
    ``len(base_centers)`` are silently dropped, never drawn.
    """
    w, h = img.width, img.height
    font = load_font(TEXT_SIZE["xs"])
    from PIL import Image

    measure = ImageDraw.Draw(Image.new("1", (1, 1)))

    y0 = h - ACTION_BAR_H + _BOX_TOP_MARGIN
    y1 = h - _TICK_H - 1
    box_h = y1 - y0 + 1
    half = SLOT_W // 2

    border = EINK_INK if eink else STONE_700
    label_color = EINK_INK if eink else TEXT_PRIMARY
    tick_on = EINK_INK if eink else TEXT_SECONDARY
    tick_off = EINK_INK if eink else STONE_600

    centers = _scale_centers(base_centers if base_centers is not None else SLOT_CENTERS, w)
    labels = list(actions)[:len(centers)]
    for i, cx in enumerate(centers):
        label = labels[i] if i < len(labels) else None
        draw.rectangle(
            [(cx - _TICK_W // 2, y1 + 1), (cx - _TICK_W // 2 + _TICK_W - 1, h - 1)],
            fill=tick_on if label else tick_off,
        )
        if not label:
            continue

        x0, x1 = cx - half, cx + half - 1
        if not eink:
            draw.rectangle([(x0, y0), (x1, y1)], fill=BG_ELEVATED)
        draw.rectangle([(x0, y0), (x1, y1)], outline=border, width=1)

        text = _fit(measure, label, LABEL_MAX_W, font)
        tw = int(measure.textlength(text, font=font))
        ty = y0 + (box_h - TEXT_SIZE["xs"]) // 2 - 1
        draw.text((cx - tw // 2, ty), text, fill=label_color, font=font)
```

No other function in the file changes. `SLOT_COUNT` keeps meaning "5, the Cardputer ceiling" — it
is used elsewhere (`test_action_bar_labels.py`) as a global ceiling check, which stays correct.

- [ ] **Step 4: Run tests to verify they pass**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_action_bar.py -v`
Expected: all PASS (12 tests: 9 existing + 3 new).

- [ ] **Step 5: Run the full action-bar label guard too**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_action_bar_labels.py -v`
Expected: all PASS unchanged (the scanner doesn't look at `base_centers`, only `actions`).

- [ ] **Step 6: Commit**

```bash
git add pixie/action_bar.py tests/test_action_bar.py
git commit -m "feat(ui): render_action_bar accepts a board-specific slot geometry

base_centers overrides the 5-slot Cardputer geometry (e.g. Flipper
One's 4 slots), still proportionally scaled to the canvas width.
None keeps today's exact Cardputer output.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

### Task 2: `pixie.capabilities.Capabilities` gains `action_slot_centers`

**Files:**
- Modify: `pixie/capabilities.py`
- Test: `tests/pixie/test_capabilities.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/pixie/test_capabilities.py`:

```python
def test_mock_capabilities_action_slot_centers_default_is_cardputer_geometry():
    caps = MockCapabilities()
    assert caps.action_slot_centers == (49, 105, 161, 217, 273)


def test_mock_capabilities_action_slot_centers_override():
    caps = MockCapabilities(action_slot_centers=(49, 105, 161, 217))
    assert caps.action_slot_centers == (49, 105, 161, 217)
```

- [ ] **Step 2: Run to verify failure**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/pixie/test_capabilities.py -v`
Expected: FAIL with `TypeError: __init__() got an unexpected keyword argument 'action_slot_centers'`.

- [ ] **Step 3: Implement**

In `pixie/capabilities.py`, add the property to the protocol and the mock:

```python
@runtime_checkable
class Capabilities(Protocol):
    @property
    def has_keyboard(self) -> bool: ...
    @property
    def display_width(self) -> int: ...
    @property
    def display_height(self) -> int: ...
    @property
    def has_dpad(self) -> bool: ...
    @property
    def soft_key_count(self) -> int: ...
    @property
    def action_slot_centers(self) -> tuple[int, ...]: ...


class MockCapabilities:
    def __init__(
        self,
        has_keyboard: bool = True,
        display_width: int = 320,
        display_height: int = 170,
        has_dpad: bool = False,
        soft_key_count: int = 4,
        action_slot_centers: tuple[int, ...] = (49, 105, 161, 217, 273),
    ) -> None:
        self._has_keyboard = has_keyboard
        self._display_width = display_width
        self._display_height = display_height
        self._has_dpad = has_dpad
        self._soft_key_count = soft_key_count
        self._action_slot_centers = action_slot_centers

    @property
    def has_keyboard(self) -> bool:
        return self._has_keyboard

    @property
    def display_width(self) -> int:
        return self._display_width

    @property
    def display_height(self) -> int:
        return self._display_height

    @property
    def has_dpad(self) -> bool:
        return self._has_dpad

    @property
    def soft_key_count(self) -> int:
        return self._soft_key_count

    @property
    def action_slot_centers(self) -> tuple[int, ...]:
        return self._action_slot_centers
```

- [ ] **Step 4: Run to verify pass**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/pixie/test_capabilities.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add pixie/capabilities.py tests/pixie/test_capabilities.py
git commit -m "feat(ui): add action_slot_centers to the pixie Capabilities protocol

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

### Task 3: `DeviceCapabilities` gains `action_slot_centers`

**Files:**
- Modify: `flint/hal/capabilities.py`
- Test: `tests/test_capabilities.py` (create if it does not already cover this)

- [ ] **Step 1: Write the failing test**

Check whether `tests/test_capabilities.py` exists:

Run: `ls tests/test_capabilities.py 2>&1`

If it exists, add this test to it; otherwise create it with this content:

```python
"""Tests for flint.hal.capabilities.DeviceCapabilities."""
from flint.hal.capabilities import DeviceCapabilities, PixelFormat


def test_device_capabilities_default_action_slot_centers_is_cardputer_geometry():
    caps = DeviceCapabilities(has_keyboard=True, display_width=320, display_height=170)
    assert caps.action_slot_centers == (49, 105, 161, 217, 273)


def test_device_capabilities_action_slot_centers_override():
    caps = DeviceCapabilities(
        has_keyboard=False, display_width=320, display_height=170,
        action_slot_centers=(49, 105, 161, 217),
    )
    assert caps.action_slot_centers == (49, 105, 161, 217)
```

- [ ] **Step 2: Run to verify failure**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_capabilities.py -v`
Expected: FAIL (`TypeError: unexpected keyword argument 'action_slot_centers'`, or `AttributeError` if the file already existed without this field).

- [ ] **Step 3: Implement**

In `flint/hal/capabilities.py`, add the field after `soft_key_count`:

```python
@dataclass(frozen=True)
class DeviceCapabilities:
    """Static description of what the current device can do.

    Obtained via ctx.capabilities or ctx.hal.capabilities().
    """
    has_keyboard: bool
    display_width: int
    display_height: int
    pixel_format: PixelFormat = PixelFormat.RGB565
    display_refresh_interval_ms: int = 0   # 0 = no constraint (TFT ≥30 fps)
    has_dpad: bool = False
    soft_key_count: int = 4
    action_slot_centers: tuple[int, ...] = (49, 105, 161, 217, 273)
```

- [ ] **Step 4: Run to verify pass**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_capabilities.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add flint/hal/capabilities.py tests/test_capabilities.py
git commit -m "feat(hal): add action_slot_centers to DeviceCapabilities

Default matches today's Cardputer geometry, so every board profile
that doesn't override it keeps identical behavior.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

### Task 4: Board profiles — fix Cardputer/RPi3B's `soft_key_count`, build out Flipper's

**Files:**
- Modify: `flint/hal/boards/cardputer.py`
- Modify: `flint/hal/boards/rpi3b.py`
- Modify: `flint/hal/boards/rpi3b_eink.py`
- Modify: `flint/hal/boards/__init__.py`
- Test: `tests/test_board_profiles.py` (create)

Before this task, no board profile sets `soft_key_count` explicitly, so every board — including
the CardputerZero, which has 5 physical slots — silently gets the dataclass default of `4`.
Nothing read the field until now, so this was latent. This task fixes it for every board that has
a physical keyboard (5 slots, Cardputer's geometry) and gives Flipper One its own values (4 slots,
the same x-positions as the Cardputer's first 4, per the confirmed physical layout).

- [ ] **Step 1: Write the failing test**

Create `tests/test_board_profiles.py`:

```python
"""Tests for per-board capability values (ADR-0022 follow-up: Flipper One)."""
from flint.hal.boards.cardputer import CARDPUTER_PROFILE
from flint.hal.boards.rpi3b import RPI3B_PROFILE
from flint.hal.boards import select_board
from flint.config import TARGET_FLIPPERONE


def test_cardputer_has_five_slots_at_vendor_geometry():
    caps = CARDPUTER_PROFILE.capabilities
    assert caps.soft_key_count == 5
    assert caps.action_slot_centers == (49, 105, 161, 217, 273)


def test_rpi3b_has_five_slots_too():
    caps = RPI3B_PROFILE.capabilities
    assert caps.soft_key_count == 5
    assert caps.action_slot_centers == (49, 105, 161, 217, 273)


def test_flipper_one_has_four_slots_matching_cardputers_first_four():
    caps = select_board(TARGET_FLIPPERONE).capabilities
    assert caps.has_keyboard is False
    assert caps.has_dpad is True
    assert caps.soft_key_count == 4
    assert caps.action_slot_centers == (49, 105, 161, 217)
```

- [ ] **Step 2: Run to verify failure**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_board_profiles.py -v`
Expected: FAIL — Cardputer/RPi3B's `soft_key_count` is `4` (wrong default), Flipper's `has_dpad`
is `False` and `soft_key_count` is `4` only by coincidence of the same wrong default (not by
design), so the clearer failure is on `action_slot_centers` not existing as an attribute error
once Task 3 is in place it will instead fail the `== 5` / `== (49,105,161,217)` assertions.

- [ ] **Step 3: Implement — Cardputer**

In `flint/hal/boards/cardputer.py`, add `soft_key_count=5` to the `DeviceCapabilities(...)` call
(the `action_slot_centers` default is already correct, no need to repeat it):

```python
CARDPUTER_PROFILE = BoardProfile(
    capabilities=DeviceCapabilities(
        has_keyboard=True,
        display_width=320,
        display_height=170,
        pixel_format=PixelFormat.RGB565,
        display_refresh_interval_ms=0,
        soft_key_count=5,
    ),
```

- [ ] **Step 4: Implement — RPi3B**

In `flint/hal/boards/rpi3b.py`, same fix:

```python
RPI3B_PROFILE = BoardProfile(
    capabilities=DeviceCapabilities(
        has_keyboard=True,
        display_width=320,
        display_height=170,
        pixel_format=PixelFormat.RGB565,
        display_refresh_interval_ms=0,
        soft_key_count=5,
    ),
```

- [ ] **Step 5: Implement — RPi3B e-ink**

`rpi3b_eink.py`'s display is 250×122, not 320×170. It keeps `has_keyboard=True` (same keyboard
HAT), so it also gets 5 slots; the existing `_scale_centers` proportional math (Task 1) already
adapts the 320-reference positions to its narrower panel — no extra work needed here beyond the
same `soft_key_count=5`:

```python
RPI3B_EINK_PROFILE = BoardProfile(
    capabilities=DeviceCapabilities(
        has_keyboard=True,
        display_width=250,
        display_height=122,
        pixel_format=PixelFormat.MONO1BIT,
        display_refresh_interval_ms=2000,
        soft_key_count=5,
    ),
```

- [ ] **Step 6: Implement — Flipper One and the emulator**

In `flint/hal/boards/__init__.py`, update both `emulator_profile` (set `soft_key_count=5` — the
emulator mirrors the Cardputer exactly, per `CardputerNavFilter`'s own docstring) and
`flipper_profile` (add `has_dpad=True`, `soft_key_count=4`, `action_slot_centers=(49, 105, 161, 217)`):

```python
        emulator_profile = BoardProfile(
            capabilities=DeviceCapabilities(
                has_keyboard=True,
                display_width=320,
                display_height=170,
                pixel_format=PixelFormat.RGB565,
                display_refresh_interval_ms=0,
                soft_key_count=5,
            ),
            ir_pins=None,
            gps_pins=CARDPUTER_PROFILE.gps_pins,
            rf_pins=CARDPUTER_PROFILE.rf_pins,
            nfc_pins=CARDPUTER_PROFILE.nfc_pins,
            lora_pins=CARDPUTER_PROFILE.lora_pins,
        )
        flipper_profile = BoardProfile(
            capabilities=DeviceCapabilities(
                has_keyboard=False,
                display_width=320,
                display_height=170,
                pixel_format=PixelFormat.RGB565,
                display_refresh_interval_ms=0,
                has_dpad=True,
                soft_key_count=4,
                action_slot_centers=(49, 105, 161, 217),
            ),
            ir_pins=None,
            gps_pins=None,
            rf_pins=None,
            nfc_pins=None,
            lora_pins=None,
        )
```

`display_width`/`display_height` for Flipper remain the inherited 320×170 placeholder — real
Flipper One panel geometry is an explicit, separate open gap (see the design doc's deferred list),
not addressed by this task.

- [ ] **Step 7: Run to verify pass**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_board_profiles.py -v`
Expected: all 3 PASS.

- [ ] **Step 8: Run the full existing board/capabilities test files to confirm no regressions**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_config.py tests/test_capabilities.py tests/pixie/test_capabilities.py -v`
Expected: all PASS.

- [ ] **Step 9: Commit**

```bash
git add flint/hal/boards/cardputer.py flint/hal/boards/rpi3b.py flint/hal/boards/rpi3b_eink.py flint/hal/boards/__init__.py tests/test_board_profiles.py
git commit -m "fix(hal): set soft_key_count explicitly on every board profile

Cardputer, RPi3B and RPi3B e-ink have 5 physical slots but silently
relied on DeviceCapabilities' wrong default of 4, since nothing read
the field before now. Flipper One's profile gets its real layout:
has_dpad, 4 slots at the same x-positions as the Cardputer's first
four (confirmed physical alignment).

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

### Task 5: Thread `action_slot_centers` through `flint/hal/assembly.py`

**Files:**
- Modify: `flint/hal/assembly.py`
- Test: `tests/test_assembly.py` (check for an existing capabilities test; add to it or create)

- [ ] **Step 1: Write the failing test**

Run: `grep -n "mock_caps\|build_real_caps" tests/*.py` to find any existing test file covering
these functions. Add the following test (to that file, or to a new
`tests/test_hal_assembly_capabilities.py` if none covers them):

```python
from flint.hal.assembly import mock_caps, build_real_caps
from flint.hal.boards import select_board
from flint.config import TARGET_FLIPPERONE, TARGET_CARDPUTER


def test_mock_caps_carries_action_slot_centers_for_flipper():
    caps = mock_caps(TARGET_FLIPPERONE)
    assert caps.action_slot_centers == (49, 105, 161, 217)
    assert caps.soft_key_count == 4


def test_mock_caps_carries_action_slot_centers_for_cardputer():
    caps = mock_caps(TARGET_CARDPUTER)
    assert caps.action_slot_centers == (49, 105, 161, 217, 273)
    assert caps.soft_key_count == 5


def test_build_real_caps_carries_action_slot_centers():
    profile = select_board(TARGET_FLIPPERONE)
    caps = build_real_caps(profile)
    assert caps.action_slot_centers == (49, 105, 161, 217)
```

- [ ] **Step 2: Run to verify failure**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest <that test file> -v`
Expected: FAIL — `mock_caps`/`build_real_caps` don't pass `action_slot_centers` through yet, so the
result falls back to `DeviceCapabilities`'s own default (5-tuple) even for Flipper.

- [ ] **Step 3: Implement**

In `flint/hal/assembly.py`, update both functions:

```python
def mock_caps(target: str) -> "DeviceCapabilities":
    from flint.hal.capabilities import DeviceCapabilities
    try:
        from flint.hal.boards import select_board
        base = select_board(target).capabilities
    except ValueError:
        from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
        return DeviceCapabilities(
            has_keyboard=False,
            display_width=DISPLAY_WIDTH,
            display_height=DISPLAY_HEIGHT,
        )
    return DeviceCapabilities(
        has_keyboard=base.has_keyboard,
        display_width=base.display_width,
        display_height=base.display_height,
        pixel_format=base.pixel_format,
        display_refresh_interval_ms=base.display_refresh_interval_ms,
        has_dpad=base.has_dpad,
        soft_key_count=base.soft_key_count,
        action_slot_centers=base.action_slot_centers,
    )


def build_real_caps(profile: "Any") -> "DeviceCapabilities":
    """Compute DeviceCapabilities for real hardware."""
    from flint.hal.capabilities import DeviceCapabilities
    base = profile.capabilities

    return DeviceCapabilities(
        has_keyboard=base.has_keyboard,
        display_width=base.display_width,
        display_height=base.display_height,
        pixel_format=base.pixel_format,
        display_refresh_interval_ms=base.display_refresh_interval_ms,
        has_dpad=base.has_dpad,
        soft_key_count=base.soft_key_count,
        action_slot_centers=base.action_slot_centers,
    )
```

Note `mock_caps`'s `except ValueError` fallback branch (unknown target) is left untouched — it
already omits `has_dpad`/`soft_key_count` too, so it keeps falling back to `DeviceCapabilities`'s
defaults, which is correct (an unrecognised target should not claim a confirmed geometry).

- [ ] **Step 4: Run to verify pass**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest <that test file> tests/test_board_profiles.py -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add flint/hal/assembly.py tests/
git commit -m "feat(hal): thread action_slot_centers through mock_caps and build_real_caps

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

### Task 6: `_FlintCapabilities` exposes `action_slot_centers`

**Files:**
- Modify: `flint/ui/app_shell.py`
- Test: `tests/test_app_shell.py` (add to existing capability-related tests, or create)

- [ ] **Step 1: Write the failing test**

Run: `grep -n "has_dpad\|soft_key_count\|_FlintCapabilities" tests/test_app_shell.py` to find
where `_FlintCapabilities` is already tested. Add alongside it:

```python
def test_flint_capabilities_exposes_action_slot_centers(ctx):
    from flint.ui.app_shell import _FlintCapabilities
    caps = _FlintCapabilities(ctx)
    assert caps.action_slot_centers == ctx.capabilities.action_slot_centers
```

(Match the existing fixture name used by the nearby `has_dpad`/`soft_key_count` tests in that file
— if they use a different fixture than `ctx`, use that one instead.)

- [ ] **Step 2: Run to verify failure**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_app_shell.py -v -k action_slot_centers`
Expected: FAIL with `AttributeError: '_FlintCapabilities' object has no attribute 'action_slot_centers'`.

- [ ] **Step 3: Implement**

In `flint/ui/app_shell.py`, add the property next to `soft_key_count`:

```python
    @property
    def has_dpad(self) -> bool:
        return self._ctx.capabilities.has_dpad

    @property
    def soft_key_count(self) -> int:
        return self._ctx.capabilities.soft_key_count

    @property
    def action_slot_centers(self) -> tuple[int, ...]:
        return self._ctx.capabilities.action_slot_centers
```

- [ ] **Step 4: Run to verify pass**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_app_shell.py -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add flint/ui/app_shell.py tests/test_app_shell.py
git commit -m "feat(ui): expose action_slot_centers through _FlintCapabilities

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

### Task 7: `ListMenuScreen` accepts a `slot_centers` override

**Files:**
- Modify: `pixie/screens/list_menu_screen.py`
- Test: `tests/test_list_menu_screen.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_list_menu_screen.py`:

```python
def test_slot_centers_override_is_forwarded_to_render_action_bar():
    screen = ListMenuScreen(
        items=[ListItem(label="x")], on_select=lambda i: None,
        actions=["Detect"], slot_centers=(49, 105, 161, 217),
    )
    with patch("pixie.screens.list_menu_screen.render_action_bar") as bar:
        screen.render(MockRenderTarget(), Image.new("RGB", (320, 170)), MockThemeProvider())
    bar.assert_called_once()
    assert bar.call_args.kwargs["base_centers"] == (49, 105, 161, 217)
```

Check the existing imports at the top of `tests/test_list_menu_screen.py` for `ListItem`,
`MockRenderTarget`/equivalent, `MockThemeProvider`, `patch`, `Image` — reuse whatever is already
imported there rather than re-importing with different names (the `patch` pattern at
`tests/test_list_menu_screen.py:267` shown during design research already mocks
`pixie.screens.list_menu_screen.render_action_bar` this exact way).

- [ ] **Step 2: Run to verify failure**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_list_menu_screen.py -v -k slot_centers`
Expected: FAIL — `ListMenuScreen.__init__()` doesn't accept `slot_centers` yet.

- [ ] **Step 3: Implement**

In `pixie/screens/list_menu_screen.py`, extend `__init__` and `render`:

```python
    def __init__(
        self,
        items: list[ListItem],
        on_select: Callable[[int], None],
        module_name: str = "",
        show_exit: bool = False,
        actions: Sequence[str | None] | None = None,
        slot_centers: Sequence[int] | None = None,
    ) -> None:
        # ADR-0022: when set, the footer is the positional action bar (labels
        # over keys 4–8) instead of the text hints. The host may reassign
        # ``actions`` between frames (e.g. Start/Stop) and handles KEY1…KEY5.
        self.actions = actions
        self.slot_centers = slot_centers
        self._on_select = on_select
```

(the rest of `__init__` is unchanged — only the two new lines above are added, right after the
existing `self.actions = actions` line).

Then, inside `render`, find the existing `render_action_bar(draw, img, self.actions)` call and
change it to:

```python
            render_action_bar(draw, img, self.actions, base_centers=self.slot_centers)
```

- [ ] **Step 4: Run to verify pass**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_list_menu_screen.py -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add pixie/screens/list_menu_screen.py tests/test_list_menu_screen.py
git commit -m "feat(ui): ListMenuScreen accepts a board-specific slot_centers override

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

### Task 8: `FileBrowserScreen.render` accepts a `slot_centers` override

**Files:**
- Modify: `pixie/screens/file_browser_screen.py`
- Test: `tests/test_file_browser_screen.py` (create if none exists covering this screen)

- [ ] **Step 1: Write the failing test**

Run: `find tests -iname "*file_browser*"` to check for an existing test file. Add this test to it,
or create `tests/test_file_browser_screen_slots.py`:

```python
"""Tests for FileBrowserScreen's board-specific action-bar geometry."""
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from pixie.screens.file_browser_screen import FileBrowserScreen
from pixie.theme_provider import MockThemeProvider


def test_slot_centers_override_is_forwarded_to_render_action_bar(tmp_path):
    screen = FileBrowserScreen(root=tmp_path, title="FILES")
    with patch("pixie.screens.file_browser_screen.render_action_bar") as bar:
        screen.render(
            draw=None, img=Image.new("RGB", (320, 170)), theme=MockThemeProvider(),
            actions=["Menu"], slot_centers=(49, 105, 161, 217),
        )
    bar.assert_called_once()
    assert bar.call_args.kwargs["base_centers"] == (49, 105, 161, 217)
```

(`draw=None` works here because the patched `render_action_bar` never actually touches it; if the
real test run shows `render` uses `draw` for anything before reaching the action-bar branch, use
a lightweight `ImageDraw.Draw(img)` instead of `None`.)

- [ ] **Step 2: Run to verify failure**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_file_browser_screen_slots.py -v`
Expected: FAIL — `render()` doesn't accept `slot_centers` yet.

- [ ] **Step 3: Implement**

In `pixie/screens/file_browser_screen.py`, extend the `render` signature and the action-bar call:

```python
    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        theme: Any = None,
        hints: list[tuple[str, str]] | None = None,
        actions: Sequence[str | None] | None = None,
        slot_centers: Sequence[int] | None = None,
    ) -> None:
```

and change the existing action-bar branch:

```python
        if actions is not None:
            render_action_bar(draw, img, actions, base_centers=slot_centers)
```

- [ ] **Step 4: Run to verify pass**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_file_browser_screen_slots.py -v`
Expected: PASS.

- [ ] **Step 5: Run the full file-manager test suite to check nothing broke**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_file_manager.py -v`
Expected: all PASS (file_manager.py's own calls aren't updated yet — that's Task 10 — but its
existing calls still work because `slot_centers` defaults to `None`).

- [ ] **Step 6: Commit**

```bash
git add pixie/screens/file_browser_screen.py tests/test_file_browser_screen_slots.py
git commit -m "feat(ui): FileBrowserScreen.render accepts a slot_centers override

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

### Task 9: Migrate `monitor_mode.py` (via `ListMenuScreen`)

**Files:**
- Modify: `tools/wifi/monitor_mode.py`
- Test: `tests/test_monitor_mode.py` (if it exists) or `tests/test_monitor_unavailable.py`

- [ ] **Step 1: Write the failing test**

Run: `grep -rln "class MonitorModeTool\|monitor_mode" tests/*.py` to find the right test file.
Add:

```python
def test_screen_uses_board_slot_centers(ctx):
    tool = MonitorModeTool()
    tool.init(ctx)
    assert tool._screen.slot_centers == ctx.capabilities.action_slot_centers
    tool.deinit(ctx)
```

(match whatever fixture/import names that test file already uses for `MonitorModeTool` and `ctx`).

- [ ] **Step 2: Run to verify failure**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest <that file> -v -k slot_centers`
Expected: FAIL — `tool._screen.slot_centers` is `None` (constructor default), not the capability
value.

- [ ] **Step 3: Implement**

In `tools/wifi/monitor_mode.py`, update both `ListMenuScreen(...)` constructions:

```python
    def _set_rows(self, items: list[ListItem]) -> None:
        self._items = items
        self._screen = ListMenuScreen(
            items=items, on_select=lambda i: None, module_name="Monitor Mode",
            actions=["Detect"],          # key 4 (ADR-0022)
            slot_centers=self._ctx.capabilities.action_slot_centers,
        )

    @staticmethod
    def _placeholder(text: str, ctx=None) -> ListMenuScreen:
        return ListMenuScreen(
            items=[ListItem(label=text)], on_select=lambda i: None, module_name="Monitor Mode",
            actions=["Detect"],          # key 4 (ADR-0022)
            slot_centers=ctx.capabilities.action_slot_centers if ctx is not None else None,
        )
```

There are 4 call sites of `self._placeholder(...)` in this file. Update each:

Line 53, inside `__init__` (no `ctx` exists yet at construction time — leave it unpassed, the
screen is replaced by `init(ctx)` immediately after construction anyway):
```python
        self._screen: ListMenuScreen = self._placeholder("Detecting...")
```
stays exactly as-is (no change — `ctx` defaults to `None`).

Line 77, inside `init(self, ctx)`, change:
```python
        self._screen = self._placeholder("Detecting...")
```
to:
```python
        self._screen = self._placeholder("Detecting...", ctx=ctx)
```

Line 189, inside `on_key(self, ctx, key)`, change:
```python
                self._screen = self._placeholder("Detecting...")
```
to:
```python
                self._screen = self._placeholder("Detecting...", ctx=ctx)
```

- [ ] **Step 4: Run to verify pass**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest <that file> -v`
Expected: PASS.

- [ ] **Step 5: Run the full monitor_mode test suite**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/ -v -k monitor_mode`
Expected: all PASS.

- [ ] **Step 6: Commit**

```bash
git add tools/wifi/monitor_mode.py tests/
git commit -m "feat(wifi): monitor_mode uses the board's action-bar slot geometry

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

### Task 10: Migrate `file_manager.py` (via `FileBrowserScreen` + its own direct call)

**Files:**
- Modify: `tools/system/file_manager.py`
- Test: `tests/test_file_manager.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_file_manager.py`:

```python
def test_browse_action_bar_uses_board_slot_centers(ctx, tool):
    tool.init(ctx)
    with patch("tools.system.file_manager.render_action_bar") as direct_bar, \
         patch.object(tool._browser, "render", wraps=tool._browser.render) as browser_render:
        img = Image.new("RGB", (320, 170))
        tool.render(ScaledDraw(img), img)
    # browse state goes through FileBrowserScreen.render(..., slot_centers=...)
    _, kwargs = browser_render.call_args
    assert kwargs.get("slot_centers") == ctx.capabilities.action_slot_centers
    tool.deinit(ctx)
```

Match this test's fixtures (`ctx`, `tool`, imports for `ScaledDraw`/`Image`/`patch`) to whatever
`tests/test_file_manager.py` already uses elsewhere in the file — read the top of the file first
and reuse its existing `tool`/`ctx` fixtures rather than redefining them.

- [ ] **Step 2: Run to verify failure**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_file_manager.py -v -k slot_centers`
Expected: FAIL — `tool.render`'s `self._browser.render(c, img, t, actions=["Menu"])` call doesn't
pass `slot_centers` yet.

- [ ] **Step 3: Implement**

In `tools/system/file_manager.py`, update the three call sites found during design research:

Change:
```python
            self._browser.render(c, img, t, actions=["Menu"])
```
to:
```python
            self._browser.render(c, img, t, actions=["Menu"], slot_centers=self._ctx.capabilities.action_slot_centers)
```

Change:
```python
            self._move_browser.render(c, img, t, actions=["Move"])
```
to:
```python
            self._move_browser.render(c, img, t, actions=["Move"], slot_centers=self._ctx.capabilities.action_slot_centers)
```

Change the editor's own direct call:
```python
            render_action_bar(c, img, ["Save"])
```
to:
```python
            render_action_bar(c, img, ["Save"], base_centers=self._ctx.capabilities.action_slot_centers)
```

- [ ] **Step 4: Run to verify pass**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_file_manager.py -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/system/file_manager.py tests/test_file_manager.py
git commit -m "feat(system): file_manager uses the board's action-bar slot geometry

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

### Task 11: Migrate the RF and LoRa direct call sites

**Files:**
- Modify: `tools/lora/lora_radio.py:143`
- Modify: `tools/rf/rf_scan.py:124`
- Modify: `tools/rf/nrf24_mousejack.py:135`
- Modify: `tools/rf/subghz.py:726`
- Modify: `tools/rf/rf_spectrum.py:118,144`
- Test: `tests/test_lora_radio.py`, `tests/test_rf_scan.py`, `tests/test_nrf24_mousejack.py`, `tests/test_subghz*.py`, `tests/test_rf_spectrum.py`

- [ ] **Step 1: Write the failing tests**

For each tool, add one test to its existing test file following this pattern (shown for
`rf_scan.py`; repeat with the matching tool/test-file names for the other four):

```python
def test_action_bar_uses_board_slot_centers(ctx, tool):
    tool.init(ctx)
    with patch("tools.rf.rf_scan.render_action_bar") as bar:
        img = Image.new("RGB", (320, 170))
        tool.render(ScaledDraw(img), img)
    assert bar.call_args.kwargs.get("base_centers") == ctx.capabilities.action_slot_centers
    tool.deinit(ctx)
```

Adjust the patched module path (`tools.lora.lora_radio`, `tools.rf.nrf24_mousejack`,
`tools.rf.subghz`, `tools.rf.rf_spectrum`) and the render-triggering setup (some of these tools
only reach the `render_action_bar` line in a specific state — read each file's existing tests for
how they get `tool.render` to reach that branch, e.g. setting `tool._running = True` first) to
match each file's real state machine. For `rf_spectrum.py`, which has two call sites (locked and
unlocked views), write one test per state.

- [ ] **Step 2: Run to verify failure**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_lora_radio.py tests/test_rf_scan.py tests/test_nrf24_mousejack.py tests/test_rf_spectrum.py -v -k slot_centers`
Expected: FAIL on all new tests.

- [ ] **Step 3: Implement — exact diffs**

`tools/lora/lora_radio.py:143`, change:
```python
            render_action_bar(c, img, ["Send", "Listen"])   # keys 4, 5
```
to:
```python
            render_action_bar(c, img, ["Send", "Listen"], base_centers=self._ctx.capabilities.action_slot_centers)   # keys 4, 5
```

`tools/rf/rf_scan.py:124`, change:
```python
        render_action_bar(c, img, ["Replay", "Rescan"])   # keys 4, 5
```
to:
```python
        render_action_bar(c, img, ["Replay", "Rescan"], base_centers=self._ctx.capabilities.action_slot_centers)   # keys 4, 5
```

`tools/rf/nrf24_mousejack.py:135`, change:
```python
            render_action_bar(c, img, ["Inject", "Rescan"])   # keys 4, 5
```
to:
```python
            render_action_bar(c, img, ["Inject", "Rescan"], base_centers=self._ctx.capabilities.action_slot_centers)   # keys 4, 5
```

`tools/rf/subghz.py:726`, change:
```python
            render_action_bar(c, img, self._action_labels)
```
to:
```python
            render_action_bar(c, img, self._action_labels, base_centers=self._ctx.capabilities.action_slot_centers)
```

`tools/rf/rf_spectrum.py:118`, change:
```python
            render_action_bar(c, img, ["Unlock", "Reset"])   # keys 4, 5
```
to:
```python
            render_action_bar(c, img, ["Unlock", "Reset"], base_centers=self._ctx.capabilities.action_slot_centers)   # keys 4, 5
```

`tools/rf/rf_spectrum.py:144`, change:
```python
        render_action_bar(c, img, ["Lock", "Reset"])   # keys 4, 5
```
to:
```python
        render_action_bar(c, img, ["Lock", "Reset"], base_centers=self._ctx.capabilities.action_slot_centers)   # keys 4, 5
```

- [ ] **Step 4: Run to verify pass**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_lora_radio.py tests/test_rf_scan.py tests/test_nrf24_mousejack.py tests/test_rf_spectrum.py -v -k slot_centers`
Expected: all PASS.

- [ ] **Step 5: Run each tool's full test file**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_lora_radio.py tests/test_rf_scan.py tests/test_nrf24_mousejack.py tests/test_rf_spectrum.py -v`
Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/ -v -k subghz`
Expected: all PASS.

- [ ] **Step 6: Commit**

```bash
git add tools/lora/lora_radio.py tools/rf/rf_scan.py tools/rf/nrf24_mousejack.py tools/rf/subghz.py tools/rf/rf_spectrum.py tests/
git commit -m "feat(rf): use the board's action-bar slot geometry in RF/LoRa tools

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

### Task 12: Migrate the IR, NFC and net direct call sites

**Files:**
- Modify: `tools/ir/ir_remote.py:781,838`
- Modify: `tools/nfc/nfc_apdu.py:289`
- Modify: `tools/nfc/nfc.py:627,718,859`
- Modify: `tools/net/anomaly_detector.py:350`
- Modify: `tools/net/cctv_scanner.py:850`
- Test: `tests/test_ir_remote.py`, `tests/test_nfc_apdu.py`, `tests/test_nfc.py`, `tests/test_anomaly_detector.py`, `tests/test_cctv_scanner.py`

- [ ] **Step 1: Write the failing tests**

Same pattern as Task 11 Step 1, one test per file, patching each tool's own module path for
`render_action_bar` and asserting `base_centers == ctx.capabilities.action_slot_centers`. For
`ir_remote.py` and `nfc.py`, which each have multiple call sites, write one test per reachable
state (drive `tool.render` into each branch the way that file's existing tests already do).

- [ ] **Step 2: Run to verify failure**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_ir_remote.py tests/test_nfc_apdu.py tests/test_nfc.py tests/test_anomaly_detector.py tests/test_cctv_scanner.py -v -k slot_centers`
Expected: FAIL on all new tests.

- [ ] **Step 3: Implement — exact diffs**

`tools/ir/ir_remote.py:781`, change:
```python
            render_action_bar(c, img, ["Learn", "Delete"])
```
to:
```python
            render_action_bar(c, img, ["Learn", "Delete"], base_centers=self._ctx.capabilities.action_slot_centers)
```

`tools/ir/ir_remote.py:838`, change:
```python
            render_action_bar(c, img, ["Retry"])
```
to:
```python
            render_action_bar(c, img, ["Retry"], base_centers=self._ctx.capabilities.action_slot_centers)
```

`tools/nfc/nfc_apdu.py:289`, change:
```python
            render_action_bar(c, img, ["Send", "Clear"])
```
to:
```python
            render_action_bar(c, img, ["Send", "Clear"], base_centers=self._ctx.capabilities.action_slot_centers)
```

`tools/nfc/nfc.py:627`, change:
```python
        render_action_bar(c, img, ["Delete"])
```
to:
```python
        render_action_bar(c, img, ["Delete"], base_centers=self._ctx.capabilities.action_slot_centers)
```

`tools/nfc/nfc.py:718`, change:
```python
        render_action_bar(c, img, [label for label, _ in self._saved_actions])
```
to:
```python
        render_action_bar(c, img, [label for label, _ in self._saved_actions], base_centers=self._ctx.capabilities.action_slot_centers)
```

`tools/nfc/nfc.py:859`, change:
```python
                render_action_bar(c, img, ["Save"])
```
to:
```python
                render_action_bar(c, img, ["Save"], base_centers=self._ctx.capabilities.action_slot_centers)
```

`tools/net/anomaly_detector.py:350`, change:
```python
        render_action_bar(c, img, [label for label, _ in self._slot_actions()])
```
to:
```python
        render_action_bar(c, img, [label for label, _ in self._slot_actions()], base_centers=self._ctx.capabilities.action_slot_centers)
```

`tools/net/cctv_scanner.py:850`, change:
```python
        render_action_bar(c, img, ["Stop" if scanning else "Scan", "Mode"])   # keys 4, 5
```
to:
```python
        render_action_bar(c, img, ["Stop" if scanning else "Scan", "Mode"], base_centers=self._ctx.capabilities.action_slot_centers)   # keys 4, 5
```

- [ ] **Step 4: Run to verify pass**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_ir_remote.py tests/test_nfc_apdu.py tests/test_nfc.py tests/test_anomaly_detector.py tests/test_cctv_scanner.py -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/ir/ir_remote.py tools/nfc/nfc_apdu.py tools/nfc/nfc.py tools/net/anomaly_detector.py tools/net/cctv_scanner.py tests/
git commit -m "feat(ir,nfc,net): use the board's action-bar slot geometry

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

### Task 13: Migrate the remaining Wi-Fi direct call sites

**Files:**
- Modify: `tools/wifi/eapol_inject.py:204`
- Modify: `tools/wifi/wifi_manager.py:249,283`
- Modify: `tools/wifi/station_scan.py:378`
- Modify: `tools/wifi/probe_scan.py:305,315`
- Modify: `tools/wifi/wps_attack.py:352`
- Modify: `tools/wifi/evil_twin.py:359,380`
- Modify: `tools/wifi/multissid_tracker.py:330`
- Modify: `tools/wifi/karma.py:373`
- Modify: `tools/wifi/human_detector.py:433,462`
- Test: the corresponding `tests/test_<tool>.py` for each

- [ ] **Step 1: Write the failing tests**

Same pattern as Task 11/12, one test per file/call-site-reachable-state.

- [ ] **Step 2: Run to verify failure**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_eapol_inject.py tests/test_wifi_manager*.py tests/test_station_scan.py tests/test_probe_scan.py tests/test_wps_attack.py tests/test_evil_twin.py tests/test_multissid_tracker.py tests/test_karma.py tests/test_human_detector.py -v -k slot_centers`
Expected: FAIL on all new tests.

- [ ] **Step 3: Implement — exact diffs**

`tools/wifi/eapol_inject.py:204`, change:
```python
        render_action_bar(c, img, ["Start" if not running else "Stop", "Mode"])   # keys 4, 5
```
to:
```python
        render_action_bar(c, img, ["Start" if not running else "Stop", "Mode"], base_centers=self._ctx.capabilities.action_slot_centers)   # keys 4, 5
```

`tools/wifi/wifi_manager.py:249`, change:
```python
        render_action_bar(c, img, ["Radio", "Nets", "Sniff"])   # keys 4, 5, 6
```
to:
```python
        render_action_bar(c, img, ["Radio", "Nets", "Sniff"], base_centers=self._ctx.capabilities.action_slot_centers)   # keys 4, 5, 6
```

`tools/wifi/wifi_manager.py:283`, change:
```python
        render_action_bar(c, img, ["Join", "Scan"])   # keys 4, 5
```
to:
```python
        render_action_bar(c, img, ["Join", "Scan"], base_centers=self._ctx.capabilities.action_slot_centers)   # keys 4, 5
```

`tools/wifi/station_scan.py:378`, change:
```python
        render_action_bar(c, img, ["Detail", "Sort"])   # keys 4, 5
```
to:
```python
        render_action_bar(c, img, ["Detail", "Sort"], base_centers=self._ctx.capabilities.action_slot_centers)   # keys 4, 5
```

`tools/wifi/probe_scan.py:305`, change:
```python
            render_action_bar(c, img, ["Start", "Export"])
```
to:
```python
            render_action_bar(c, img, ["Start", "Export"], base_centers=self._ctx.capabilities.action_slot_centers)
```

`tools/wifi/probe_scan.py:315`, change:
```python
        render_action_bar(c, img, ["Stop" if self._running else "Start", "Export"])
```
to:
```python
        render_action_bar(c, img, ["Stop" if self._running else "Start", "Export"], base_centers=self._ctx.capabilities.action_slot_centers)
```

`tools/wifi/wps_attack.py:352`, change:
```python
            render_action_bar(c, img, ["Retry"])   # key 4
```
to:
```python
            render_action_bar(c, img, ["Retry"], base_centers=self._ctx.capabilities.action_slot_centers)   # key 4
```

`tools/wifi/evil_twin.py:359`, change:
```python
            render_action_bar(c, img, ["Retry"])   # key 4
```
to:
```python
            render_action_bar(c, img, ["Retry"], base_centers=self._ctx.capabilities.action_slot_centers)   # key 4
```

`tools/wifi/evil_twin.py:380`, change:
```python
        render_action_bar(c, img, ["Select", "Scan"])   # keys 4, 5
```
to:
```python
        render_action_bar(c, img, ["Select", "Scan"], base_centers=self._ctx.capabilities.action_slot_centers)   # keys 4, 5
```

`tools/wifi/multissid_tracker.py:330`, change:
```python
            render_action_bar(c, img, ["Start", "Export"])
```
to:
```python
            render_action_bar(c, img, ["Start", "Export"], base_centers=self._ctx.capabilities.action_slot_centers)
```

`tools/wifi/karma.py:373`, change:
```python
        render_action_bar(c, img, ["Stop" if monitoring else "Watch", "Launch"])   # keys 4, 5
```
to:
```python
        render_action_bar(c, img, ["Stop" if monitoring else "Watch", "Launch"], base_centers=self._ctx.capabilities.action_slot_centers)   # keys 4, 5
```

`tools/wifi/human_detector.py:433` and `:462` (both identical), change each:
```python
        render_action_bar(c, img, self._slot_labels())
```
to:
```python
        render_action_bar(c, img, self._slot_labels(), base_centers=self._ctx.capabilities.action_slot_centers)
```

- [ ] **Step 4: Run to verify pass**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_eapol_inject.py tests/test_wifi_manager*.py tests/test_station_scan.py tests/test_probe_scan.py tests/test_wps_attack.py tests/test_evil_twin.py tests/test_multissid_tracker.py tests/test_karma.py tests/test_human_detector.py -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/wifi/eapol_inject.py tools/wifi/wifi_manager.py tools/wifi/station_scan.py tools/wifi/probe_scan.py tools/wifi/wps_attack.py tools/wifi/evil_twin.py tools/wifi/multissid_tracker.py tools/wifi/karma.py tools/wifi/human_detector.py tests/
git commit -m "feat(wifi): use the board's action-bar slot geometry in remaining tools

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

### Task 14: `rf_signal_gen.py` — `UP`/`DOWN` alias for the `TAB` focus toggle

**Files:**
- Modify: `tools/rf/rf_signal_gen.py`
- Test: `tests/test_rf_signal_gen.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_rf_signal_gen.py`, right after `test_tab_switches_focus_between_key_and_freq`:

```python
def test_up_down_also_switch_focus_between_key_and_freq(tool, ctx):
    """TAB has no physical equivalent on Flipper One; UP/DOWN must do the same job."""
    tool.init(ctx)
    assert tool._focus == "key"
    tool.on_key(ctx, "DOWN")
    assert tool._focus == "freq"
    tool.on_key(ctx, "UP")
    assert tool._focus == "key"
    tool.deinit(ctx)
```

- [ ] **Step 2: Run to verify failure**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_rf_signal_gen.py -v -k up_down_also_switch`
Expected: FAIL — `UP`/`DOWN` currently fall through `on_key` and return `None` without changing
`self._focus` (they're not in `("LEFT", "RIGHT")`, so the `LEFT`/`RIGHT` branch doesn't fire, and
there's no other branch for them).

- [ ] **Step 3: Implement**

In `tools/rf/rf_signal_gen.py`, change the `TAB` branch of `on_key`:

```python
    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if key in ("TAB", "UP", "DOWN"):
            self._focus = "freq" if self._focus == "key" else "key"
            return None
```

(this replaces the existing `if key == "TAB": ...` block — same body, wider key match).

- [ ] **Step 4: Run to verify pass**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_rf_signal_gen.py -v`
Expected: all PASS (including the pre-existing `test_tab_switches_focus_between_key_and_freq`).

- [ ] **Step 5: Commit**

```bash
git add tools/rf/rf_signal_gen.py tests/test_rf_signal_gen.py
git commit -m "fix(rf): rf_signal_gen's focus toggle also works with UP/DOWN

TAB has no physical equivalent on Flipper One. This is the only
hand-rolled (non-FormScreenBase) screen whose only TAB-bound action
had no existing fallback.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

### Task 15: `FlipperNavFilter` — raw-button-to-token contract

**Files:**
- Create: `flint/input/flipper_nav_filter.py`
- Test: `tests/test_flipper_nav_filter.py`

This filter defines the raw-token contract for Flipper One's 4 slot buttons and menu button,
since no real GPIO/evdev driver for this board exists in this repo yet (building that driver
needs real hardware access this repo does not have — tracked separately, see the design doc's
deferred list). The raw tokens below (`"BTN1"`..`"BTN4"`, `"MENU"`) are this filter's documented
input contract for whoever wires the real driver. D-pad/OK/BACK pass through unchanged, matching
the convention already used by `keyboard_input.py` and `RemoteInput`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_flipper_nav_filter.py`, mirroring `tests/test_cardputer_nav_filter.py`'s
structure:

```python
"""Tests for FlipperNavFilter — Flipper One's input layer.

Unlike the Cardputer's keyboard matrix, Flipper One's 4 slot buttons and menu
button are dedicated hardware (has_keyboard=False), so there is no
is_text_editing() gate here: these raw tokens never double as literal
characters.
"""
from flint.input.flipper_nav_filter import FlipperNavFilter


class _FakeInput:
    def __init__(self, keys):
        self._keys = list(keys)

    def get_key(self):
        return self._keys.pop(0) if self._keys else None


def _make_filter(keys):
    return FlipperNavFilter(_FakeInput(keys))


def test_four_buttons_map_to_action_slots():
    f = _make_filter(["BTN1", "BTN2", "BTN3", "BTN4"])
    assert [f.get_key() for _ in range(4)] == ["KEY1", "KEY2", "KEY3", "KEY4"]


def test_menu_button_maps_to_help():
    f = _make_filter(["MENU"])
    assert f.get_key() == "HELP"


def test_dpad_ok_back_pass_through_unchanged():
    f = _make_filter(["UP", "DOWN", "LEFT", "RIGHT", "OK", "BACK"])
    assert [f.get_key() for _ in range(6)] == ["UP", "DOWN", "LEFT", "RIGHT", "OK", "BACK"]


def test_never_emits_tab():
    """Flipper One has no TAB-equivalent physical key."""
    f = _make_filter(["BTN1", "MENU", "UP", "DOWN", "OK", "BACK"])
    seen = [f.get_key() for _ in range(6)]
    assert "TAB" not in seen


def test_returns_none_when_source_empty():
    f = _make_filter([])
    assert f.get_key() is None


def test_unrecognised_raw_token_passes_through():
    f = _make_filter(["BTN5"])
    assert f.get_key() == "BTN5"
```

- [ ] **Step 2: Run to verify failure**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_flipper_nav_filter.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'flint.input.flipper_nav_filter'`.

- [ ] **Step 3: Implement**

Create `flint/input/flipper_nav_filter.py`:

```python
"""Input filter for Flipper One's dedicated buttons.

Flipper One has no printable-key keyboard matrix (``has_keyboard=False``), so
unlike the Cardputer there is never a literal-character collision: its 4
slot buttons and menu button are dedicated hardware, always actions, never
text input. This filter has no ``is_text_editing`` gate for that reason.

No real GPIO/evdev driver for this board exists in this repo yet — that needs
real hardware access this repo does not have. This filter instead defines the
raw-token contract such a driver must emit for its 4 slot buttons and menu
button:

- ``BTN1``-``BTN4`` (the 4 buttons under the display, same physical position
  as the Cardputer's first 4 of 5 action keys) -> ``KEY1``-``KEY4``;
- ``MENU`` (the one extra button with no Cardputer equivalent) -> ``HELP``
  (same contract as the Cardputer's ``h``, ADR-0014/0022 — ``ToolScreen``
  already opens ``help_text``/``help_painter`` on ``HELP``).

The D-pad, ``OK`` and ``BACK`` are assumed to already arrive as those exact
tokens from the raw source (same convention as ``keyboard_input.py`` and
``RemoteInput``), so this filter passes them through unchanged.
"""
from __future__ import annotations

from flint.input.base import Input

_ACTION_MAP = {"BTN1": "KEY1", "BTN2": "KEY2", "BTN3": "KEY3", "BTN4": "KEY4"}
_HELP_MAP = {"MENU": "HELP"}
_SHORTCUTS = {**_ACTION_MAP, **_HELP_MAP}


class FlipperNavFilter(Input):
    """Wraps any Input and remaps Flipper One's dedicated-button raw tokens."""

    def __init__(self, source: Input) -> None:
        self._source = source

    def get_key(self) -> str | None:
        key = self._source.get_key()
        if key is None:
            return None
        return _SHORTCUTS.get(key, key)
```

- [ ] **Step 4: Run to verify pass**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_flipper_nav_filter.py -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add flint/input/flipper_nav_filter.py tests/test_flipper_nav_filter.py
git commit -m "feat(input): add FlipperNavFilter for Flipper One's dedicated buttons

Defines the raw-token contract (BTN1-BTN4, MENU) a future real driver
must emit; no is_text_editing gate needed since Flipper has no
keyboard. The real GPIO/evdev driver is out of scope (needs hardware
this repo doesn't have yet).

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

### Task 16: Wire the board-aware filter choice into `flint/main.py`

**Files:**
- Modify: `flint/main.py`
- Test: manual verification only (see Step 3) — `main()`'s input-wiring block has no existing
  direct unit test (it's exercised indirectly through the full app loop), so this task adds a
  small, directly-testable selector function instead of changing `main()` untested.

- [ ] **Step 1: Write the failing test**

Create `tests/test_nav_filter_selection.py`:

```python
"""Tests for flint.main's board-aware nav-filter selection."""
from flint.main import select_nav_filter
from flint.config import TARGET_CARDPUTER, TARGET_EMULATOR, TARGET_RPI3B, TARGET_FLIPPERONE
from flint.input.cardputer_nav_filter import CardputerNavFilter
from flint.input.flipper_nav_filter import FlipperNavFilter


class _FakeInput:
    def get_key(self):
        return None


def test_cardputer_and_emulator_and_rpi3b_get_cardputer_filter():
    for target in (TARGET_CARDPUTER, TARGET_EMULATOR, TARGET_RPI3B):
        wrapped = select_nav_filter(target, _FakeInput(), lambda: False)
        assert isinstance(wrapped, CardputerNavFilter)


def test_flipperone_gets_flipper_filter():
    wrapped = select_nav_filter(TARGET_FLIPPERONE, _FakeInput(), lambda: False)
    assert isinstance(wrapped, FlipperNavFilter)
```

- [ ] **Step 2: Run to verify failure**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_nav_filter_selection.py -v`
Expected: FAIL with `ImportError: cannot import name 'select_nav_filter' from 'flint.main'`.

- [ ] **Step 3: Implement**

In `flint/main.py`, add a new top-level function (place it above `main()`):

```python
def select_nav_filter(target: str, source, is_text_editing):
    """Pick the right board-specific nav filter for *target*.

    Defaults to CardputerNavFilter for every target except flipperone, since
    that's today's only board with a different physical button layout
    (no printable-key matrix, no is_text_editing gate needed there).
    """
    from flint.config import TARGET_FLIPPERONE
    if target == TARGET_FLIPPERONE:
        from flint.input.flipper_nav_filter import FlipperNavFilter
        return FlipperNavFilter(source)
    from flint.input.cardputer_nav_filter import CardputerNavFilter
    return CardputerNavFilter(source, is_text_editing)
```

Then, inside `main()`, replace:

```python
        # Shortcut keys (f/x/z/c arrows, 4–8 action slots, h help) are remapped
        # on every target and every source, so the emulator and the web remote
        # behave exactly like the device (ADR-0022).
        from flint.input.cardputer_nav_filter import CardputerNavFilter
        inputs = [
            CardputerNavFilter(inp, shell._app_shell.is_text_editing)
            for inp in inputs
        ]
```

with:

```python
        # Shortcut keys / action slots are remapped on every target and every
        # source, so the emulator and the web remote behave like the device
        # (ADR-0022; Flipper One gets its own filter, see select_nav_filter).
        inputs = [
            select_nav_filter(FLINT_TARGET, inp, shell._app_shell.is_text_editing)
            for inp in inputs
        ]
```

(`FLINT_TARGET` is already imported at the top of `flint/main.py`.)

- [ ] **Step 4: Run to verify pass**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_nav_filter_selection.py -v`
Expected: all PASS.

- [ ] **Step 5: Smoke-test that the emulator still boots** (manual verification, since `main()`
  itself has no direct unit test)

Run: `FLINT_HEADLESS=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD timeout 5 /home/marivaldo/git/flint/.venv/bin/python -m flint.main || true`
Expected: runs for ~5s without a traceback, then is killed by `timeout` (exit code 124) — this is
the existing way to smoke-check `main()` boots; a traceback before the timeout means the wiring
broke.

- [ ] **Step 6: Run the full test suite**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest -q`
Expected: all tests that passed at the start of this plan still pass, plus every new test added in
Tasks 1–16.

- [ ] **Step 7: Commit**

```bash
git add flint/main.py tests/test_nav_filter_selection.py
git commit -m "feat(input): select FlipperNavFilter or CardputerNavFilter by FLINT_TARGET

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

### Task 17: Extend the action-bar label-width CI guard for 4-slot boards

**Files:**
- Modify: `tests/test_action_bar_labels.py`

The existing scanner already measures every literal label against `LABEL_MAX_W` (slot width is
the same 52px box regardless of how many slots exist, so no label-width change is needed for a
4-slot board). What's missing is a check that a tool defining a 5th slot action doesn't silently
assume it's always reachable.

- [ ] **Step 1: Write the failing test**

Add to `tests/test_action_bar_labels.py`:

```python
def test_tools_with_a_fifth_slot_order_it_as_least_important():
    """ADR-0022 says slots are assigned left to right by importance. On a
    4-slot board (Flipper One) the 5th entry is silently unreachable, so a
    5-action tool's own ordering is the only thing protecting it from losing
    an important action there. This test is a reminder, not an enforcement:
    it lists every call site with exactly 5 literal actions so a reviewer
    double-checks ordering by hand when one is added or changed."""
    five_slot_calls = [
        f"{p}:{ln}"
        for p, ln, arg in _calls()
        if isinstance(arg, (ast.List, ast.Tuple)) and len(arg.elts) == 5
    ]
    # wifi_manager.py's Radio/Nets/Sniff bar currently has 3, not 5 — this
    # assertion documents today's actual count (no 5-action tool exists yet)
    # and will need updating, with a manual importance-ordering check, the
    # day one is added.
    assert five_slot_calls == []
```

- [ ] **Step 2: Run to verify it passes immediately**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest tests/test_action_bar_labels.py -v -k five_slot`
Expected: PASS immediately (no 5-action tool exists today, per the Task 11-13 migration list —
this is a documentation/regression-alarm test, not a new behavior, so there's no separate
"implement" step).

If it unexpectedly FAILS (meaning a 5-action tool was found), do not change the test to make it
pass — instead stop and report which call site it found, since that's exactly the case this test
exists to flag for manual review.

- [ ] **Step 3: Commit**

```bash
git add tests/test_action_bar_labels.py
git commit -m "test(ui): flag any 5-action tool for manual importance-order review

A 5th slot is silently unreachable on Flipper One's 4-button layout;
this documents today's baseline (no 5-action tool exists) so adding
one trips a visible review point instead of a silent gap.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

### Task 18: Full regression run and GitHub issues for deferred work

**Files:** none (verification + issue filing only)

- [ ] **Step 1: Run the complete test suite**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy FLINT_MOCK_HAL=1 PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/pytest -q`
Expected: 100% pass, no regressions against the pre-work baseline (3355 passed, recorded when this
worktree was created) plus every test added in Tasks 1–17.

- [ ] **Step 2: Run lint**

Run: `cd /home/marivaldo/git/flint/.claude/worktrees/key-slots-flipper-one && PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/ruff check . && PYTHONPATH=$PWD /home/marivaldo/git/flint/.venv/bin/mypy .`
Expected: clean (match whatever `make lint` runs — check the `Makefile`'s `lint` target first and
use its exact commands/flags if they differ from this).

- [ ] **Step 3: File the two deferred-work issues** (requires `gh` CLI access and the user's
  go-ahead to create issues, per project convention)

Open one issue for the footer visual unification:

```
Title: Unify render_action_bar with pixie/soft_keys.py's focus-navigable mode
Body:
pixie/soft_keys.py::SoftKeyBar already implements a second, currently unused
rendering mode (focus-highlighted slot, navigated by LEFT/RIGHT, activated by
OK) for a device with no dedicated slot buttons at all. Flipper One didn't
need it — it has 4 real slot buttons (see
docs/superpowers/specs/2026-11-30-flipper-one-key-slots-design.md). No
current device needs this fallback mode. Revisit only if/when a third device
with zero slot buttons is onboarded; extending or merging it with
render_action_bar before then is premature complexity.
```

Open a second issue for Flipper One's hardware gaps:

```
Title: Confirm Flipper One's real display resolution, pixel format, and HAL pin map
Body:
flint/hal/boards/__init__.py's flipper_profile currently reuses the
Cardputer's 320x170 RGB565 display geometry as a placeholder, and has
ir_pins/gps_pins/rf_pins/nfc_pins all set to None (no HAL support).
action_slot_centers=(49,105,161,217) is confirmed (same physical position as
the Cardputer's first 4 of 5 keys), but the rest of the board profile is
unconfirmed. Needed before any Flipper One code reaches real hardware. Also
covers building the real GPIO/evdev input driver that emits the raw tokens
FlipperNavFilter (flint/input/flipper_nav_filter.py) expects (BTN1-BTN4,
MENU) — that driver needs real device access this repo doesn't have yet.
```

- [ ] **Step 4: Final status report**

Summarize: tests passing, lint clean, both follow-up issues filed with their URLs, and the
worktree branch name/path ready for the user to review and merge.
