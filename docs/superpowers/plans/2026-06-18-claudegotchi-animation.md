# Claudegotchi Animation Redesign — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the pulsing-ellipse pet renderer with a robotic character that evolves across 4 tiers and reacts to 5 runtime states using PIL primitives.

**Architecture:** A `_TIER_PARTS` dictionary maps each tier to a list of part-drawing functions. `render_pet` iterates the list for the current tier, calling each function with `(draw, cx, cy, frame, state)`. State is resolved in `ClaudegotchiTool._resolve_state()` and passed through.

**Tech Stack:** PIL/Pillow (`ImageDraw`), Python `math`, `time.monotonic`

---

## File Map

| File | Change |
|---|---|
| `flint/gotchi/pet.py` | Full rewrite — new part functions + `_TIER_PARTS` dict |
| `tools/companion/claudegotchi.py` | Add `_resolve_state()`, new instance vars, update `render_pet` call |
| `tests/test_gotchi_pet.py` | Extend with state-variant tests |

---

## Task 1: Extend pet tests for states (TDD gate)

**Files:**
- Modify: `tests/test_gotchi_pet.py`

- [ ] **Step 1: Add state-coverage tests to the existing file**

Append these tests to `tests/test_gotchi_pet.py` (keep all existing tests intact):

```python
import pytest

_ALL_STATES = ["idle", "working", "thinking", "approval", "happy"]
_ALL_TIERS = [0, 1, 2, 3]


@pytest.mark.parametrize("tier", _ALL_TIERS)
@pytest.mark.parametrize("state", _ALL_STATES)
def test_render_state_does_not_crash(tier, state):
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    render_pet(draw, 60, 60, tier=tier, frame=0, state=state)


@pytest.mark.parametrize("tier", _ALL_TIERS)
@pytest.mark.parametrize("state", _ALL_STATES)
def test_render_state_changes_canvas(tier, state):
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    before = img.tobytes()
    render_pet(draw, 60, 60, tier=tier, frame=0, state=state)
    assert img.tobytes() != before


def test_render_state_default_is_idle():
    """render_pet without state= must not raise — backward compat."""
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    render_pet(draw, 60, 60, tier=0, frame=0)  # no state= kwarg


@pytest.mark.parametrize("frame", range(32))
def test_render_all_frames_idle(frame):
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    render_pet(draw, 60, 60, tier=0, frame=frame, state="idle")


@pytest.mark.parametrize("frame", range(64))
def test_render_all_frames_thinking(frame):
    """thinking state uses 64-frame antenna cycle — must not crash on any frame."""
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    render_pet(draw, 60, 60, tier=2, frame=frame, state="thinking")


def test_approval_uses_red_pixels():
    """approval state must draw red pixels (eyes/armor alert)."""
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    render_pet(draw, 60, 60, tier=0, frame=0, state="approval")
    pixels = list(img.getdata())
    red = [p for p in pixels if p[0] > 180 and p[1] < 80 and p[2] < 80]
    assert red, "approval state must render red pixels for alert eyes"
```

- [ ] **Step 2: Run new tests — expect failures on the state parameter**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_pet.py -v -k "state" 2>&1 | head -30
```

Expected: `TypeError: render_pet() got an unexpected keyword argument 'state'` (or similar). This confirms TDD gate is active.

---

## Task 2: Rewrite `flint/gotchi/pet.py`

**Files:**
- Modify: `flint/gotchi/pet.py`

- [ ] **Step 1: Replace the entire file content**

```python
from __future__ import annotations
import math
from typing import Callable
from PIL import ImageDraw

# Color palettes per tier: body, eye_on, eye_off, accent, trace
_COLORS = [
    {"body": (40, 44, 52),  "eye_on": (80, 200, 120),  "eye_off": (20, 60, 30),  "accent": (60, 160, 100), "trace": (30, 34, 42)},
    {"body": (44, 48, 60),  "eye_on": (80, 200, 120),  "eye_off": (20, 60, 30),  "accent": (100, 180, 140), "trace": (34, 38, 50)},
    {"body": (30, 60, 100), "eye_on": (100, 180, 255), "eye_off": (20, 40, 80),  "accent": (60, 140, 220), "trace": (20, 44, 76)},
    {"body": (60, 40, 10),  "eye_on": (255, 200, 60),  "eye_off": (80, 50, 10),  "accent": (220, 160, 20), "trace": (44, 30, 8)},
]

