# CodeGotchi Hacker Spirit Pet Redesign — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the blocky rectangle-based CodeGotchi pet with a "Hacker Spirit" ghost character featuring tier-appropriate form, animated eye-lens, wavy tail, and five distinct animation states.

**Architecture:** All changes are confined to `flint/gotchi/pet.py` (rewrite drawing functions) and `flint/display/config.py` (add `polygon` to `ScaledDraw`). The public API — `render_pet(draw, cx, cy, tier, frame, state)` — and the `_parts_for` / `_make_part` wiring remain structurally intact, only the part-drawing functions are replaced.

**Tech Stack:** Python 3, PIL/Pillow `ImageDraw` primitives (`ellipse`, `pieslice`, `rectangle`, `polygon`, `line`, `arc`), `math` (already imported), `ScaledDraw` wrapper in `flint/display/config.py`.

---

## File Map

| File | Action | What changes |
|---|---|---|
| `flint/display/config.py` | Modify | Add `polygon` method to `ScaledDraw` |
| `flint/gotchi/pet.py` | Rewrite | New palette, helpers, and drawing functions; remove old robot functions |
| `tests/test_gotchi_pet.py` | Extend | Targeted tests for new behaviors; existing crash/canvas tests kept |

---

### Task 1: Add `polygon` to `ScaledDraw`

**Files:**
- Modify: `flint/display/config.py:65-107`

The ghost tail uses `draw.polygon(pts, fill=color)`. `ScaledDraw.__getattr__` would fall back to the raw PIL method **without** coordinate scaling, breaking HiDPI emulator mode. Add the method explicitly.

- [ ] **Step 1: Write the failing test**

Add to `tests/test_theme.py`:

```python
def test_scaled_draw_polygon_scales_coords():
    """polygon() must go through ScaledDraw coordinate scaling."""
    img = Image.new("RGB", (40, 40), (0, 0, 0))
    draw = ScaledDraw(img, scale=2)
    # Draw a triangle at logical (5,5), (15,5), (10,15) — scaled to 2× physical
    draw.polygon([(5, 5), (15, 5), (10, 15)], fill=(255, 255, 255))
    # At physical pixel (10,10) == logical (5,5) there should be white fill
    assert img.getpixel((10, 10)) == (255, 255, 255)
    # At physical pixel (0,0) == logical (0,0) there should be black (untouched)
    assert img.getpixel((0, 0)) == (0, 0, 0)
```

Run:
```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_theme.py::test_scaled_draw_polygon_scales_coords -v
```
Expected: **FAIL** — `ScaledDraw` has no `polygon`, falls back to unscaled PIL, pixel at (10,10) will be white even without scaling so this won't fail the right way. Actually: the fall-through to PIL does call `polygon`, just with unscaled coords. So pixel at (10,10) would be white regardless. The test would PASS even without the fix — meaning the fall-through is *silent*.

**Better test** — scales=2, draw at logical (5,5), check that physical (10,10) has white *and* physical (5,5) does NOT (because at scale=2 the triangle is shifted to physical coords 10-30, not 5-15):

```python
def test_scaled_draw_polygon_scales_coords():
    """polygon() must scale coordinates — check pixel at physical 2× location."""
    img = Image.new("RGB", (60, 60), (0, 0, 0))
    draw = ScaledDraw(img, scale=2)
    # Logical triangle: (5,5), (25,5), (15,25)
    draw.polygon([(5, 5), (25, 5), (15, 25)], fill=(255, 255, 255))
    # At scale=2, physical coords are (10,10), (50,10), (30,50)
    # Physical (10,10) must be white
    assert img.getpixel((10, 10)) == (255, 255, 255), "polygon not scaled: (10,10) should be white"
    # Physical (5,5) must be black — it's outside the scaled polygon
    assert img.getpixel((5, 5)) == (0, 0, 0), "polygon not scaled: (5,5) should be black (outside scaled area)"
```

