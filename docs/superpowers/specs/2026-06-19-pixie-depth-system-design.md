# Pixie Depth System Design

**Date:** 2026-06-19
**Status:** Approved
**Scope:** `pixie/` only — zero changes to `flint/` or `tools/`

## Problem

The pixie UI kit is visually flat: cards, menus, and buttons share the same elevation (all fill `BG_ELEVATED` with a uniform `STONE_700` border). There is no sense of depth, interactivity, or physical surface. The flipctl reference design uses pixel-shadow techniques borrowed from embedded/retro UIs (Win95-era, Flipper Zero) to give elements the feel of physical keys and panels.

Two additional symptoms of the flat problem:
- The soft key bar reads as plain text (`OK Confirm   BACK Cancel`) — no affordance that these are pressable things
- The header is a hard-cut solid fill — no transition into content

## Goals

- Introduce a consistent depth language across all pixie primitives and screens
- Make the soft key bar look like physical buttons
- Make the header dissolve into content via gradient
- Keep all color tokens unchanged — depth is achieved through existing token relationships, not new colors
- Maintain full backward compatibility — no existing tool render signature changes

## Non-Goals

- New colors or color token changes
- Changes to `flint/` or `tools/`
- Animation or alpha compositing beyond what already exists in `primitives.py`

---

## Section 1 — Pixel-Shadow System

A two-level shadow primitive added to `pixie/primitives.py`.

### `_draw_shadow(img, xy, level)`

Private function, not exported. Called by `draw_card`, `draw_button`, `render_key_hints`, and `ListMenuScreen`.

**Level 1 — `shadow_sm` (interactive elements)**

Applied to: focused buttons, selected menu items, soft key bar buttons.

```
┌──────────────┐
│              │█  ← STONE_900 right
│              │█
└──────────────┘█
 ████████████████  ← STONE_900 bottom
                █  ← STONE_900 corner pixel
```

- Right edge +1px: `STONE_900`
- Bottom edge +1px: `STONE_900`
- Corner pixel (x1+1, y1+1): `STONE_900`

**Level 2 — `shadow_md` (containers/panels)**

Applied to: `draw_card`, `StatCard`, `draw_badge` containers.

```
 ─────────────────  ← STONE_600 top (illuminated face)
│                 │█  ← STONE_800 right
│                 │█
 ─────────────────█  ← STONE_800 bottom
                   █  ← STONE_900 corner pixel
```

- Top edge: `STONE_600` (1px) — illuminated top face
- Left edge: `STONE_600` (1px) — illuminated left face
- Right edge +1px: `STONE_800` — shadow
- Bottom edge +1px: `STONE_800` — shadow
- Corner pixel (x1+1, y1+1): `STONE_900`

Replaces the current uniform `STONE_700` border on `draw_card`.

### Token mapping

| Role | Token | Hex approx |
|---|---|---|
| Illuminated face | `STONE_600` | lighter than border |
| Current border (removed) | `STONE_700` | mid |
| Shadow | `STONE_800` | darker than border |
| Deep shadow / corner | `STONE_900` | near black |

All tokens already exist in `pixie/tokens.py`.

---

## Section 2 — Soft Key Bar

Replaces `render_key_hints` in `pixie/key_hints.py`.

### New visual

Each hint becomes a self-contained button with tecla + label inside a single box:

```
┌──────────────┐  ┌───────────────┐  ┌─────────────┐
│ OK │ Confirm │  │ BACK │ Cancel │  │ KEY1 │ Scan  │
└──────────────┘  └───────────────┘  └─────────────┘
```

### Anatomy per button

- Height: 14px (total bar height: 16px — 1px margin top + 14px button + 1px margin bottom)
- `HINT_H` constant: unchanged at 16px — no layout breakage
- Background: `BG_ELEVATED`
- Outer border: `STONE_700` 1px
- `shadow_sm` applied (level 1 pixel-shadow)
- Internal vertical divider between key name and action label: `STONE_700` 1px
- Key name (left of divider): `TEXT_MUTED`, `TEXT_SIZE["xs"]`, padding 3px left
- Action label (right of divider): `TEXT_PRIMARY`, `TEXT_SIZE["xs"]`, padding 3px left

### Layout

- Up to 3 buttons distributed with equal spacing across the 256px width
- Button width = `(canvas_width - margins) / n_buttons` (uniform)
- Divider placed after key name text width + 4px padding
- If 0 hints: bar renders empty (no height consumed — `HINT_H` still returned for layout math)

