---
name: ui-review
description: Use when asked to review a tool screen or render() method for compliance with the FLINT design system and widget reuse guidelines. Produces a structured audit with concrete fixes.
---

# UI Review

Structured audit of a flint tool screen. Read → audit → fix, in that order.
This skill is **rigid** — complete every section before touching code.

---

## Step 1 — Load context (always, before reading the target file)

Read these files to have the current ground truth in context:

1. `docs/design-system.md` — visual rules, tone, layout constraints
2. `flint/display/theme.py` — all available color and size tokens
3. `flint/shell/widgets/__init__.py` — exported generic widgets
4. `flint/shell/rich_output_screen.py` — paginated layout helper
5. `flint/ui/screens/form_screen_base.py` — FormRow types, FormScreenBase API, button_label semantics

Do not skip any of these. They are the audit baseline.

---

## Step 2 — Read the target file

Read the tool file the user points you to (typically `tools/<category>/<tool_id>.py`).

Focus on every method that draws to screen:
- `render()`
- any private `_render_*()` helpers
- any inline `draw.*` calls outside those methods

---

## Step 3 — Run the checklist

Go through each item. Mark **PASS**, **FAIL**, or **N/A**.
For each FAIL, write one line: what is wrong and the exact fix.

### 3A — Colors

| # | Check | Result |
|---|-------|--------|
| C1 | No hardcoded RGB tuples — every color comes from `flint.display.theme` tokens | |
| C2 | Background uses `VOID`, `BG_PRIMARY`, `BG_SECONDARY`, or `BG_ELEVATED` — not a raw tuple | |
| C3 | Status/feedback colors use `SUCCESS`, `WARNING`, `ERROR`, `INFO` — not ad-hoc greens/reds | |
| C4 | Text uses `TEXT_PRIMARY`, `TEXT_SECONDARY`, `TEXT_MUTED`, `TEXT_ACCENT` — not `STONE_*` for prose | |
| C5 | Accent / focus / active state uses `CYAN_500` (or `CYAN_400`/`CYAN_600`) — not arbitrary cyan | |
| C6 | Structural separators use `STONE_700` — not a lighter or darker raw value | |

### 3B — Typography

| # | Check | Result |
|---|-------|--------|
| T1 | Font sizes come from `TEXT_SIZE["xs"/"sm"/"base"/"md"/"lg"]` — no bare integers | |
| T2 | `_default_font(size)` is used — not `ImageFont.truetype(...)` called inline | |
| T3 | No more than 2 distinct font sizes on a single screen | |

### 3C — Layout

| # | Check | Result |
|---|-------|--------|
| L1 | Screen has header / content / footer structure as per design system | |
| L2 | Header height uses a constant or `THEME.status_bar_h` — not a magic number unique to this file | |
| L3 | Footer height uses a constant consistent with other tools — not a magic number unique to this file | |
| L4 | Content area starts at `header_h + padding_y` (or equivalent) — no unexplained Y offsets | |
| L5 | Spacing between elements is a multiple of 4px (`SPACE` dict or explicit 4/8/12/16/20/24) | |
| L6 | Footer rendered via `render_key_hints()` — no hand-drawn custom footer | |
| L7 | Footer hint count ≤ 4 pairs — bar overflows silently beyond 320 px | |
| L8 | Key name shown in hints is hardware-agnostic and intuitive: use `TAB` (primary action alternate), `F2` (secondary action), `OK`, `BACK`, `◄ ►` (horizontal nav), `▲▼` (vertical nav), `▲▼◄ ►` (all-dir nav) — never `KEY1`…`KEY5` in display labels (those are backend-only), never `↑ ↓ ← →` Unicode arrows, never plain English words like "left" or "right" | |
| L9 | Hint descriptions are verb, title-case, ≤ 10 chars (e.g. `Run`, `Exit`, `Scroll`, `Cancel`) | |

### 3D — Widget reuse

| # | Check | Result |
|---|-------|--------|
| W1 | Tabular data: uses `ScrollableTable` instead of a hand-rolled table loop | |
| W2 | Metric cards: uses `StatCard` / `StatsGrid` instead of inline label+value drawing | |
| W3 | Time-series / signal data: uses `Sparkline` or `LineChart` instead of custom line drawing | |
| W4 | Paginated multi-screen layout: uses `RichOutputScreen` + `WidgetLayout` instead of manual `_screen_idx` + per-screen render methods | |
| W5 | Any new pattern that repeats across 2+ tools → extracted to a widget in `flint/shell/widgets/` | |

