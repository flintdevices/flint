---
name: ui-implementation
description: Use when implementing any new tool screen, render() method, or UI component in flint — before writing any drawing code. Ensures all screens are built following the FLINT design system from the start, not corrected after.
---

# UI Implementation

Build flint screens correctly the first time. This skill is **rigid** — complete every section before writing any drawing code.

---

## Step 1 — Load context (always, before writing any code)

Read these files to have the current ground truth in context:

1. `docs/design-system.md` — visual rules, tone, layout constraints
2. `flint/display/theme.py` — all available color and size tokens
3. `flint/ui/widgets/__init__.py` — exported generic widgets
4. `flint/ui/screens/rich_output_screen.py` — paginated layout helper

Do not skip any of these. They are the implementation baseline.

---

## Step 2 — Plan the screen structure

Before any code, answer these questions:

1. **Layout**: Does this screen need header / content / footer? (Almost always yes.)
2. **Output type**: What kind of data is displayed? Use the widget decision table below.
3. **Interaction**: Are there focusable elements? Use `FocusRing`.
4. **Keyboard hints**: Which keys does this screen handle? Plan the `render_key_hints()` footer.

Write a 3-line mental model:
```
Screen: <name>
Output: <metric cards | table | chart | text | paginated>
Keys: <UP/DOWN scroll | OK run | BACK exit | ...>
```

---

## Step 3 — Widget selection (mandatory)

Before drawing a single pixel, pick the right widget:

| Output type | Use |
|-------------|-----|
| Tabular rows (any count) | `ScrollableTable` |
| Single labeled metric | `StatCard` |
| Up to 4 metrics in a grid | `StatsGrid` |
| Time-series / live signal | `Sparkline` or `LineChart` |
| Multi-page dashboard | `RichOutputScreen` + `WidgetLayout` |
| String editing in-place | `StringEditor` |
| Confirmation overlay | `Modal` |
| Form with key-value fields + action button | `FormScreenBase` (or `ParamScreen` for YAML-driven ShellTools) |
| Scrollable text output | `OutputScreen` |
| Tool-specific, unreusable | inline `render()` — still use tokens |

**Rule:** If your layout matches a widget, use it. Never re-implement what already exists.

### Step 3B — FormScreenBase quick guide

Use `FormScreenBase` when your tool needs a scrollable key-value form with an optional action button.

```python
from flint.ui.screens.form_screen_base import FormRow, FormScreenBase
from flint.core.tool import flint_tool

@flint_tool
class MyTool(FormScreenBase):
    id = "my_tool"
    name = "My Tool"
    category = "System"
    icon = None

    def __init__(self):
        rows = [
            FormRow("host",    "Host",    "string", ""),
            FormRow("timeout", "Timeout", "int",    5, min=1, max=60),
            FormRow("proto",   "Proto",   "enum",   "tcp", choices=["tcp","udp"]),
            FormRow("status",  "Status",  "readonly", "idle"),
        ]
        super().__init__("MY TOOL", rows, button_label="RUN")

    def _key_hints(self):
        return [("TAB", "Start")] + super()._key_hints()

    def init(self, ctx): pass
    def deinit(self, ctx): pass

    def on_key(self, ctx, key):
        if key == "TAB":
            self._start()
            return None
        result = super().on_key(key)   # passes only `key`, not `ctx`
        if result == "SUBMIT":
            self._start()
        return result

    def render(self, draw, img, theme=None):
        super().render(draw, img, theme)
        # draw overlays here (badges, status text) after super call
```

**FormRow types:** `string` (StringEditor on OK), `int` (LEFT/RIGHT ±1, min/max), `bool` (LEFT/RIGHT toggle), `enum`/`iface` (LEFT/RIGHT cycle choices), `readonly` (display only, no LEFT/RIGHT).

**`button_label=None`:** suppresses the submit row. Use when action is key-triggered (TAB/KEY1).

**`on_key` signature note:** `FormScreenBase.on_key(key)` takes only `key`. Tool `on_key(ctx, key)` should call `super().on_key(key)` — not `super().on_key(ctx, key)`.

---

## Step 4 — Color contract (write this before coding)

Map every visual element to a token. No raw RGB tuples anywhere.

