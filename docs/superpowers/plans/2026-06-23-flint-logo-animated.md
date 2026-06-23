# Flint Logo Animated — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the static PNG mascot in the bootstrap splash screen with a procedurally-drawn, frame-animated Flint logo (arrowhead with blinking cyan cat-eye).

**Architecture:** New `flint/gotchi/logo.py` exposes `draw_flint_logo(draw, cx, cy, frame)` — same pattern as `pet.py`. The existing `flint/ui/screens/bootstrap_screen.py` subclass overrides `_render_splash()` to call `draw_flint_logo` using `int(self._elapsed * 20)` as the frame counter. No changes to `pixie/`.

**Tech Stack:** Python 3, Pillow (PIL), pytest

---

## File map

| Action | Path | Responsibility |
|--------|------|----------------|
| Create | `flint/gotchi/logo.py` | Procedural drawing of the Flint arrowhead logo, frame-based blink animation |
| Modify | `flint/ui/screens/bootstrap_screen.py` | Override `_render_splash()`, remove PNG mascot load |
| Create | `tests/test_gotchi_logo.py` | Smoke + pixel tests for `draw_flint_logo` |
| Modify | `tests/test_bootstrap_screen.py` | Add smoke tests for the animated flint splash |

---

## Task 1: `draw_flint_logo` — drawing function

**Files:**
- Create: `flint/gotchi/logo.py`
- Create: `tests/test_gotchi_logo.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_gotchi_logo.py`:

```python
import math
import pytest
from PIL import Image, ImageDraw


def _canvas():
    img = Image.new("RGB", (160, 160), (0, 0, 0))
    return img, ImageDraw.Draw(img)


def test_draw_flint_logo_does_not_crash():
    from flint.gotchi.logo import draw_flint_logo
    img, draw = _canvas()
    draw_flint_logo(draw, 80, 80, frame=0)


def test_draw_flint_logo_changes_canvas():
    from flint.gotchi.logo import draw_flint_logo
    img, draw = _canvas()
    before = img.tobytes()
    draw_flint_logo(draw, 80, 80, frame=0)
    assert img.tobytes() != before


def test_draw_flint_logo_has_cyan_pixels():
    """Logo must contain cyan pixels (crack + eye core)."""
    from flint.gotchi.logo import draw_flint_logo
    img, draw = _canvas()
    draw_flint_logo(draw, 80, 80, frame=0)
    pixels = [img.getpixel((x, y)) for x in range(160) for y in range(160)]
    cyan = [p for p in pixels if p[2] > 150 and p[0] < 80]
    assert cyan, "logo must render cyan pixels"


def test_draw_flint_logo_eye_open_at_frame_0():
    """Frame 0 is outside the blink window — eye should show cyan core."""
    from flint.gotchi.logo import draw_flint_logo, _lid_t
    assert _lid_t(0) == 0.0


@pytest.mark.parametrize("frame", range(80))
def test_draw_flint_logo_full_blink_cycle_no_crash(frame):
    from flint.gotchi.logo import draw_flint_logo
    img, draw = _canvas()
    draw_flint_logo(draw, 80, 80, frame=frame)


def test_lid_t_closes_at_frame_2():
    """Frame 2 should be mid-close (0 < lid_t < 1)."""
    from flint.gotchi.logo import _lid_t
    assert 0 < _lid_t(2) < 1


def test_lid_t_fully_closed_at_frame_4():
    """Frame 4 is the last close frame — lid_t should be 1.0."""
    from flint.gotchi.logo import _lid_t
    assert _lid_t(4) == pytest.approx(1.0)


def test_lid_t_fully_open_after_open_phase():
    """Frame >= CLOSE + OPEN (=18) should have lid_t == 0."""
    from flint.gotchi.logo import _lid_t
    assert _lid_t(18) == 0.0
    assert _lid_t(59) == 0.0


def test_lid_t_next_blink_starts_at_period():
    """At frame == PERIOD (60), blink restarts: lid_t > 0."""
    from flint.gotchi.logo import _lid_t
    assert _lid_t(60) == 0.0   # first frame of next cycle, not yet closed
    assert _lid_t(61) > 0.0
```