### 3E — Code hygiene

| # | Check | Result |
|---|-------|--------|
| H1 | No inline `from ... import` inside render methods (deferred imports only for circular-ref avoidance, and only if documented) | |
| H2 | No string-interpolated config written inline — configs go to `tools/<cat>/assets/` | |
| H3 | No decoration: no gradients, no heavy shadows, rounded corners only at `radius-sm` (2px) | |
| H4 | No verbose status messages — labels are short, operational, uppercase or title-case | |

### 3F — Form Screens

| # | Check | Result |
|---|-------|--------|
| F1 | Any tool screen with key-value rows + a submit action extends `FormScreenBase` from `flint.ui.screens.form_screen_base` — custom row rendering in `render()` is a violation | |
| F2 | No hardcoded `"[OK] RUN"`, `"[  SAVE  ]"`, or similar inline button strings in `render()` — button row comes from `button_label` param | |
| F3 | No direct `render_key_hints()` call inside a `FormScreenBase` subclass `render()` — call `super().render()` and override `_key_hints()` instead | |
| F4 | `button_label=None` used when action is triggered by a key hint (TAB, KEY1) rather than a focused submit row | |
| F5 | `readonly` FormRow type used for display-only fields that must not respond to LEFT/RIGHT | |

---

## Step 4 — Summarize findings

Before touching any code, output a compact audit table:

```
AUDIT: tools/<category>/<tool_id>.py
────────────────────────────────────────────────────────
FAIL  C2  Background fill (7, 8, 16) → replace with VOID
FAIL  W1  _render_creds_table() reimplements ScrollableTable
FAIL  W4  Manual _screen_idx + two _render_status_* methods → use RichOutputScreen
PASS  C1  All text colors use tokens
PASS  T1  Font sizes use TEXT_SIZE
...
────────────────────────────────────────────────────────
X failures, Y passes
```

Ask the developer: "Apply all fixes? Or skip any?"

---

## Step 5 — Apply fixes

Work failure by failure. For each FAIL:

1. Edit the file with the minimal change that resolves the violation.
2. Do not refactor anything not flagged — scope is the audit only.
3. If W4 applies (migrate to `RichOutputScreen`): this is the largest change — do it last,
   after all color/typography/layout fixes are clean.

**Widget extraction (W5):**
If a new generic widget is needed:
1. Create `flint/shell/widgets/<name>.py` — implement the `Widget` protocol (`render(draw, img, rect)`)
2. Export from `flint/shell/widgets/__init__.py`
3. Write `tests/test_widget_<name>.py` with a smoke render test
4. Then use it in the tool

---

## Step 6 — Verify

After all edits:

```bash
make lint && make test
```

Both must pass clean. If lint fails, fix before claiming done.
Report the final result to the developer.

---

## Quick reference

### Available widgets
```python
from flint.shell.widgets import Widget, StatCard, StatsGrid, Sparkline, LineChart
from flint.shell.widgets.scrollable_table import ScrollableTable
from flint.shell.rich_output_screen import RichOutputScreen, WidgetLayout
```

### Widget decision table
| Output type | Use |
|-------------|-----|
| Tabular rows (any count) | `ScrollableTable` |
| Single labeled metric | `StatCard` |
| Up to 4 metrics in a grid | `StatsGrid` |
| Time-series / live signal | `Sparkline` or `LineChart` |
| Multi-page dashboard | `RichOutputScreen` + `WidgetLayout` |
| Tool-specific, unreusable | inline `render()` — still use tokens |

### Color tokens cheatsheet
```python
# Backgrounds
VOID, BG_PRIMARY, BG_SECONDARY, BG_ELEVATED

# Structure
STONE_700  # separators / borders
STONE_800  # table headers / elevated rows
STONE_400  # scrollbars / dimmed elements

# Text
TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_ACCENT

# Semantic
SUCCESS, WARNING, ERROR, INFO

# Accent / focus
CYAN_500, CYAN_400, CYAN_600
```

### Screen layout constants
```python
_HEADER_H = 18   # px — must match across all tools
_FOOTER_H = 14   # px — must match across all tools
_ROW_H    = 14   # px — table row height
```