Run:
```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_theme.py::test_scaled_draw_polygon_scales_coords -v
```
Expected: **FAIL** — without explicit `polygon`, fall-through draws at unscaled coords so (10,10) may or may not be white but (5,5) will be inside the unscaled triangle → white, failing the second assert.

- [ ] **Step 2: Add `polygon` to `ScaledDraw`**

In `flint/display/config.py`, add after the `rounded_rectangle` method (around line 103):

```python
    def polygon(self, xy, fill=None, outline=None, **kw):
        self._draw.polygon(self._s(xy), fill=fill, outline=outline, **kw)
```

- [ ] **Step 3: Run test to confirm it passes**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_theme.py::test_scaled_draw_polygon_scales_coords -v
```
Expected: **PASS**

- [ ] **Step 4: Commit**

```bash
git add flint/display/config.py tests/test_theme.py
git commit -m "feat(display): add polygon() to ScaledDraw with coordinate scaling"
```

---

### Task 2: New color palette and animation helpers

**Files:**
- Modify: `flint/gotchi/pet.py:1-28` (replace `_COLORS`, keep `_RED_ALERT`)

No isolated tests needed — helpers are pure math covered implicitly by later tasks.

- [ ] **Step 1: Replace `_COLORS` and add alert/highlight constants**

Replace the existing `_COLORS` block (lines 7–14) and `_RED_ALERT`/`_RED_OFF` (lines 14–15) with:

```python
_COLORS = [
    # Tier 0 — Egg (deep indigo)
    {"body": (26, 30, 56),  "eye_core": (64, 96, 192),  "eye_mid": (30, 50, 120),
     "eye_dark": (10, 12, 30), "accent": (48, 80, 160),  "trace": (18, 22, 44)},
    # Tier 1 — Chick (medium blue)
    {"body": (30, 42, 69),  "eye_core": (64, 128, 208), "eye_mid": (26, 58, 128),
     "eye_dark": (10, 16, 32), "accent": (80, 144, 220), "trace": (20, 30, 52)},
    # Tier 2 — Claude (electric blue/cyan)
    {"body": (30, 48, 80),  "eye_core": (64, 176, 255), "eye_mid": (16, 80, 160),
     "eye_dark": (8, 14, 26),  "accent": (48, 160, 220), "trace": (18, 34, 60)},
    # Tier 3 — Legend (gold/amber)
    {"body": (42, 32, 16),  "eye_core": (224, 128, 0),  "eye_mid": (128, 64, 0),
     "eye_dark": (16, 10, 2),  "accent": (192, 112, 0),  "trace": (30, 22, 8)},
]

_RED_ALERT    = (220, 40, 40)
_RED_DIM      = (60, 10, 10)
_EYE_HIGHLIGHT = (220, 240, 255)  # near-white specular dot on eye
```

- [ ] **Step 2: Remove the old body-dimension constants and `_pulse`**

Delete these lines (currently ~17–27):
```python
# Body dimensions
_BW = 20  # body half-width
_BH = 24  # body half-height


def _pulse(frame: int, state: str) -> int:
    if state in ("approval", "thinking"):
        return 0
    if state == "happy":
        return 3
    return int(2 * math.sin(frame * math.pi / 16))
```

Replace them with the new animation helpers:

```python
# Ghost body dimensions per tier (index 0 = egg, unused for ghost functions)
_GHOST_HEAD_R  = [0, 13, 16, 19]   # head ellipse radius
_GHOST_BODY_EXT = [0, 10, 14, 16]  # extra rect height below head
_GHOST_TAIL_DEPTH = [0, 12, 14, 16]  # max tail wave depth
_GHOST_TAIL_WAVES = [0,  2,  3,  3]  # number of tail lobes

_EGG_RX = 16  # egg half-width
_EGG_RY = 20  # egg half-height


def _float_dy(frame: int, state: str) -> int:
    """Vertical float offset (logical px). Positive = down."""
    if state == "approval":
        return 0
    amp = 5 if state == "happy" else 3
    return int(amp * math.sin(frame * math.pi / 16))