- [ ] **Step 2: Run to confirm all fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_logo.py -v 2>&1 | head -30
```

Expected: `ImportError: cannot import name 'draw_flint_logo' from 'flint.gotchi.logo'` (module doesn't exist yet).

- [ ] **Step 3: Create `flint/gotchi/logo.py`**

```python
from __future__ import annotations
import math
from PIL import ImageDraw

# ── Palette ──────────────────────────────────────────────────────────
_BODY    = (26, 30, 56)
_FACET_A = (34, 40, 62)
_FACET_B = (30, 36, 58)
_FACET_C = (36, 42, 64)
_FACET_D = (28, 34, 56)
_OUTLINE = (42, 48, 96)
_CRACK   = (6, 182, 212)    # CYAN_500
_SCLERA  = (10, 32, 64)
_IRIS    = (14, 77, 122)
_CORE    = (0, 188, 212)
_PUPIL   = (0, 26, 46)
_GLOW    = (103, 232, 249)

# ── Blink timing (20 fps) ─────────────────────────────────────────────
_FPS    = 20
_PERIOD = _FPS * 3    # blink every 3 s
_CLOSE  = 4           # frames to close lid
_OPEN   = 14          # frames to open lid

# ── Geometry (all coordinates relative to logo centre cx, cy) ────────
_ARROW_PTS = [
    (0, -42), (32, -4), (26, 14), (18, 30),
    (0, 46), (-18, 30), (-26, 14), (-32, -4),
]

_FACETS = [
    ([(0, -42), (18, -20), (0, -12), (-18, -20)],         _FACET_A),
    ([(18, -20), (32, -4), (14, 2), (0, -12)],            _FACET_B),
    ([(-18, -20), (0, -12), (-14, 2), (-32, -4)],         _FACET_C),
    ([(0, -12), (14, 2), (10, 18), (0, 22), (-10, 18), (-14, 2)], _FACET_D),
]

_CRACK_PTS = [(2, -38), (5, -26), (1, -16), (6, -4)]

_EYE_DX, _EYE_DY = 6, 4
_EYE_RX, _EYE_RY = 14, 9


def _lid_t(frame: int) -> float:
    """Eyelid coverage fraction: 0.0 = open, 1.0 = fully closed."""
    phase = frame % _PERIOD
    if phase < _CLOSE:
        return phase / _CLOSE
    if phase < _CLOSE + _OPEN:
        return 1.0 - (phase - _CLOSE) / _OPEN
    return 0.0


def draw_flint_logo(draw: ImageDraw.ImageDraw, cx: int, cy: int, frame: int) -> None:
    """Draw the Flint arrowhead logo centred at (cx, cy) for the given frame."""
    # 1. Body
    pts = [(cx + dx, cy + dy) for dx, dy in _ARROW_PTS]
    draw.polygon(pts, fill=_BODY, outline=_OUTLINE)

    # 2. Facets
    for rel_pts, fill in _FACETS:
        fpts = [(cx + dx, cy + dy) for dx, dy in rel_pts]
        draw.polygon(fpts, fill=fill)

    # 3. Crack
    crack = [(cx + dx, cy + dy) for dx, dy in _CRACK_PTS]
    draw.line(crack, fill=_CRACK, width=2)
    gx, gy = crack[1]
    draw.ellipse([gx - 2, gy - 2, gx + 2, gy + 2], fill=_CRACK)

    # 4. Eye
    ex, ey = cx + _EYE_DX, cy + _EYE_DY
    rx, ry = _EYE_RX, _EYE_RY

    draw.ellipse([ex - rx - 4, ey - ry - 3, ex + rx + 4, ey + ry + 3],
                 outline=_GLOW, width=1)
    draw.ellipse([ex - rx, ey - ry, ex + rx, ey + ry], fill=_SCLERA)
    draw.ellipse([ex - (rx - 3), ey - (ry - 2), ex + (rx - 3), ey + (ry - 2)],
                 fill=_IRIS)
    draw.ellipse([ex - 5, ey - 6, ex + 5, ey + 6], fill=_CORE)
    draw.ellipse([ex - 2, ey - 5, ex + 2, ey + 5], fill=_PUPIL)
    draw.ellipse([ex + 2, ey - 4, ex + 6, ey - 1], fill=(255, 255, 255))

    # 5. Eyelid (horizontal scan clipped to eye ellipse)
    lid = _lid_t(frame)
    if lid > 0:
        lid_h = int(2 * ry * lid)
        for row in range(ey - ry, ey - ry + lid_h + 1):
            dy_norm = (row - ey) / ry
            if dy_norm < -1 or dy_norm > 1:
                continue
            half_w = int(rx * math.sqrt(max(0.0, 1.0 - dy_norm ** 2)))
            if half_w > 0:
                draw.line([(ex - half_w, row), (ex + half_w, row)], fill=_BODY)

    # 6. Eye outline
    draw.ellipse([ex - rx, ey - ry, ex + rx, ey + ry], outline=_OUTLINE, width=1)