| Element | Token to use |
|---------|-------------|
| Screen background | `VOID` or `BG_PRIMARY` |
| Header / footer bar | `BG_SECONDARY` or `STONE_900` |
| Separator lines | `STONE_700` |
| Table header rows | `STONE_800` |
| Primary text | `TEXT_PRIMARY` |
| Secondary / dimmed text | `TEXT_SECONDARY` or `TEXT_MUTED` |
| Accent / focus / active | `CYAN_500` (or `CYAN_400`/`CYAN_600`) |
| Success state | `SUCCESS` |
| Warning state | `WARNING` |
| Error state | `ERROR` |
| Info state | `INFO` |

**Forbidden:** Any `(R, G, B)` tuple that doesn't come from `flint.display.theme`.

---

## Step 5 — Typography contract

| Use case | Token |
|----------|-------|
| Tool title / header | `TEXT_SIZE["sm"]` via `load_font("sm")` |
| Body / content | `TEXT_SIZE["base"]` via `load_font("base")` or `load_font("sm")` |
| Metric values (large) | `TEXT_SIZE["md"]` or `TEXT_SIZE["lg"]` |
| Footer hints | `TEXT_SIZE["xs"]` |

Rules:
- Max 2 distinct font sizes per screen.
- Always use `load_font(size_key)` — never `ImageFont.truetype(...)` inline.
- Import from `flint.display.theme`: `from flint.display.theme import load_font, TEXT_SIZE`.

---

## Step 5b — Footer / Key Hints contract

Every screen that accepts input **must** render a footer hint bar using `render_key_hints()`.

### Rules

1. **Always call `render_key_hints()`** — never draw a custom footer bar by hand.
2. **Reserve space**: subtract `HINT_H` (13 px) from the content area bottom before drawing content.
3. **Hint count**: 2–4 pairs maximum. The bar overflows at 320 px; `render_key_hints` silently drops extras — plan for the limit.
4. **Key names**: hint labels must be hardware-agnostic and intuitive. Use `TAB` for the primary alternate action, `F2` for secondary action, `OK`, `BACK`, `◄ ►` (horizontal nav), `▲▼` (vertical nav). **Never** use `KEY1`…`KEY5` as display labels — those are backend-only identifiers. **Never** use Unicode arrows `↑ ↓ ← →`. **Never** use plain English words like `"left"`, `"right"`, `"up"`, `"down"`. The backend `on_key` handler should accept both `KEY1` and `TAB` (or `KEY2` and `F2`) to stay backwards-compatible with hardware.
5. **Descriptions**: verb, title-case, ≤ 10 chars each. Examples: `Run`, `Exit`, `Select`, `Scroll`, `Cancel`, `Save`, `Next`, `Prev`.
6. **Ordering**: most important action first (usually `OK`), destructive/exit last (`BACK`).
7. **`has_keyboard`**: pass `ctx.capabilities.has_keyboard` when the screen adapts to keyboard presence. Omit (defaults to `False`) when the screen is navigation-only.

### What not to put in the footer

- State labels ("Connected", "Scanning") → put in the header or a `StatCard`.
- Mode indicators ("Page 2/3") → put in the header title.
- Anything longer than 10 chars in the description.

### Canonical patterns

| Screen type | Hints |
|-------------|-------|
| Read-only / output | `[BACK] Exit` |
| Scrollable content | `[UP/DOWN] Scroll`, `[BACK] Exit` |
| Form / params | `[OK] Run`, `[BACK] Cancel` |
| Confirmable action | `[OK] Confirm`, `[BACK] Cancel` |
| Paginated (multi-page) | `[LEFT/RIGHT] Page`, `[BACK] Exit` |
| Selectable list | `[OK] Select`, `[UP/DOWN] Move`, `[BACK] Exit` |

```python
# Reserve footer space in content layout
content_bottom = img.height - HINT_H - _PAD_Y

# Render — always the last draw call in render()
render_key_hints(draw, img, hints=[("OK", "Run"), ("BACK", "Exit")])

# With keyboard awareness
render_key_hints(draw, img, hints=[("OK", "Save"), ("BACK", "Cancel")],
                 has_keyboard=ctx.capabilities.has_keyboard)
```

---

## Step 6 — Layout constants

Use these exact constants (shared across all tools):

```python
_HEADER_H = 18   # px
_FOOTER_H = 14   # px — reserve for key hints (HINT_H = 13)
_ROW_H    = 14   # px — table row height
_PAD_X    = 4    # px — horizontal padding
_PAD_Y    = 2    # px — vertical padding
```