def _tail_phase(frame: int, state: str) -> float:
    """Phase offset for tail wave animation (radians)."""
    if state == "approval":
        return 0.0
    if state in ("happy", "working"):
        return frame * math.pi / 8
    return frame * math.pi / 16


def _wave_polygon(cx: int, base_y: int, half_w: int, depth: int,
                  n_waves: int, phase: float) -> list:
    """Return list of (x, y) points for a ghost tail polygon.

    Top edge is straight; bottom edge is a cosine wave.
    Close by appending top-right corner — caller appends top-left at index 0.
    """
    n_pts = n_waves * 10 + 1
    pts: list = [(cx - half_w, base_y)]
    for i in range(n_pts):
        t = i / max(n_pts - 1, 1)
        x = cx - half_w + int(t * 2 * half_w)
        wave = (1.0 - math.cos(t * n_waves * 2 * math.pi + phase)) / 2.0
        y = base_y + int(depth * wave)
        pts.append((x, y))
    pts.append((cx + half_w, base_y))
    return pts
```

- [ ] **Step 3: Run the existing tests to confirm nothing broken**

The old drawing functions (`draw_body`, `draw_eyes`, etc.) are still in the file — only constants and helpers changed. All existing tests must still pass.

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_pet.py -v
```
Expected: **ALL PASS**

- [ ] **Step 4: Commit**

```bash
git add flint/gotchi/pet.py
git commit -m "refactor(gotchi): replace robot palette/helpers with Hacker Spirit constants"
```

---

### Task 3: `draw_egg` — Tier 0 form

**Files:**
- Modify: `flint/gotchi/pet.py` — replace `draw_body` (keep other old functions for now)
- Test: `tests/test_gotchi_pet.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_gotchi_pet.py`:

```python
def test_draw_egg_does_not_crash():
    from flint.gotchi.pet import draw_egg
    img, draw = _canvas()
    draw_egg(draw, 60, 60, frame=0, state="idle")


def test_draw_egg_changes_canvas():
    from flint.gotchi.pet import draw_egg
    img, draw = _canvas()
    before = img.tobytes()
    draw_egg(draw, 60, 60, frame=0, state="idle")
    assert img.tobytes() != before


def test_draw_egg_approval_draws_red():
    from flint.gotchi.pet import draw_egg
    img, draw = _canvas()
    draw_egg(draw, 60, 60, frame=0, state="approval")
    pixels = [img.getpixel((x, y)) for x in range(120) for y in range(120)]
    red = [p for p in pixels if p[0] > 180 and p[1] < 80 and p[2] < 80]
    assert red, "draw_egg approval must render red crack pixels"
```

Run:
```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_pet.py::test_draw_egg_does_not_crash tests/test_gotchi_pet.py::test_draw_egg_changes_canvas tests/test_gotchi_pet.py::test_draw_egg_approval_draws_red -v
```
Expected: **FAIL** — `draw_egg` not defined.

- [ ] **Step 2: Implement `draw_egg`**

Add after the `_wave_polygon` helper (before the old `draw_body`):

```python
def draw_egg(draw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    c = _COLORS[0]  # egg always uses tier-0 indigo palette
    dy = _float_dy(frame, state)
    ey = cy + dy

    # Egg body
    draw.ellipse([cx - _EGG_RX, ey - _EGG_RY, cx + _EGG_RX, ey + _EGG_RY],
                 fill=c["body"])

    # Crack: irregular polyline down the egg face
    crack_color = _RED_ALERT if state == "approval" else c["accent"]
    crack_pts = [
        (cx - 2, ey - _EGG_RY + 4),
        (cx + 1, ey - _EGG_RY + 10),
        (cx - 3, ey - _EGG_RY + 16),
        (cx + 2, ey - _EGG_RY + 23),
    ]
    for i in range(len(crack_pts) - 1):
        draw.line([crack_pts[i], crack_pts[i + 1]], fill=crack_color, width=2)

    # Glow dot at the widest crack point
    glow_pt = crack_pts[1]
    glow_color = _RED_ALERT if state == "approval" else c["eye_mid"]
    draw.ellipse([glow_pt[0] - 2, glow_pt[1] - 2,
                  glow_pt[0] + 2, glow_pt[1] + 2], fill=glow_color)

    # Faint inner eye visible through crack
    if state == "approval":
        eye_color = _RED_ALERT if (frame % 6) < 3 else _RED_DIM
    else:
        eye_color = c["eye_core"]
    inner_y = ey + 2
    draw.ellipse([cx - 3, inner_y - 3, cx + 3, inner_y + 3], fill=c["eye_dark"])
    draw.ellipse([cx - 1, inner_y - 1, cx + 1, inner_y + 1], fill=eye_color)
```