```

- [ ] **Step 4: Run tests — expect them to pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_logo.py -v
```

Expected: all green. If `test_lid_t_next_blink_starts_at_period` fails, check the `_lid_t` phase arithmetic — `frame=60` gives `phase=0`, which is `_CLOSE=4` threshold: `0 < 4` → returns `0/4 = 0.0`, correct. `frame=61` gives `phase=1` → `1/4 = 0.25 > 0`, correct.

- [ ] **Step 5: Run full test suite to check no regressions**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -x -q 2>&1 | tail -10
```

Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add flint/gotchi/logo.py tests/test_gotchi_logo.py
git commit -m "feat(gotchi): add procedural draw_flint_logo with blink animation"
```

---

## Task 2: Wire animated logo into the bootstrap splash screen

**Files:**
- Modify: `flint/ui/screens/bootstrap_screen.py`
- Modify: `tests/test_bootstrap_screen.py`

- [ ] **Step 1: Write the failing tests**

Add to the bottom of `tests/test_bootstrap_screen.py`:

```python
# ------------------------------------------------------------------
# Flint subclass — animated splash
# ------------------------------------------------------------------

def _flint_screen(**kwargs):
    from flint.ui.screens.bootstrap_screen import BootstrapScreen as FlintBootstrapScreen
    return FlintBootstrapScreen(
        missing_required=kwargs.get("missing_required", []),
        missing_optional=kwargs.get("missing_optional", []),
    )


def _flint_render(screen) -> None:
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    screen.render(draw, img)


def test_flint_splash_renders_without_crash():
    s = _flint_screen()
    _flint_render(s)


def test_flint_splash_renders_with_elapsed_time():
    """Animated frame should draw correctly at various elapsed values."""
    s = _flint_screen()
    for elapsed in [0.0, 0.5, 1.0, 1.5, 2.0]:
        s._elapsed = elapsed
        _flint_render(s)


def test_flint_splash_has_cyan_pixels():
    """Splash canvas must contain cyan pixels from the logo."""
    s = _flint_screen()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    screen_module = __import__("pixie.screens.bootstrap_screen", fromlist=["_State"])
    s._state = screen_module._State.SPLASH
    s.render(draw, img)
    pixels = [img.getpixel((x, y)) for x in range(320) for y in range(170)]
    cyan = [p for p in pixels if p[2] > 150 and p[0] < 80]
    assert cyan, "flint splash must contain cyan pixels from the animated logo"


def test_flint_splash_blink_frame_no_crash():
    """Frame at blink close phase (frame=2 of 20fps) must not crash."""
    s = _flint_screen()
    s._elapsed = 2 / 20  # frame 2 = mid-close
    _flint_render(s)
```