### Signature

`render_key_hints(draw, img, hints)` signature unchanged. `hints` is the same `list[tuple[str, str]]` of `(key, label)` pairs. Internal rendering changes, external API does not.

---

## Section 3 — draw_card and StatCard

### `draw_card` changes (`pixie/primitives.py`)

- Remove uniform `STONE_700` border
- Apply `shadow_md` (level 2) — illuminated top/left + shadow right/bottom
- Fill `BG_ELEVATED` unchanged
- `variant` parameter still maps to border accent (but only on top/left illuminated edges):
  - `"default"` → `STONE_600` illuminated face (no change from token)
  - `"error"` → `ERROR` on top/left illuminated edges (replaces `STONE_600`)
  - `"warning"` → `WARNING` on top/left illuminated edges

### `StatCard` changes (`pixie/widgets/stat_card.py`)

- Container: delegates to `draw_card` — inherits `shadow_md` automatically
- No other changes to StatCard internals

### `draw_badge` changes (`pixie/primitives.py`)

- Apply `shadow_sm` (level 1) — badge sits "on top of" a surface, gets a lift
- Fill and border colors unchanged

### Cascade

`draw_alert` and `draw_banner` both call `draw_card` internally — inherit depth automatically, no changes needed.

---

## Section 4 — ListMenuScreen selector

### Selected item anatomy (`pixie/screens/list_menu_screen.py`)

```
  Normal item                        ← no fill, TEXT_SECONDARY
▌ Selected item          shadow →   ← BG_ELEVATED fill + depth
  Normal item                        ← no fill, TEXT_SECONDARY
```

- Fill: `BG_ELEVATED`
- Left accent bar: 2px `CYAN_500` (existing — unchanged)
- Top border: 1px `STONE_600` (illuminated face)
- `shadow_sm` applied right + bottom + corner (level 1)
- Text: `TEXT_PRIMARY` (existing — unchanged)

### Non-selected items

- No fill (transparent — shows `BG` background)
- Text color: `TEXT_SECONDARY` (currently `TEXT_PRIMARY` — this change increases contrast between selected and idle rows)

### No other ListMenuScreen changes

Row height, padding, scrollbar, `ListMenuItem` dataclass — all unchanged.

---

## Section 5 — draw_tool_header gradient

### New behavior (`pixie/primitives.py`)

Default header becomes a gradient fade instead of solid fill + separator line.

```
─────────────────────────  ← STONE_600 1px (top of screen, y=0)
 Title or breadcrumb text
▓▓▓▓▓▒▒▒▒░░░░             ← BG_SECONDARY fades to transparent over bottom 6px
[content begins here]
```

### Implementation

- Draw `STONE_600` 1px line at y=0 (top of screen)
- Fill header band `(0, 1, width, HEADER_H - 6)` with `BG_SECONDARY` solid
- Fade band `(0, HEADER_H - 6, width, HEADER_H)`: 6 horizontal lines, alpha stepping from 200 → 0, composited via RGBA overlay (reuse `_blend_rgba_over_rgb` already in `primitives.py`)
- No separator line at bottom — gradient is the separator
- Title/breadcrumb text rendered at same position as today (y=3)

### Backward compatibility

`draw_tool_header` signature unchanged. Gradient is the new default — not opt-in. Issue #193 (gradient as opt-in parameter) is superseded by this design.

---

## Files changed

| File | Change |
|---|---|
| `pixie/primitives.py` | Add `_draw_shadow()`; update `draw_card`, `draw_badge`, `draw_tool_header` |
| `pixie/key_hints.py` | Rewrite `render_key_hints` rendering (signature unchanged) |
| `pixie/screens/list_menu_screen.py` | Update selected row rendering; non-selected rows to `TEXT_SECONDARY` |
| `pixie/widgets/stat_card.py` | Verify `draw_card` delegation (likely no changes needed) |
| `pixie/tokens.py` | Verify `STONE_600`, `STONE_800`, `STONE_900` exist (read-only) |
| `pixie/tests/` | Update snapshot/render tests that check exact pixel output |

## Testing notes

- Render tests that assert specific pixel values will break — expected, update them
- No behavioral tests break (key routing, state, navigation unchanged)
- `make lint` and `make test` must pass before PR
