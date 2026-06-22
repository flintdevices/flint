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
2. `pixie/tokens.py` — all color and size tokens
3. `pixie/widgets/__init__.py` — exported generic widgets
4. `pixie/screens/rich_output_screen.py` — paginated layout helper
5. `pixie/screens/form_screen_base.py` — FormRow types, FormScreenBase API, button_label semantics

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

### 3A — Theme object usage (NEW — highest priority)

| # | Check | Result |
|---|-------|--------|
| TH1 | `render()` resolves theme as `_t = theme or Theme()` — never `_t = theme` (tests pass `None`) | |
| TH2 | `_t` passed explicitly to every `_render_*()` helper — never re-resolved inside helpers | |
| TH3 | Background uses `_t.bg` — not raw `VOID` / `BG_PRIMARY` | |
| TH4 | Header/status bar uses `_t.status_bg` — not raw `BG_SECONDARY` / `STONE_900` / `STONE_800` | |
| TH5 | Separator lines use `_t.muted` — not raw `STONE_700` | |
| TH6 | Primary text uses `_t.fg` — not raw `TEXT_PRIMARY` | |
| TH7 | Dimmed/secondary text uses `_t.muted` — not raw `TEXT_MUTED` / `TEXT_SECONDARY` | |
| TH8 | Accent/focus/active uses `_t.accent` — not raw `CYAN_500` / `CYAN_400` | |
| TH9 | Semantic states (`SUCCESS`, `WARNING`, `ERROR`, `INFO`) imported directly — these are the exception | |
| TH10 | `render_key_hints()` called with `text_color=_t.muted` | |

### 3B — Colors (legacy / raw tuple check)

| # | Check | Result |
|---|-------|--------|
| C1 | No hardcoded RGB tuples — every color comes from Theme attributes or named constants | |
| C2 | No raw `VOID`, `BG_SECONDARY`, `TEXT_PRIMARY`, `TEXT_MUTED`, `CYAN_500` used as fill/text colors where Theme attributes exist | |
| C3 | `BG_ELEVATED` allowed for alternating table row backgrounds (not yet on Theme) | |

### 3C — Typography

| # | Check | Result |
|---|-------|--------|
| T1 | Fonts loaded via `_default_font(_t.font_size_*)` — never `load_font(key)` or `TEXT_SIZE[key]` | |
| T2 | `_default_font` imported from `flint.display.config` — not from theme | |
| T3 | No more than 2 distinct font sizes on a single screen | |

### 3D — Layout

| # | Check | Result |
|---|-------|--------|
| L1 | Screen has header / content / footer structure as per design system | |
| L2 | Header height uses a constant or `THEME.status_bar_h` — not a magic number unique to this file | |
| L3 | Footer height uses a constant consistent with other tools — not a magic number unique to this file | |
| L4 | Content area starts at `header_h + padding_y` (or equivalent) — no unexplained Y offsets | |
| L5 | Spacing between elements is a multiple of 4px (`SPACE` dict or explicit 4/8/12/16/20/24) | |
| L6 | Footer rendered via `render_key_hints()` — no hand-drawn custom footer | |
| L7 | Footer hint count ≤ 4 pairs — bar overflows silently beyond 320 px | |
| L8 | Key name shown in hints is hardware-agnostic and intuitive: use `TAB` (primary action alternate), `F1`–`F4` (secondary/tertiary actions), `OK`, `BACK`, `◄ ►` (horizontal nav), `▲▼` (vertical nav), `▲▼◄ ►` (all-dir nav) — never `KEY1`…`KEY5` in display labels (those are backend-only), never `↑ ↓ ← →` Unicode arrows, never plain English words like "left" or "right" | |
| L9 | Hint descriptions are verb, title-case, ≤ 10 chars (e.g. `Run`, `Exit`, `Scroll`, `Cancel`) | |

### 3E — Widget reuse

| # | Check | Result |
|---|-------|--------|
| W1 | Tabular data: uses `ScrollableTable` instead of a hand-rolled table loop | |
| W2 | Metric cards: uses `StatCard` / `StatsGrid` instead of inline label+value drawing | |
| W3 | Time-series / signal data: uses `Sparkline` or `LineChart` instead of custom line drawing | |
| W4 | Paginated multi-screen layout: uses `RichOutputScreen` + `WidgetLayout` instead of manual `_screen_idx` + per-screen render methods | |
| W5 | Authorization gate (tool that blocks on a legal/safety warning): uses `WarningScreen` from `flint.ui.screens.warning_screen` — never inline `draw_alert` filling the full screen with no header or key hints | |
| W6 | Any new pattern that repeats across 2+ tools → extracted to a widget in `pixie/widgets/` | |

### 3E2 — Draw-free rule (enforced by CI)

| # | Check | Result |
|---|-------|--------|
| D1 | No direct `draw.text()` / `draw.rectangle()` / `draw.line()` / `draw.ellipse()` calls in tool code (`tools/`) — use existing widgets or `Canvas` | |
| D2 | No `from PIL import ...` or `import PIL` in tool files (`tools/`) | |
| D3 | If custom drawing is needed and no widget covers it: uses `Canvas(painter=...)` from `pixie.widgets.canvas` (or `flint.ui.widgets.Canvas`) | |
| D4 | `Canvas` painter uses local coordinates (0-based), not screen coordinates | |
| D5 | Colors/fonts inside `Canvas` painter still use theme tokens — `Canvas` is not a token bypass | |

### 3E3 — Keyboard-optional flows and key priority (ADR-0012)

Key priority order is **mandatory**: `OK → BACK → TAB → F1 → F2 → F3 → F4`. No action may claim a lower-priority key while a higher-priority key is unassigned.