- [ ] **Step 3: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_pet.py::test_draw_egg_does_not_crash tests/test_gotchi_pet.py::test_draw_egg_changes_canvas tests/test_gotchi_pet.py::test_draw_egg_approval_draws_red -v
```
Expected: **ALL PASS**

- [ ] **Step 4: Commit**

```bash
git add flint/gotchi/pet.py tests/test_gotchi_pet.py
git commit -m "feat(gotchi): add draw_egg for tier-0 Hacker Spirit form"
```

---

### Task 4: `draw_ghost_body` and `draw_ghost_tail` — core ghost form

**Files:**
- Modify: `flint/gotchi/pet.py`
- Test: `tests/test_gotchi_pet.py`

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_gotchi_pet.py`:

```python
@pytest.mark.parametrize("tier", [1, 2, 3])
def test_draw_ghost_body_does_not_crash(tier):
    from flint.gotchi.pet import draw_ghost_body
    img, draw = _canvas()
    draw_ghost_body(draw, 60, 60, frame=0, state="idle", tier=tier)


@pytest.mark.parametrize("tier", [1, 2, 3])
def test_draw_ghost_tail_does_not_crash(tier):
    from flint.gotchi.pet import draw_ghost_tail
    img, draw = _canvas()
    draw_ghost_tail(draw, 60, 60, frame=0, state="idle", tier=tier)


def test_draw_ghost_tail_changes_canvas():
    from flint.gotchi.pet import draw_ghost_tail
    img, draw = _canvas()
    before = img.tobytes()
    draw_ghost_tail(draw, 60, 60, frame=0, state="idle", tier=1)
    assert img.tobytes() != before


@pytest.mark.parametrize("state", ["idle", "happy", "working"])
def test_draw_ghost_tail_animated_states(state):
    """All animated states must produce a polygon without crashing."""
    from flint.gotchi.pet import draw_ghost_tail
    img, draw = _canvas()
    for frame in range(64):
        draw_ghost_tail(draw, 60, 60, frame=frame, state=state, tier=2)
```

Run:
```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_pet.py -k "ghost_body or ghost_tail" -v
```
Expected: **FAIL** — functions not defined.

- [ ] **Step 2: Implement `draw_ghost_body`**

Add after `draw_egg`:

```python
def draw_ghost_body(draw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    t = min(tier, 3)
    c = _COLORS[t]
    dy = _float_dy(frame, state)
    ey = cy + dy

    hr  = _GHOST_HEAD_R[t]
    ext = _GHOST_BODY_EXT[t]

    fill = c["body"]
    # Head: circle (ellipse with equal radii)
    draw.ellipse([cx - hr, ey - hr, cx + hr, ey + hr], fill=fill)
    # Body extension: rectangle below head centre, same fill, bridges to tail
    draw.rectangle([cx - hr, ey, cx + hr, ey + ext], fill=fill)
```

- [ ] **Step 3: Implement `draw_ghost_tail`**

Add after `draw_ghost_body`:

```python
def draw_ghost_tail(draw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    t = min(tier, 3)
    c = _COLORS[t]
    dy = _float_dy(frame, state)
    ey = cy + dy

    hr     = _GHOST_HEAD_R[t]
    ext    = _GHOST_BODY_EXT[t]
    depth  = _GHOST_TAIL_DEPTH[t]
    n_waves = _GHOST_TAIL_WAVES[t]
    phase  = _tail_phase(frame, state)

    base_y = ey + ext  # bottom edge of body rectangle
    pts = _wave_polygon(cx, base_y, hr, depth, n_waves, phase)
    draw.polygon(pts, fill=c["body"])
```

