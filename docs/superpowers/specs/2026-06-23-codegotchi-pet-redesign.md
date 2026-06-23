# Spec: CodeGotchi Hacker Spirit Pet Redesign

**Date:** 2026-06-23  
**File:** `flint/gotchi/pet.py`  
**Status:** Approved

## Goal

Replace the current blocky rectangle-based pet with a sophisticated "Hacker Spirit" ghost character. The new design uses PIL's `ellipse`, `arc`, `pieslice`, and `rounded_rectangle` primitives to produce a rounder, more expressive creature across all 4 tiers and 5 animation states.

## Character Design per Tier

The pet occupies ~60×120 logical pixels centered at `cx=56` on the 320×170 display.

### Tier 0 — Egg (dormant, indigo)

Shape: egg ellipse (~18×22px half-axes) with a glowing crack and a faint inner eye.

- **Body:** `ellipse [cx-18, cy-22, cx+18, cy+22]`, filled with deep indigo
- **Crack:** polyline (3–4 segments, irregular path) drawn in accent blue, suggesting shell fracture
- **Inner eye:** 2 small concentric circles peeking through the crack, very dim
- **Animation (idle):** body pulses ±1px (slow sin/32); crack glow blinks slowly (sin/24)
- **Animation (happy):** pulse amplitude +2px, crack glow brighter

### Tier 1 — Chick (nascent ghost, medium blue)

Shape: small ghost — round head + 2-wave tail, single eye-lens.

- **Head:** `ellipse` ~radius 13px
- **Body extension:** `rectangle` beneath head, same fill, ~26×10px
- **Tail:** polyline of 6–8 `line` segments forming a 2-wave S-shape below the body (PIL `arc` draws circular arcs — use `line` with computed points for a custom wave)
- **Eye-lens:** 3 concentric `ellipse` (outer dark rim r=7, mid blue r=4, bright core r=2) + highlight dot (r=1)
- **Animation (idle):** vertical float ±3px (sin/16); eye blinks (core dims for 1 frame every 28 frames)
- **Animation (thinking):** highlight dot shifts ±3px horizontally (scan motion, sin/12)
- **Animation (working):** eye pulses bright/dim at sin/4 speed
- **Animation (happy):** float amplitude +2px, eye max brightness
- **Animation (approval):** eye and body outline flash red; all other animation frozen (use frame%6)

### Tier 2 — Claude (full ghost, electric blue/cyan)

Tier 1 fully grown, with arms and a more detailed eye.

- **Head:** `ellipse` radius ~17px
- **Body:** `rectangle` 34×18px beneath head
- **Tail:** 3-wave tail using `line` polyline with more points (deeper, more fluid than Tier 1)
- **Eye-lens:** 4 concentric filled `ellipse` (r=11 `eye_dark`, r=8 `eye_mid`, r=5 `accent`, r=2.5 `eye_core`) + highlight dot (r=1.2, near-white) + 1 unfilled ring outline `ellipse` at r=10 (stroke only, opacity ~50%); eye center is at `(cx, head_top + head_radius)` — the vertical middle of the head ellipse
- **Ghost arms:** 2 side `ellipse` (rx=6, ry=4) at left/right of body, float up/down independently (sin/20 offset by 0.6 rad)
- **Animation:** same state rules as Tier 1, arms drift

### Tier 3 — Legend (specter, gold/amber)

Tier 2 enlarged, with second eye, aura ring, and orbiting particles.

- **Scale:** all dimensions +20% vs Tier 2
- **Primary eye-lens:** 5 concentric ellipses; core = bright gold
- **Second eye:** smaller eye-lens (r=5/3/1.5) offset at (+14px, -14px) relative to main eye center
- **Aura ring:** `arc` (full circle, 360°) at r=body_radius+10, opacity ~35%, pulses via sin/24
- **Particles:** 3–4 small `ellipse` (r=1.5–2) orbiting at varying angles derived from frame; angle_i = frame/32 * 2π + i * π/2
- **Animation (happy):** particles orbit faster (frame/16), aura pulses more intensely
- **Animation (approval):** second eye also flashes red

## Color Palettes