| # | Check | Result |
|---|-------|--------|
| K1 | Primary action reachable via `OK` (web-button baseline) — not only via `TAB` or `KEY1`/`F1` | |
| K2 | `BACK` exits the screen in all states (including mid-flow, editing, scanning) | |
| K3 | Navigation reachable via `UP`/`DOWN`/`LEFT`/`RIGHT` — not only via hardware keyboard | |
| K4 | `TAB`/`KEY1`–`KEY5` used as enhancements, not the sole path to any core action | |
| K5 | No key priority skipping: `TAB` is not bound while `OK` is idle; `F2` is not bound while `TAB` is idle | |
| K6 | `on_key` handlers accept both `KEYx` and `Fx` tokens for the same action (e.g. `key in ("KEY2", "F2")`) | |
| K7 | Footer hint bar uses human-readable tokens (`TAB`, `F1`, `F2` …) — never `KEY1`…`KEY5` | |
| K8 | **F1 / KEY1 is reserved for help** — tool does not bind any other action to F1/KEY1 (ADR-0014) | |
| K9 | Tool defines `help_text` class attribute — mandatory on all tools (ADR-0014) | |
| K10 | `help_text` display labels use human-readable tokens (`F1`–`F4`, `TAB`) — never `KEY1`–`KEY5` (caught by key-hint-guard CI) | |

### 3F — Code hygiene

| # | Check | Result |
|---|-------|--------|
| H1 | No inline `from ... import` inside render methods (deferred imports only for circular-ref avoidance, and only if documented) | |
| H2 | No string-interpolated config written inline — configs go to `tools/<cat>/assets/` | |
| H3 | No decoration: no gradients, no heavy shadows, rounded corners only at `radius-sm` (2px) | |
| H4 | No verbose status messages — labels are short, operational, uppercase or title-case | |

### 3G — Form Screens

| # | Check | Result |
|---|-------|--------|
| F1 | Any tool screen with key-value rows + a submit action extends `FormScreenBase` from `flint.ui.screens.form_screen_base` (re-exports `pixie.screens.form_screen_base`) — custom row rendering in `render()` is a violation | |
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

**Authorization gate (W5):**
Replace inline full-screen `draw_alert` warning patterns with `WarningScreen`:
```python
from flint.ui.screens.warning_screen import WarningScreen
# in __init__ and init(): self._warning = WarningScreen()
# in on_key(): if not self._warning.acknowledged: return self._warning.on_key(key)
# in render(): if not self._warning.acknowledged: self._warning.render(draw, img, _t); return
```

**Draw-free fix (D1/D2):**
Replace direct `draw.*` calls and PIL imports in tool code with `Canvas`:
```python
from flint.ui.widgets import Canvas

# Before (violates draw-guard):
#   draw.rectangle([(x, y), (x+w, y+h)], fill=_t.bg)

# After:
Canvas(painter=self._draw_thing, bg=_t.bg).render(draw, img, (x, y, w, h))

def _draw_thing(self, draw, img, rect):
    x, y, w, h = rect  # local coordinates
    draw.rectangle([(0, 0), (w-1, h-1)], fill=self._fill)
```

**Widget extraction (W6):**
If a new generic widget is needed:
1. Create `pixie/widgets/<name>.py` — implement the `Widget` protocol (`render(draw, img, rect)`)
2. Export from `pixie/widgets/__init__.py`
3. Re-export from `flint/ui/widgets/__init__.py` if tools need it
4. Write `tests/test_widget_<name>.py` with a smoke render test
5. Then use it in the tool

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
from flint.ui.widgets import Widget, StatCard, StatsGrid, Sparkline, LineChart
from flint.ui.widgets import ScrollableTable, Canvas
from flint.ui.screens import RichOutputScreen, WarningScreen
# (all re-exported from pixie)
```

### Widget decision table
| Output type | Use |
|-------------|-----|
| Tabular rows (any count) | `ScrollableTable` |
| Single labeled metric | `StatCard` |
| Up to 4 metrics in a grid | `StatsGrid` |
| Time-series / live signal | `Sparkline` or `LineChart` |
| Multi-page dashboard | `RichOutputScreen` + `WidgetLayout` |
| Custom drawing (no existing widget fits) | `Canvas` painter |
| Tool-specific, unreusable | inline `render()` via `Canvas` — still use tokens |

### Theme attribute cheatsheet
```python
from flint.ui.theme import Theme
from flint.display.config import _default_font
from flint.display.theme import SUCCESS, WARNING, ERROR, INFO  # semantic only

_t = theme or Theme()

# Colors via Theme
_t.bg          # screen background  (replaces VOID / BG_PRIMARY)
_t.status_bg   # header / status bar (replaces BG_SECONDARY / STONE_900)
_t.fg          # primary text        (replaces TEXT_PRIMARY)
_t.muted       # secondary/dim text, separators (replaces TEXT_MUTED / STONE_700)
_t.accent      # accent / focus      (replaces CYAN_500)

# Fonts via Theme
_default_font(_t.font_size_xs)   # replaces load_font("xs") / TEXT_SIZE["xs"]
_default_font(_t.font_size_sm)   # replaces load_font("sm")
_default_font(_t.font_size_md)   # replaces load_font("base")
_default_font(_t.font_size_lg)   # replaces load_font("lg")

# Still import directly (not on Theme)
BG_ELEVATED   # alternating table rows
SUCCESS, WARNING, ERROR, INFO  # semantic state colors
```

### Screen layout constants
```python
_HEADER_H = 18   # px — must match across all tools
_FOOTER_H = 14   # px — must match across all tools
_ROW_H    = 14   # px — table row height
```