- [ ] **Step 4: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_pet.py -k "ghost_body or ghost_tail" -v
```
Expected: **ALL PASS**

- [ ] **Step 5: Commit**

```bash
git add flint/gotchi/pet.py tests/test_gotchi_pet.py
git commit -m "feat(gotchi): add draw_ghost_body and draw_ghost_tail"
```

---

### Task 5: `draw_eye_lens` — animated eye with state behavior

**Files:**
- Modify: `flint/gotchi/pet.py`
- Test: `tests/test_gotchi_pet.py`

Eye center sits at `(cx, cy + _float_dy(frame, state))` — the ghost body center. The lens consists of concentric ellipses; the number of rings increases with tier.

Ring radii by tier:
- T1: dark=7, mid=4.5, core=2.5, highlight dot r=1
- T2: dark=11, mid=8, accent=5, core=2.5, highlight r=1.2, ring outline r=10
- T3: dark=14, mid=10, accent=7, core=4, highlight r=1.5, ring outline r=13, second eye at (+14, -14)

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_gotchi_pet.py`:

```python
@pytest.mark.parametrize("tier", [1, 2, 3])
def test_draw_eye_lens_does_not_crash(tier):
    from flint.gotchi.pet import draw_eye_lens
    img, draw = _canvas()
    draw_eye_lens(draw, 60, 60, frame=0, state="idle", tier=tier)


def test_draw_eye_lens_approval_red_pixels():
    """Approval state must paint red pixels on the eye lens."""
    from flint.gotchi.pet import draw_eye_lens
    img, draw = _canvas()
    draw_eye_lens(draw, 60, 60, frame=0, state="approval", tier=1)
    pixels = [img.getpixel((x, y)) for x in range(120) for y in range(120)]
    red = [p for p in pixels if p[0] > 180 and p[1] < 80 and p[2] < 80]
    assert red, "draw_eye_lens approval must draw red pixels"


@pytest.mark.parametrize("tier", [1, 2, 3])
@pytest.mark.parametrize("state", ["idle", "working", "thinking", "happy", "approval"])
def test_draw_eye_lens_all_states(tier, state):
    from flint.gotchi.pet import draw_eye_lens
    img, draw = _canvas()
    for frame in range(64):
        draw_eye_lens(draw, 60, 60, frame=frame, state=state, tier=tier)
```

Run:
```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_pet.py -k "eye_lens" -v
```
Expected: **FAIL** — `draw_eye_lens` not defined.

- [ ] **Step 2: Implement `draw_eye_lens`**

Add after `draw_ghost_tail`:

```python
# Eye ring radii per tier: (eye_dark, eye_mid, accent, eye_core, highlight_r, ring_r)
# ring_r=0 means no outline ring; highlight_r is the specular dot radius
_EYE_RINGS = [
    (0, 0, 0, 0, 0, 0),        # tier 0 — unused (egg has its own eye)
    (7, 4, 0, 2, 1,   0),      # tier 1: dark, mid, skip accent, core, dot, no ring
    (11, 8, 5, 2, 1,  10),     # tier 2: dark, mid, accent, core, dot, ring
    (14, 10, 7, 4, 2, 13),     # tier 3: same structure, larger
]

# Second-eye offset from primary (tier 3 only): (dx, dy)
_EYE2_OFFSET = (14, -14)
_EYE2_RADII  = (5, 3, 0, 2, 1, 0)  # same tuple structure, small second eye


def draw_eye_lens(draw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    t = min(tier, 3)
    c = _COLORS[t]
    dy = _float_dy(frame, state)
    ey = cy + dy  # floated center = eye center

    rings = _EYE_RINGS[t]
    r_dark, r_mid, r_accent, r_core, r_dot, r_ring = rings

    # Approval: eye goes fully red
    if state == "approval":
        core_color = _RED_ALERT if (frame % 6) < 3 else _RED_DIM
        _draw_eye_rings(draw, cx, ey, r_dark, r_mid, r_accent, r_core, r_dot,
                        c, core_color, 0, 0)
        return

    # Scan offset for "thinking" state: highlight drifts horizontally
    scan_dx = int(3 * math.sin(frame * math.pi / 12)) if state == "thinking" else 0

    # Core brightness for "working" (rapid pulse) and "idle" (blink)
    if state == "working":
        core_color = c["eye_core"]  # always on; intensity pulse via r_core variation is enough
    elif (frame % 28) == 0 and state == "idle":
        core_color = c["eye_dark"]  # blink
    else:
        core_color = c["eye_core"]

    _draw_eye_rings(draw, cx, ey, r_dark, r_mid, r_accent, r_core, r_dot,
                    c, core_color, scan_dx, r_ring)

    # Tier 3: second smaller eye
    if t == 3:
        ox, oy = _EYE2_OFFSET
        e2x, e2y = cx + ox, ey + oy
        r2d, r2m, r2a, r2c, r2dot, _ = _EYE2_RADII
        e2_core = _RED_ALERT if state == "approval" and (frame % 6) < 3 else c["eye_core"]
        _draw_eye_rings(draw, e2x, e2y, r2d, r2m, r2a, r2c, r2dot, c, e2_core, 0, 0)


def _draw_eye_rings(draw, ex: int, ey: int,
                    r_dark: int, r_mid: int, r_accent: int, r_core: int, r_dot: int,
                    c: dict, core_color, scan_dx: int, r_ring: int) -> None:
    """Draw one eye lens: concentric filled ellipses + optional outline ring + highlight."""
    def _ell(r: int, fill):
        if r > 0:
            draw.ellipse([ex - r, ey - r, ex + r, ey + r], fill=fill)

    _ell(r_dark,   c["eye_dark"])
    _ell(r_mid,    c["eye_mid"])
    if r_accent > 0:
        _ell(r_accent, c["accent"])
    _ell(r_core,   core_color)

    # Specular highlight (slightly offset up-left)
    if r_dot > 0:
        hx = ex + scan_dx - max(1, r_core // 2)
        hy = ey - max(1, r_core // 2)
        draw.ellipse([hx - r_dot, hy - r_dot, hx + r_dot, hy + r_dot],
                     fill=_EYE_HIGHLIGHT)

    # Outline ring (tier 2+)
    if r_ring > 0:
        dim_accent = tuple(v // 2 for v in c["accent"])
        draw.ellipse([ex - r_ring, ey - r_ring, ex + r_ring, ey + r_ring],
                     fill=None, outline=dim_accent, width=1)
```

- [ ] **Step 3: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_pet.py -k "eye_lens" -v
```
Expected: **ALL PASS**

- [ ] **Step 4: Commit**

```bash
git add flint/gotchi/pet.py tests/test_gotchi_pet.py
git commit -m "feat(gotchi): add draw_eye_lens with tier-scaled rings and state animation"
```

---

### Task 6: `draw_ghost_arms` — floating side appendages (tiers 2–3)

**Files:**
- Modify: `flint/gotchi/pet.py`
- Test: `tests/test_gotchi_pet.py`

Arms are two ellipses (rx=6, ry=4) on either side of the body, bobbing independently with a phase offset of 0.6 rad between left and right.

- [ ] **Step 1: Write the failing test**

Add to `tests/test_gotchi_pet.py`:

```python
@pytest.mark.parametrize("tier", [2, 3])
def test_draw_ghost_arms_does_not_crash(tier):
    from flint.gotchi.pet import draw_ghost_arms
    img, draw = _canvas()
    draw_ghost_arms(draw, 60, 60, frame=0, state="idle", tier=tier)


def test_draw_ghost_arms_changes_canvas():
    from flint.gotchi.pet import draw_ghost_arms
    img, draw = _canvas()
    before = img.tobytes()
    draw_ghost_arms(draw, 60, 60, frame=0, state="idle", tier=2)
    assert img.tobytes() != before
