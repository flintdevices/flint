# Claudegotchi Animation Redesign

**Date:** 2026-06-18
**Status:** Approved

## Context

The current pet renderer (`flint/gotchi/pet.py`) draws a pulsing ellipse with minimal tier-based additions (eyes, a horn, orbiting particles). There is no concept of visual states — the pet looks the same whether idle, processing a tool call, or waiting for approval.

This spec defines a robotic pet character with hardware-themed evolution and five distinct animation states.

## Goals

- Replace the ellipse-based pet with a recognizable robotic character built from PIL primitives
- Evolve the character progressively across 4 tiers by adding hardware components
- React visually to runtime state (idle, working, thinking, approval, happy)
- Minimal changes to existing interfaces — `render_pet` stays the entry point

## Non-Goals

- Sprite sheets or external image assets
- New HAL or runtime properties
- Changes to tier thresholds, XP, or stats
- Protocol or TCP changes

---

## Architecture

### Part System

Each body part is a standalone function:

```python
def draw_<part>(draw, cx: int, cy: int, frame: int, state: str) -> None
```

A dictionary maps each tier to its active parts:

```python
_TIER_PARTS: dict[int, list[Callable]] = {
    0: [draw_body, draw_antenna_basic],
    1: [draw_body, draw_antenna_basic, draw_eyes],
    2: [draw_body, draw_antenna_pair, draw_eyes, draw_arms],
    3: [draw_body, draw_antenna_pair, draw_eyes, draw_arms, draw_armor],
}
```

`render_pet` iterates the part list for the current tier and calls each function. No `if tier >= X` conditionals are scattered through the renderer.

### Public Interface

```python
def render_pet(draw, cx: int, cy: int, tier: int, frame: int, state: str = "idle") -> None
```

The `state` parameter is new and defaults to `"idle"` for backward compatibility.

---

## Anatomy by Tier

Display area for the pet: approximately 56×56px centered at `(cx, cy)`.

### Tier 0 — Basic Board
- **`draw_body`**: rounded rectangle (~20×24px) with thin horizontal lines suggesting PCB traces. In idle, pulses ±2px (32-frame cycle).
- **`draw_antenna_basic`**: single straight antenna from the top with a small ball at the tip. Oscillates ±3° in idle.

### Tier 1 — + LED Eyes
- **`draw_eyes`**: two small rectangles (~4×3px) with LED color. Blink behavior varies by state (see States section).

### Tier 2 — + Arms and Dual Antennae
- **`draw_antenna_pair`**: replaces `draw_antenna_basic`. Two asymmetric antennae — one straight, one curved. The curved one oscillates more.
- **`draw_arms`**: two short arms extending from the body sides. Animated in `working` and `thinking` states.

### Tier 3 — + Armor Plating
- **`draw_armor`**: thin side plates on the body edges. Emits orbiting energy particles in `happy`. Pulses red in `approval`.

---

## Animation States

### State Resolution

State is resolved in `ClaudegotchiTool._resolve_state(rt)` and passed to `render_pet`. Priority order (first match wins):

| Condition | State |
|---|---|
| `rt.approval_pending == True` | `"approval"` |
| `rt.last_tool != _last_tool_seen` (new tool call detected) | `"working"` |
| Connected, `last_tool` unchanged for 3s (`time.monotonic`) | `"thinking"` |
| Tier increased this session (lasts 2s) | `"happy"` |
| Default | `"idle"` |

### Per-State Behavior

**idle**
- Body pulses ±2px, 32-frame cycle
- Antenna oscillates ±3°
- Eyes blink at frame % 28 == 0

**working**
- Eyes blink fast: frame % 4 == 0
- Right arm moves up/down: 8-frame cycle
- Antennae more agitated: ±6°

**thinking**
- Body stops pulsing (static size)
- Left arm raised statically
- Curved antenna does slow loop: 64-frame cycle
- Eyes blink slowly: frame % 40 == 0

**approval**
- Eyes and armor plates alternate red/off: frame % 6
- Antennae spread to maximum angle (alert position)
- No pulse

**happy**
- Body slightly larger than idle peak
- Eyes display "smile" — small curved line below LED rectangles
- Tier 3 only: 4 energy particles orbiting the body

---

## Integration Changes

### `flint/gotchi/pet.py`
- Full rewrite of drawing functions
- New `_TIER_PARTS` dictionary
- `render_pet` signature gains `state: str = "idle"`
- Old `_R`, `_COLORS` constants replaced with tier-appropriate color palettes

### `tools/companion/claudegotchi.py`
- `__init__`: add `_prev_tier: int = 0`, `_happy_until: float = 0.0`, `_last_tool_seen: str = ""`
- `init`: set `_prev_tier = CLAUDEGOTCHI_RUNTIME.tier`
- `deinit`: reset `_prev_tier`, `_happy_until`, `_last_tool_seen`
- Add `_resolve_state(rt) -> str` private method
- Update `render_pet(...)` call to pass resolved state

### Files Not Touched
- `flint/gotchi/runtime.py`
- `flint/gotchi/stats.py`
- `flint/gotchi/protocol.py`
- Any test files (new tests needed for `render_pet` state variants)

---

## Testing

- `tests/test_gotchi_pet.py`: call `render_pet` for each tier × state combination, assert no exception and non-blank image output
- Existing tests must continue to pass (signature is backward compatible)