- [ ] **Step 2: Run to confirm the new tests fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_bootstrap_screen.py::test_flint_splash_renders_without_crash -v
```

Expected: `FAIL` — `FlintBootstrapScreen._render_splash` still delegates to pixie which tries to paste the mascot PNG (or calls the old mascot loader).

- [ ] **Step 3: Override `_render_splash` in `flint/ui/screens/bootstrap_screen.py`**

Replace the entire file with:

```python
"""Flint adapter for pixie's generic BootstrapScreen.

Renders an animated procedural logo in the splash screen instead of a static PNG.
"""
from __future__ import annotations

from pixie.screens.bootstrap_screen import BootstrapScreen as _PixieBootstrapScreen, BOOTSTRAP_DURATION  # noqa: F401
from pixie.font import load_font
from pixie.tokens import TEXT_SIZE, CYAN_500, TEXT_MUTED

from flint.gotchi.logo import draw_flint_logo

_LOGO_H = 84
_FPS    = 20


class BootstrapScreen(_PixieBootstrapScreen):
    """BootstrapScreen with animated Flint logo in the splash screen."""

    def __init__(self, missing_required, missing_optional):
        from flint.config import VERSION
        super().__init__(
            missing_required,
            missing_optional,
            version=VERSION,
            mascot=None,
        )

    def _render_splash(self, draw, img, w: int, h: int) -> None:
        font_xl = load_font(TEXT_SIZE["xl"])
        font_xs = load_font(TEXT_SIZE["xs"])

        title_h  = 26
        version_h = 14
        gap      = 6
        total_h  = title_h + gap + _LOGO_H + gap + version_h
        y        = (h - total_h) // 2

        title = "FLINT"
        try:
            tw = int(draw.textlength(title, font=font_xl))
        except Exception:
            tw = len(title) * 12
        draw.text(((w - tw) // 2, y), title, font=font_xl, fill=CYAN_500)
        y += title_h + gap

        frame = int(self._elapsed * _FPS)
        draw_flint_logo(draw, w // 2, y + _LOGO_H // 2, frame)
        y += _LOGO_H + gap

        if self._version:
            ver_text = f"v{self._version}"
            try:
                vw = int(draw.textlength(ver_text, font=font_xs))
            except Exception:
                vw = len(ver_text) * 6
            draw.text(((w - vw) // 2, y), ver_text, font=font_xs, fill=TEXT_MUTED)
```

- [ ] **Step 4: Run the new tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_bootstrap_screen.py -v -k "flint"
```

Expected: all 4 new tests pass. If `test_flint_splash_has_cyan_pixels` fails, the issue is likely that `ScaledDraw` wraps the draw calls — check that `draw_flint_logo` is receiving the `ScaledDraw` object (it satisfies the `ImageDraw.ImageDraw` interface via duck-typing, so it should work).

- [ ] **Step 5: Run the full bootstrap test suite to confirm no regressions**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_bootstrap_screen.py -v
```

Expected: all existing tests still pass (they use the pixie `BootstrapScreen` directly, not the flint subclass).

- [ ] **Step 6: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -x -q 2>&1 | tail -10
```

Expected: all pass.

- [ ] **Step 7: Lint**

```bash
.venv/bin/ruff check flint/gotchi/logo.py flint/ui/screens/bootstrap_screen.py
.venv/bin/mypy flint/gotchi/logo.py flint/ui/screens/bootstrap_screen.py --ignore-missing-imports
```

Expected: no errors. If mypy complains about `draw: ImageDraw.ImageDraw` type on `ScaledDraw`, add `# type: ignore` on the `draw_flint_logo` call only — the duck-typing is intentional.

- [ ] **Step 8: Commit**

```bash
git add flint/ui/screens/bootstrap_screen.py tests/test_bootstrap_screen.py
git commit -m "feat(ui): replace static mascot PNG with animated flint logo in splash screen"
```

---

## Done

After both tasks:
- `flint/gotchi/logo.py` — standalone, testable, no PIL mocking needed
- `flint/ui/screens/bootstrap_screen.py` — `_render_splash` override, `mascot=None`
- All tests green, lint clean
- Animated logo visible in `make run` emulator splash (visual verify only — don't use `make run` to debug; use `python3` snippet if something breaks)