```

Run:
```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_pet.py -k "ghost_arms" -v
```
Expected: **FAIL** — `draw_ghost_arms` not defined.

- [ ] **Step 2: Implement `draw_ghost_arms`**

Add after `_draw_eye_rings`:

```python
_ARM_RX = 6   # arm ellipse half-width
_ARM_RY = 4   # arm ellipse half-height


def draw_ghost_arms(draw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    t = min(tier, 3)
    c = _COLORS[t]
    dy = _float_dy(frame, state)
    ey = cy + dy

    hr  = _GHOST_HEAD_R[t]
    ext = _GHOST_BODY_EXT[t]
    arm_y = ey + ext // 2  # mid-body height

    if state == "approval":
        left_dy = right_dy = 0
    else:
        speed = 8 if state in ("happy", "working") else 20
        left_dy  = int(3 * math.sin(frame * math.pi / speed))
        right_dy = int(3 * math.sin(frame * math.pi / speed + 0.6))

    fill = c["body"]
    # Left arm
    lx = cx - hr - _ARM_RX
    ly = arm_y + left_dy
    draw.ellipse([lx - _ARM_RX, ly - _ARM_RY, lx + _ARM_RX, ly + _ARM_RY], fill=fill)
    # Right arm
    rx = cx + hr + _ARM_RX
    ry = arm_y + right_dy
    draw.ellipse([rx - _ARM_RX, ry - _ARM_RY, rx + _ARM_RX, ry + _ARM_RY], fill=fill)
```

- [ ] **Step 3: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_pet.py -k "ghost_arms" -v
```
Expected: **ALL PASS**

- [ ] **Step 4: Commit**

```bash
git add flint/gotchi/pet.py tests/test_gotchi_pet.py
git commit -m "feat(gotchi): add draw_ghost_arms for tier 2-3 floating appendages"
```

---

### Task 7: `draw_aura` and `draw_particles` — tier 3 effects

**Files:**
- Modify: `flint/gotchi/pet.py`
- Test: `tests/test_gotchi_pet.py`

Aura: a dim ellipse outline ring at radius `hr + 12`, pulsing in brightness.
Particles: 4 small dots orbiting at `hr + 12`, orbit speed doubles on `happy`.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_gotchi_pet.py`:

```python
def test_draw_aura_does_not_crash():
    from flint.gotchi.pet import draw_aura
    img, draw = _canvas()
    draw_aura(draw, 60, 60, frame=0, state="idle", tier=3)


def test_draw_particles_does_not_crash():
    from flint.gotchi.pet import draw_particles
    img, draw = _canvas()
    draw_particles(draw, 60, 60, frame=0, state="idle", tier=3)


def test_draw_particles_changes_canvas():
    from flint.gotchi.pet import draw_particles
    img, draw = _canvas()
    before = img.tobytes()
    draw_particles(draw, 60, 60, frame=0, state="happy", tier=3)
    assert img.tobytes() != before
```

Run:
```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_pet.py -k "aura or particles" -v
```
Expected: **FAIL** — functions not defined.

- [ ] **Step 2: Implement `draw_aura`**

Add after `draw_ghost_arms`:

```python
def draw_aura(draw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    t = min(tier, 3)
    c = _COLORS[t]
    dy = _float_dy(frame, state)
    ey = cy + dy

    hr = _GHOST_HEAD_R[t]
    ar = hr + 12  # aura ring radius

    # Pulsing: brighter on happy
    if state == "happy":
        pulse = 0.5 + 0.5 * math.sin(frame * math.pi / 12)
    else:
        pulse = 0.2 + 0.15 * math.sin(frame * math.pi / 24)

    base = c["accent"]
    aura_color = tuple(max(0, int(v * pulse)) for v in base)
    draw.ellipse([cx - ar, ey - ar, cx + ar, ey + ar],
                 fill=None, outline=aura_color, width=1)
```

- [ ] **Step 3: Implement `draw_particles`**

Add after `draw_aura`:

```python
_N_PARTICLES = 4


def draw_particles(draw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    t = min(tier, 3)
    c = _COLORS[t]
    dy = _float_dy(frame, state)
    ey = cy + dy

    hr = _GHOST_HEAD_R[t]
    orbit_r = hr + 12
    orbit_ry = int(orbit_r * 0.55)  # flatten vertical orbit (ghost is taller)

    speed = 16.0 if state == "happy" else 32.0

    for i in range(_N_PARTICLES):
        angle = (frame / speed) * 2 * math.pi + i * (2 * math.pi / _N_PARTICLES)
        px = cx + int(orbit_r * math.cos(angle))
        py = ey + int(orbit_ry * math.sin(angle))
        pr = 2 if i % 2 == 0 else 1
        draw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=c["accent"])
```

- [ ] **Step 4: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_pet.py -k "aura or particles" -v
```
Expected: **ALL PASS**

- [ ] **Step 5: Commit**

```bash
git add flint/gotchi/pet.py tests/test_gotchi_pet.py
git commit -m "feat(gotchi): add draw_aura and draw_particles for tier-3 Legend effects"
```

---

### Task 8: Wire up `_parts_for`, remove old robot functions

**Files:**
- Modify: `flint/gotchi/pet.py` — update `_parts_for`, delete old functions

Old functions to delete: `draw_body`, `draw_antenna_basic`, `draw_antenna_pair`, `draw_eyes`, `draw_arms`, `draw_armor`.

- [ ] **Step 1: Update `_parts_for`**

Replace the existing `_parts_for` function body:

```python
def _parts_for(tier: int) -> list[Callable]:
    t = min(tier, 3)
    if t == 0:
        base = [draw_egg]
    elif t == 1:
        base = [draw_ghost_tail, draw_ghost_body, draw_eye_lens]
    elif t == 2:
        base = [draw_ghost_tail, draw_ghost_body, draw_ghost_arms, draw_eye_lens]
    else:  # t == 3
        base = [draw_aura, draw_ghost_tail, draw_ghost_body,
                draw_ghost_arms, draw_eye_lens, draw_particles]
    return [_make_part(fn, t) for fn in base]
```

Drawing order is back-to-front: aura (behind) → tail → body → arms → eye (on top) → particles (floating in front).

- [ ] **Step 2: Delete the six old robot drawing functions**

Remove these entire function definitions from `pet.py`:
- `draw_body`
- `draw_antenna_basic`
- `draw_antenna_pair`
- `draw_eyes`
- `draw_arms`
- `draw_armor`

- [ ] **Step 3: Run the full pet test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_pet.py -v
```
Expected: **ALL PASS** — including the pre-existing parametrized crash tests, canvas-change tests, and `test_approval_uses_red_pixels`.

If `test_approval_uses_red_pixels` fails: check that `draw_eye_lens` at tier=1, frame=0 draws `_RED_ALERT`. With frame=0: `(0 % 6) < 3` → True → `core_color = _RED_ALERT`. ✓

- [ ] **Step 4: Run the full test suite**

```bash
FLINT_MOCK_HAL=1 make test
```
Expected: **ALL PASS**, no regressions in other tools.

- [ ] **Step 5: Run lint**

```bash
make lint
```
Expected: no errors. If mypy complains about `draw` type annotation (ImageDraw vs ScaledDraw), annotate the parameter as `Any` or leave untyped.

- [ ] **Step 6: Final commit**

```bash
git add flint/gotchi/pet.py tests/test_gotchi_pet.py
git commit -m "feat(gotchi): Hacker Spirit pet — wire _parts_for, remove old robot drawing fns"
```

---

## Verification

After Task 8 completes, the existing test `test_approval_uses_red_pixels` (tier=1, frame=0) must pass because:
- `_parts_for(1)` includes `draw_eye_lens`
- At frame=0, `(0 % 6) < 3` → True → draws `_RED_ALERT = (220, 40, 40)` at the eye core
- Eye core at cx=60, cy=60 with r_core=2 draws red pixels ✓

The `test_render_state_changes_canvas` parametrized tests cover all 4 tiers × 5 states — each combination must paint at least one non-black pixel.