```python
_COLORS = [
    # Tier 0 — Egg (indigo)
    {"body": (26, 30, 56),   "eye_core": (64, 96, 192),   "eye_mid": (30, 50, 120),
     "eye_dark": (10, 12, 30), "accent": (48, 80, 160),   "trace": (18, 22, 44)},

    # Tier 1 — Chick (medium blue)
    {"body": (30, 42, 69),   "eye_core": (64, 128, 208),  "eye_mid": (26, 58, 128),
     "eye_dark": (10, 16, 32), "accent": (80, 144, 220),  "trace": (20, 30, 52)},

    # Tier 2 — Claude (electric blue/cyan)
    {"body": (30, 48, 80),   "eye_core": (64, 176, 255),  "eye_mid": (16, 80, 160),
     "eye_dark": (8, 14, 26),  "accent": (48, 160, 220),  "trace": (18, 34, 60)},

    # Tier 3 — Legend (gold/amber)
    {"body": (42, 32, 16),   "eye_core": (224, 128, 0),   "eye_mid": (128, 64, 0),
     "eye_dark": (16, 10, 2),  "accent": (192, 112, 0),   "trace": (30, 22, 8)},
]
```

Alert colors: `_RED_ALERT = (220, 40, 40)`, `_RED_DIM = (60, 10, 10)` (same as now).

## State Behavior Summary

| State | Eye | Body | Tail | Arms | Special |
|---|---|---|---|---|---|
| `idle` | dim glow, slow blink | float ±3px sin/16 | slow wave | slow drift | — |
| `happy` | max brightness | float ±5px, pulse +2 | fast wave | fast drift | particles orbit (T3) |
| `thinking` | highlight scans (sin/12) | normal float | normal | normal | glitch lines flash on body |
| `working` | rapid bright/dim (sin/4) | normal float | fast whip | active | — |
| `approval` | red flash (frame%6) | frozen | frozen | frozen | body outline red |

## Architecture

### Drawing order (back to front)

Within `_parts_for`, parts are drawn in list order. The list order must be:
1. `draw_aura` (T3) — outermost, behind everything
2. `draw_ghost_tail` — behind body
3. `draw_ghost_body` — main form
4. `draw_ghost_arms` (T2–3) — on sides of body
5. `draw_eye_lens` — on top of body
6. `draw_particles` (T3) — floating in front

For Tier 0 (`draw_egg`): single function, no ordering concern.

### New function set (all in `flint/gotchi/pet.py`)

```python
def draw_egg(draw, cx, cy, frame, state, tier=0)
def draw_ghost_body(draw, cx, cy, frame, state, tier=0)
def draw_eye_lens(draw, cx, cy, frame, state, tier=0)
def draw_ghost_tail(draw, cx, cy, frame, state, tier=0)
def draw_ghost_arms(draw, cx, cy, frame, state, tier=0)   # tier 2-3 only
def draw_aura(draw, cx, cy, frame, state, tier=0)          # tier 3 only
def draw_particles(draw, cx, cy, frame, state, tier=0)     # tier 3 + happy
```

### Updated `_parts_for(tier)`

```python
def _parts_for(tier):
    t = min(tier, 3)
    if t == 0:
        base = [draw_egg]
    elif t == 1:
        base = [draw_ghost_tail, draw_ghost_body, draw_eye_lens]
    elif t == 2:
        base = [draw_ghost_tail, draw_ghost_body, draw_ghost_arms, draw_eye_lens]
    else:  # t == 3
        base = [draw_aura, draw_ghost_tail, draw_ghost_body, draw_ghost_arms, draw_eye_lens, draw_particles]
    return [_make_part(fn, t) for fn in base]
```

`_make_part` and `render_pet` remain unchanged.

### Constraints

- All drawing uses `ScaledDraw` methods only — no raw PIL ops on `img`
- `draw` parameter is `ScaledDraw` (has `.ellipse`, `.arc`, `.pieslice`, `.rectangle`, `.rounded_rectangle`, `.line`)
- No new imports beyond `math` (already imported)
- No threads — all animation is deterministic from `frame` (0–63 loop)
- Logical pixel space: 320×170; pet centered at `cx=56`, `cy≈85`
- `_pulse()` helper can be repurposed or removed; new helpers `_float_dy()` and `_eye_brightness()` replace it

## Out of Scope

- No changes to `codegotchi.py`, `runtime.py`, or any other file
- No new tests beyond updating/adding to the existing pet test file (if any)
- No changes to tier XP thresholds or state machine logic