_RED_ALERT = (220, 40, 40)
_RED_OFF   = (60, 10, 10)

# Body dimensions
_BW = 20  # body half-width
_BH = 24  # body half-height


def _pulse(frame: int, state: str) -> int:
    """Return body size delta in pixels for idle breathing. 0 if state suppresses pulse."""
    if state in ("approval", "thinking"):
        return 0
    if state == "happy":
        return 3
    return int(2 * math.sin(frame * math.pi / 16))


def draw_body(draw: ImageDraw.ImageDraw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    c = _COLORS[min(tier, 3)]
    dp = _pulse(frame, state)
    bw, bh = _BW + dp, _BH + dp
    # Main rectangle
    draw.rectangle([cx - bw, cy - bh, cx + bw, cy + bh], fill=c["body"])
    # PCB trace lines (horizontal, evenly spaced)
    for i in range(1, 4):
        y = cy - bh + (2 * bh * i) // 4
        draw.line([cx - bw + 3, y, cx + bw - 3, y], fill=c["trace"], width=1)


def draw_antenna_basic(draw: ImageDraw.ImageDraw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    c = _COLORS[min(tier, 3)]
    dp = _pulse(frame, state)
    base_y = cy - _BH - dp

    if state == "approval":
        angle_deg = 0.0  # straight up (alert)
    elif state == "working":
        angle_deg = 6.0 * math.sin(frame * math.pi / 8)
    else:
        angle_deg = 3.0 * math.sin(frame * math.pi / 16)

    angle = math.radians(angle_deg)
    length = 12
    tip_x = cx + int(length * math.sin(angle))
    tip_y = base_y - int(length * math.cos(angle))
    draw.line([cx, base_y, tip_x, tip_y], fill=c["accent"], width=2)
    draw.ellipse([tip_x - 2, tip_y - 2, tip_x + 2, tip_y + 2], fill=c["accent"])


def draw_eyes(draw: ImageDraw.ImageDraw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    c = _COLORS[min(tier, 3)]

    if state == "approval":
        color = _RED_ALERT if (frame % 6) < 3 else _RED_OFF
    elif state == "working":
        color = c["eye_on"] if (frame % 4) < 2 else c["eye_off"]
    elif state == "thinking":
        color = c["eye_on"] if (frame % 40) < 2 else c["eye_off"]
    else:  # idle, happy
        color = c["eye_off"] if (frame % 28) == 0 else c["eye_on"]

    eo = 7  # eye horizontal offset from center
    ey = cy - 8  # eye y position
    ew, eh = 4, 3
    for ex in (cx - eo, cx + eo):
        draw.rectangle([ex - ew, ey - eh, ex + ew, ey + eh], fill=color)

    if state == "happy":
        # Smile arc below eyes
        draw.arc([cx - 6, ey + 4, cx + 6, ey + 10], start=0, end=180, fill=c["eye_on"], width=1)


def draw_antenna_pair(draw: ImageDraw.ImageDraw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    c = _COLORS[min(tier, 3)]
    dp = _pulse(frame, state)
    base_y = cy - _BH - dp

    if state == "approval":
        left_angle = math.radians(-20)
        right_angle = math.radians(20)
    elif state == "working":
        left_angle = math.radians(-3 + 6 * math.sin(frame * math.pi / 8))
        right_angle = math.radians(3 + 6 * math.sin(frame * math.pi / 8 + 0.5))
    elif state == "thinking":
        left_angle = math.radians(-2 * math.sin(frame * math.pi / 32))
        right_angle = math.radians(3 * math.sin(frame * math.pi / 64))
    else:
        left_angle = math.radians(-3 * math.sin(frame * math.pi / 16))
        right_angle = math.radians(3 * math.sin(frame * math.pi / 16 + 0.8))

    length = 12
    for base_x, angle, with_ball in ((cx - 6, left_angle, True), (cx + 6, right_angle, False)):
        tip_x = base_x + int(length * math.sin(angle))
        tip_y = base_y - int(length * math.cos(angle))
        draw.line([base_x, base_y, tip_x, tip_y], fill=c["accent"], width=2)
        if with_ball:
            draw.ellipse([tip_x - 2, tip_y - 2, tip_x + 2, tip_y + 2], fill=c["accent"])
        else:
            # Curved antenna: small extra segment
            tip2_x = tip_x + int(4 * math.sin(angle + 0.4))
            tip2_y = tip_y - int(4 * math.cos(angle + 0.4))
            draw.line([tip_x, tip_y, tip2_x, tip2_y], fill=c["accent"], width=1)


def draw_arms(draw: ImageDraw.ImageDraw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    c = _COLORS[min(tier, 3)]
    dp = _pulse(frame, state)
    arm_y = cy - 4  # vertical attachment point
    arm_len = 10
    lx = cx - _BW - dp  # left attachment x
    rx = cx + _BW + dp  # right attachment x

    # Left arm
    if state == "thinking":
        # Raised — pointing up
        draw.line([lx, arm_y, lx - 6, arm_y - arm_len], fill=c["accent"], width=2)
        draw.ellipse([lx - 8, arm_y - arm_len - 2, lx - 4, arm_y - arm_len + 2], fill=c["accent"])
    else:
        draw.line([lx, arm_y, lx - arm_len, arm_y + 4], fill=c["accent"], width=2)
        draw.ellipse([lx - arm_len - 2, arm_y + 2, lx - arm_len + 2, arm_y + 6], fill=c["accent"])

    # Right arm
    if state == "working":
        bob = int(4 * math.sin(frame * math.pi / 4))
        draw.line([rx, arm_y, rx + arm_len, arm_y + bob], fill=c["accent"], width=2)
        draw.ellipse([rx + arm_len - 2, arm_y + bob - 2, rx + arm_len + 2, arm_y + bob + 2], fill=c["accent"])
    else:
        draw.line([rx, arm_y, rx + arm_len, arm_y + 4], fill=c["accent"], width=2)
        draw.ellipse([rx + arm_len - 2, arm_y + 2, rx + arm_len + 2, arm_y + 6], fill=c["accent"])


def draw_armor(draw: ImageDraw.ImageDraw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    c = _COLORS[min(tier, 3)]
    dp = _pulse(frame, state)
    bw, bh = _BW + dp, _BH + dp

    if state == "approval":
        plate_color = _RED_ALERT if (frame % 6) < 3 else _RED_OFF
    else:
        plate_color = c["accent"]

    # Side plates
    draw.rectangle([cx - bw - 5, cy - bh + 4, cx - bw - 1, cy + bh - 4], fill=plate_color)
    draw.rectangle([cx + bw + 1, cy - bh + 4, cx + bw + 5, cy + bh - 4], fill=plate_color)

    if state == "happy":
        # 4 orbiting energy particles
        orbit_r = bw + 10
        for i in range(4):
            angle = (frame / 32.0) * 2 * math.pi + i * math.pi / 2
            px = cx + int(orbit_r * math.cos(angle))
            py = cy + int((orbit_r * 0.5) * math.sin(angle))
            draw.ellipse([px - 2, py - 2, px + 2, py + 2], fill=c["eye_on"])


# Part drawing functions receive tier via closure — wrap to inject tier
def _make_part(fn: Callable, tier: int) -> Callable:
    def _wrapped(draw, cx, cy, frame, state):
        fn(draw, cx, cy, frame, state, tier=tier)
    return _wrapped


def _parts_for(tier: int) -> list[Callable]:
    t = min(tier, 3)
    base = [draw_body, draw_antenna_basic]
    if t >= 1:
        base = [draw_body, draw_antenna_basic, draw_eyes]
    if t >= 2:
        base = [draw_body, draw_antenna_pair, draw_eyes, draw_arms]
    if t >= 3:
        base = [draw_body, draw_antenna_pair, draw_eyes, draw_arms, draw_armor]
    return [_make_part(fn, t) for fn in base]


def render_pet(
    draw: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    tier: int,
    frame: int,
    state: str = "idle",
) -> None:
    for part in _parts_for(tier):
        part(draw, cx, cy, frame, state)
```

- [ ] **Step 2: Run all pet tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_pet.py -v 2>&1 | tail -20
```

Expected: all tests pass, including the new state-parametrized ones.

- [ ] **Step 3: Run the full test suite to catch regressions**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest --tb=short 2>&1 | tail -20
```

Expected: all existing tests pass.

- [ ] **Step 4: Commit**

```bash
git add flint/gotchi/pet.py tests/test_gotchi_pet.py
git commit -m "feat(gotchi): rewrite pet renderer — robotic character with part system and 5 states"
```

---

## Task 3: Add `_resolve_state` and state tracking to `ClaudegotchiTool`

**Files:**
- Modify: `tools/companion/claudegotchi.py`

- [ ] **Step 1: Add `import time` at the top of the file**

The file already has `from __future__ import annotations` and other imports. Add `import time` after the stdlib imports block (before PIL imports).

In `tools/companion/claudegotchi.py`, find:

```python
from PIL import Image
```

Replace with:

```python
import time

from PIL import Image
```

- [ ] **Step 2: Add new instance variables to `__init__`**

Find:

```python
    def __init__(self) -> None:
        self._screen: int = 0
        self._frame: int = 0
        self._install_ip: str = ""
        self._install_url: str = ""
        self._qr_img = None  # PIL Image | None, cached after first render of screen 2
```

Replace with:

```python
    def __init__(self) -> None:
        self._screen: int = 0
        self._frame: int = 0
        self._install_ip: str = ""
        self._install_url: str = ""
        self._qr_img = None  # PIL Image | None, cached after first render of screen 2
        self._prev_tier: int = 0
        self._happy_until: float = 0.0
        self._last_tool_seen: str = ""
        self._last_tool_time: float = 0.0
```

- [ ] **Step 3: Initialize `_prev_tier` in `init`**

Find:

```python
    def init(self, ctx: "FlintContext") -> None:
        CLAUDEGOTCHI_RUNTIME.start(ctx)
```

Replace with:

```python
    def init(self, ctx: "FlintContext") -> None:
        CLAUDEGOTCHI_RUNTIME.start(ctx)
        self._prev_tier = CLAUDEGOTCHI_RUNTIME.tier
```

- [ ] **Step 4: Reset new vars in `deinit`**

Find:

```python
    def deinit(self, ctx: "FlintContext") -> None:
        self._install_ip = ""
        self._install_url = ""
        self._qr_img = None
```

Replace with:

```python
    def deinit(self, ctx: "FlintContext") -> None:
        self._install_ip = ""
        self._install_url = ""
        self._qr_img = None
        self._prev_tier = 0
        self._happy_until = 0.0
        self._last_tool_seen = ""
        self._last_tool_time = 0.0
```

- [ ] **Step 5: Add `_resolve_state` method**

Add this method to `ClaudegotchiTool`, before `render`:

```python
    def _resolve_state(self, rt) -> str:
        now = time.monotonic()
        current_tool = rt.last_tool or ""
        current_tier = rt.tier

        if rt.approval_pending:
            return "approval"

        if current_tool != self._last_tool_seen:
            self._last_tool_seen = current_tool
            self._last_tool_time = now

        if current_tier > self._prev_tier:
            self._prev_tier = current_tier
            self._happy_until = now + 2.0

        if now < self._happy_until:
            return "happy"

        if rt.connected and current_tool and (now - self._last_tool_time) < 3.0:
            return "working"

        if rt.connected and (now - self._last_tool_time) >= 3.0:
            return "thinking"

        return "idle"
```

- [ ] **Step 6: Update the `render_pet` call in `render`**

Find in `render`:

```python
        render_draw = draw._draw if hasattr(draw, "_draw") else draw
        render_pet(render_draw, _PET_X, body_y, tier, self._frame)  # type: ignore[arg-type]
        self._frame = (self._frame + 1) % 32
```

Replace with:

```python
        render_draw = draw._draw if hasattr(draw, "_draw") else draw
        _state = self._resolve_state(rt)
        render_pet(render_draw, _PET_X, body_y, tier, self._frame, _state)  # type: ignore[arg-type]
        self._frame = (self._frame + 1) % 64
```

Note: frame counter extended to 64 to support the thinking antenna's 64-frame cycle.

- [ ] **Step 7: Run the full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest --tb=short 2>&1 | tail -20
```

Expected: all tests pass.

- [ ] **Step 8: Run lint**

```bash
.venv/bin/ruff check tools/companion/claudegotchi.py flint/gotchi/pet.py && .venv/bin/mypy tools/companion/claudegotchi.py flint/gotchi/pet.py --ignore-missing-imports
```

Expected: no errors.

- [ ] **Step 9: Commit**

```bash
git add tools/companion/claudegotchi.py
git commit -m "feat(gotchi): add _resolve_state to ClaudegotchiTool — wire 5 animation states to render_pet"
```

---

## Task 4: Add `_resolve_state` unit tests

**Files:**
- Modify: `tests/test_claudegotchi_tool.py`

- [ ] **Step 1: Add state resolution tests**

Append to `tests/test_claudegotchi_tool.py`:

```python
def test_resolve_state_approval_takes_priority(ctx):
    from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    CLAUDEGOTCHI_RUNTIME._approval_pending = True
    state = tool._resolve_state(CLAUDEGOTCHI_RUNTIME)
    CLAUDEGOTCHI_RUNTIME._approval_pending = False
    tool.deinit(ctx)
    assert state == "approval"


def test_resolve_state_working_on_new_tool(ctx):
    from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    tool._last_tool_seen = "old_tool"
    tool._last_tool_time = time.monotonic()
    CLAUDEGOTCHI_RUNTIME._last_tool = "new_tool"
    CLAUDEGOTCHI_RUNTIME._running = True
    state = tool._resolve_state(CLAUDEGOTCHI_RUNTIME)
    CLAUDEGOTCHI_RUNTIME._last_tool = ""
    CLAUDEGOTCHI_RUNTIME._running = False
    tool.deinit(ctx)
    assert state == "working"


def test_resolve_state_thinking_after_3s(ctx):
    from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    tool._last_tool_seen = "some_tool"
    tool._last_tool_time = time.monotonic() - 4.0  # 4 seconds ago
    CLAUDEGOTCHI_RUNTIME._last_tool = "some_tool"
    CLAUDEGOTCHI_RUNTIME._running = True
    state = tool._resolve_state(CLAUDEGOTCHI_RUNTIME)
    CLAUDEGOTCHI_RUNTIME._last_tool = ""
    CLAUDEGOTCHI_RUNTIME._running = False
    tool.deinit(ctx)
    assert state == "thinking"


def test_resolve_state_happy_on_tier_up(ctx):
    from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
    from unittest.mock import PropertyMock, patch
    tool = _tool()
    tool.init(ctx)
    tool._prev_tier = 0
    with patch.object(type(CLAUDEGOTCHI_RUNTIME), "tier", new_callable=PropertyMock, return_value=1):
        state = tool._resolve_state(CLAUDEGOTCHI_RUNTIME)
    tool.deinit(ctx)
    assert state == "happy"


def test_resolve_state_idle_default(ctx):
    from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    tool._last_tool_time = time.monotonic() - 4.0
    state = tool._resolve_state(CLAUDEGOTCHI_RUNTIME)
    tool.deinit(ctx)
    assert state == "idle"
```

Also add `import time` at the top of the test file (after `import os`):

```python
import time
```

- [ ] **Step 2: Run the new tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_claudegotchi_tool.py -v -k "resolve_state" 2>&1 | tail -20
```

Expected: all 5 resolve_state tests pass.

- [ ] **Step 3: Run full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest --tb=short 2>&1 | tail -10
```

Expected: all tests pass.

- [ ] **Step 4: Commit**

```bash
git add tests/test_claudegotchi_tool.py
git commit -m "test(gotchi): add _resolve_state unit tests for all 5 animation states"
```

---

## Task 5: Final verification

- [ ] **Step 1: Run full test suite + lint**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest --tb=short && .venv/bin/ruff check flint/ tools/ && .venv/bin/mypy flint/gotchi/pet.py tools/companion/claudegotchi.py --ignore-missing-imports
```

Expected: all green, no lint errors.

- [ ] **Step 2: Push**

```bash
git push origin main
```