Content area:
```python
content_top    = _HEADER_H + _PAD_Y
content_bottom = img.height - _FOOTER_H - _PAD_Y
content_left   = _PAD_X
content_right  = img.width - _PAD_X
```

**Forbidden:** Magic numbers unique to a single file. If a constant isn't shared, define it at the module top with a name.

---

## Step 7 — Implement

Now write the code. Follow this template:

```python
from flint.display.theme import (
    VOID, BG_SECONDARY, STONE_700, STONE_800,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_ACCENT,
    CYAN_500, SUCCESS, WARNING, ERROR,
    load_font, TEXT_SIZE, SPACE,
)
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.widgets import StatCard, StatsGrid, ScrollableTable  # as needed

_HEADER_H = 18
_PAD_X    = 4
_PAD_Y    = 2

class MyTool:
    def render(self, draw, img, theme=None):
        from flint.ui.theme import Theme
        t = theme or Theme()     # NEVER `t = theme` — tests call render() without a theme arg
        w, h = img.width, img.height
        font_sm   = load_font("sm")
        font_base = load_font("base")

        # Background
        draw.rectangle([(0, 0), (w, h)], fill=VOID)

        # Header
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        draw.text((4, 3), "MY TOOL", font=font_sm, fill=TEXT_PRIMARY)

        # Separator
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)

        # Content — use a widget here
        # ...

        # Footer hints
        render_key_hints(draw, img, hints=[("OK", "Run"), ("BACK", "Exit")])
```

---

## Step 8 — Self-audit before committing

Run the ui-review checklist mentally before `make lint && make test`:

- [ ] `render()` signature is `(self, draw, img, theme=None)` — never `(self, draw, img)`
- [ ] Theme is resolved as `t = theme or Theme()` — never `t = theme` (tests pass `None`)
- [ ] No hardcoded RGB tuples
- [ ] Background uses `VOID` / `BG_PRIMARY` / `BG_SECONDARY` / `BG_ELEVATED`
- [ ] Status colors use `SUCCESS` / `WARNING` / `ERROR` / `INFO`
- [ ] Text uses `TEXT_PRIMARY` / `TEXT_SECONDARY` / `TEXT_MUTED` / `TEXT_ACCENT`
- [ ] Focus/accent uses `CYAN_500` family
- [ ] Separators use `STONE_700`
- [ ] Font sizes use `TEXT_SIZE` keys, loaded via `load_font()`
- [ ] Max 2 font sizes on screen
- [ ] Header / content / footer structure present
- [ ] Heights use constants, not magic numbers
- [ ] Spacing is multiple of 4px
- [ ] Tabular data uses `ScrollableTable` (not hand-rolled loop)
- [ ] Metric cards use `StatCard` / `StatsGrid`
- [ ] Multi-page layout uses `RichOutputScreen`
- [ ] No decoration (no gradients, no heavy shadows, radius ≤ 2px)
- [ ] Labels are short, uppercase or title-case
- [ ] Footer uses `render_key_hints()` — not a hand-drawn bar
- [ ] Footer `HINT_H` space is subtracted from content bottom
- [ ] Key labels are hardware-agnostic: `TAB`, `F2`, `OK`, `BACK`, `▲▼`, `◄ ►` — never `KEY1`…`KEY5`, never `↑↓←→`, never plain words
- [ ] Hint descriptions are verb, title-case, ≤ 10 chars

---

## Step 9 — Verify

```bash
make lint && make test
```

Both must pass clean before the screen is considered done.

---

## Quick imports reference

```python
# Tokens
from flint.display.theme import (
    VOID, BG_PRIMARY, BG_SECONDARY, BG_ELEVATED,
    STONE_700, STONE_800, STONE_400,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_ACCENT,
    CYAN_500, CYAN_400, CYAN_600,
    SUCCESS, WARNING, ERROR, INFO,
    load_font, TEXT_SIZE, SPACE, THEME,
)

# Widgets
from flint.ui.widgets import (
    Widget, StatCard, StatsGrid, Sparkline, LineChart,
    ScrollableTable, StringEditor, Button, TextInput, SelectField, Modal,
)

# Screens
from flint.ui.screens import ParamScreen, OutputScreen, RichOutputScreen

# Focus
from flint.ui.focus import FocusRing

# Key hints
from flint.ui.key_hints import render_key_hints, HINT_H

# Drawing primitives
from flint.ui.primitives import draw_button, draw_badge, draw_card, draw_alert
```
