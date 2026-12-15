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
2. `pixie/tokens.py` — all color and size tokens
3. `pixie/widgets/__init__.py` — exported generic widgets
4. `pixie/screens/rich_output_screen.py` — paginated layout helper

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
| Authorization gate before a tool | `WarningScreen` |
| Form with key-value fields + action button | `FormScreenBase` (or `ParamScreen` for YAML-driven ShellTools) |
| Scrollable text output | `OutputScreen` |
| Custom drawing that no widget covers | `Canvas` painter — **only when no widget fits** (see Step 3D) |
| Tool-specific, unreusable layout | inline `render()` — still use tokens, no direct `draw.*` |

**Rule:** If your layout matches a widget, use it. Never re-implement what already exists.

### Step 3D — Draw-free rule and Canvas

Tools in `tools/` must **not** call `draw.text()`, `draw.rectangle()`, `draw.line()`, or `draw.ellipse()` directly. This is enforced by `make lint` → `draw-guard`.

Use `Canvas` when no existing widget covers the need:

```python
from pixie.widgets.canvas import Canvas
# or via flint.ui.widgets:
from flint.ui.widgets import Canvas

# In render():
Canvas(painter=self._draw_custom, bg=_t.bg).render(draw, img, (x, y, w, h))

def _draw_custom(self, draw, img, rect):
    # draw is a ClippedDraw — coordinates are local: (0, 0) = top-left of the rect
    x, y, w, h = rect
    draw.rectangle([(0, 0), (w-1, h-1)], fill=self._color)
    draw.text((4, 4), self._label, font=self._font, fill=self._text_c)
```

**Canvas rules:**
- Painter coordinates are local (0-based). Width/height come from `rect`, not `img.size`.
- `bg` fills the canvas rect before calling the painter. Use `_t.bg` or `None`.
- Colors and fonts inside the painter still use tokens — Canvas is not a token bypass.
- A violation of the draw-free rule causes CI failure; do not add files to the allowlist.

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

    # Footer (ADR-0022): by default the button label sits on key 4 ("Run").
    # Override to add more slots — and handle their keys in on_key.
    def _action_labels(self):
        return ["Run", "Clear"]                 # keys 4, 5

    def init(self, ctx): pass
    def deinit(self, ctx): pass

    def on_key(self, ctx, key):
        if key == KEY2:                         # from pixie.keys
            self._clear()
            return None
        result = super().on_key(key)   # passes only `key`, not `ctx`; KEY1 → "SUBMIT"
        if result == "SUBMIT":
            self._start()
        return result

    def render(self, draw, img, theme=None):
        super().render(draw, img, theme)
        # draw overlays here (badges, status text) after super call
```

**FormRow types:** `string` (StringEditor on OK), `int` (LEFT/RIGHT ±1, min/max), `bool` (LEFT/RIGHT toggle), `enum`/`iface` (LEFT/RIGHT cycle choices), `readonly` (display only, no LEFT/RIGHT).

**`button_label`:** with a keyboard, the submit action is **key 4 only** (`KEY1` submits from any field, `super().on_key` returns `"SUBMIT"`, the action bar shows the label) — no on-screen button is drawn, since it would only repeat the footer. With `has_keyboard=False` (no number keys) the on-screen button and the text footer come back as the OK-plus-arrows path. Pass `ctx.capabilities.has_keyboard` through. `button_label=None` suppresses both — then override `_action_labels()` if the form has slot actions (see FindMy Beacon).

**`on_key` signature note:** `FormScreenBase.on_key(key)` takes only `key`. Tool `on_key(ctx, key)` should call `super().on_key(key)` — not `super().on_key(ctx, key)`.

### Step 3C — WarningScreen quick guide

Use `WarningScreen` when a tool must show an authorization gate before the user can operate it. It renders a proper header, a `draw_alert(variant="warning")` body, and `[OK] Accept / [BACK] Exit` key hints.

```python
from flint.ui.screens.warning_screen import WarningScreen

class MyTool:
    def init(self, ctx):
        self._warning = WarningScreen()          # default title + message
        # or: WarningScreen(title="CAUTION", message="Custom text.")

    def on_key(self, ctx, key):
        if not self._warning.acknowledged:
            return self._warning.on_key(key)     # returns "BACK" or None
        # normal key handling ...

    def render(self, draw, img, theme=None):
        _t = theme or Theme()
        if not self._warning.acknowledged:
            self._warning.render(draw, img, _t)
            return
        # normal render ...
```

**Rules:**
- Re-instantiate `self._warning = WarningScreen()` inside `init()` so the gate resets each time the tool is opened.
- Never copy the warning gate logic inline — always use `WarningScreen`.
- `acknowledged` is a public `bool` — check it directly; do not add a separate `_show_warning` flag.

---

## Step 4 — Color contract (write this before coding)

**All colors and font sizes must come from the `Theme` object, not raw constants.**

Resolve the theme at the top of `render()` and pass it to every helper:
```python
def render(self, draw, img, theme=None):
    _t = theme or Theme()   # NEVER `_t = theme` — tests call render() without arg
    ...
    self._render_something(draw, img, _t)

def _render_something(self, draw, img, _t):
    ...
```

Map every visual element to a `Theme` attribute:

| Element | `Theme` attribute | Raw constant it replaces |
|---------|-------------------|--------------------------|
| Screen background | `_t.bg` | `VOID` / `BG_PRIMARY` |
| Header / status bar | `_t.status_bg` | `BG_SECONDARY` / `STONE_900` / `STONE_800` |
| Separator lines | `_t.muted` | `STONE_700` |
| Primary text | `_t.fg` | `TEXT_PRIMARY` |
| Secondary / dimmed text | `_t.muted` | `TEXT_SECONDARY` / `TEXT_MUTED` |
| Accent / focus / active | `_t.accent` | `CYAN_500` / `CYAN_400` / `CYAN_600` |
| Success state | `SUCCESS` | `SUCCESS` (import directly — semantic constant) |
| Warning state | `WARNING` | `WARNING` |
| Error state | `ERROR` | `ERROR` |
| Info state | `INFO` | `INFO` |

**Forbidden:**
- Any `(R, G, B)` tuple not from `flint.display.theme`
- Using flat constants (`VOID`, `BG_SECONDARY`, `TEXT_MUTED`, `CYAN_500`) for anything in the table above — use the `Theme` attribute instead
- Passing `theme` through without resolving it (`_t = theme` is wrong; it will be `None` in tests)

---

## Step 5 — Typography contract

| Use case | `Theme` attribute | Old pattern |
|----------|-------------------|-------------|
| Tool title / header | `_default_font(_t.font_size_sm)` | `load_font("sm")` |
| Body / content | `_default_font(_t.font_size_sm)` or `_default_font(_t.font_size_md)` | `load_font("base")` |
| Metric values (large) | `_default_font(_t.font_size_lg)` | `load_font("lg")` |
| Footer hints / dense rows | `_default_font(_t.font_size_xs)` | `load_font("xs")` / `TEXT_SIZE["xs"]` |

Import:
```python
from flint.display.config import _default_font
from flint.ui.theme import Theme
```

Rules:
- Max 2 distinct font sizes per screen.
- Always use `_default_font(_t.font_size_*)` — never `load_font(key)`, never `ImageFont.truetype(...)` inline.
- **Never** import `load_font` or `TEXT_SIZE` for use in tools — those are now accessed via the Theme object.

---

## Step 5b — Footer / Key Hints contract

Every screen that accepts input **must** render a footer hint bar using `render_key_hints()`.

### Rules

1. **One footer per screen (ADR-0022):** `render_action_bar()` when the screen binds any slot key (`KEY1`…`KEY5` = number keys 4–8), otherwise `render_key_hints()`. Never both, never a hand-drawn bar.
2. **Reserve space**: subtract `HINT_H` from the content area bottom before drawing content (the action bar has the same height).
3. **Count**: text footer 2–4 pairs (`render_key_hints` drops extras); action bar ≤ 5 labels of ≤ 48 px each (6 chars in the monospace device font — `tests/test_action_bar_labels.py` measures them with the real TTF).
4. **Key assignment (ADR-0022 — mandatory):** `OK` = primary action. `ESC` (`BACK`) = exit/cancel. `TAB` = move focus between fields only — every action, including mode/sort/view toggles, goes to a slot. Secondary actions → slots `KEY1`→`KEY5`, left to right by importance, no gaps. `h` = Help, owned by `ToolScreen`. Slot actions that delete saved data ask for confirmation. Build labels and key dispatch from one list (`_slot_actions()`); if the primary action would vanish from the footer, mirror it on slot 1.
5. **Key names in the text footer** are the physical keys — `OK`, `ESC`, `TAB`, `◄ ►`, `▲▼`. **Never** `BACK`, `F1`…`F4` or `KEY1`…`KEY5`. **Never** Unicode arrows `↑ ↓ ← →`. **Never** plain English words. Bind slot constants from `pixie.keys`, never `"F2"`.
6. **Descriptions**: verb, title-case, ≤ 10 chars each. Examples: `Run`, `Exit`, `Select`, `Scroll`, `Cancel`, `Save`, `Next`, `Prev`.
7. **Ordering in hint bar**: priority order left-to-right — most important (usually `OK`) first, exit (`ESC`) last.
8. **`has_keyboard`**: pass `ctx.capabilities.has_keyboard` when the screen adapts to keyboard presence. Omit (defaults to `False`) when the screen is navigation-only.
9. **Keyboard-optional**: every screen must be fully usable with `OK` + `ESC` + arrows alone. `TAB` and slot keys are enhancements, never the only path. A tool hosting a text field implements `is_text_editing()` so 4–8, `h` and f/x/z/c are typed, not remapped.

### What not to put in the footer

- State labels ("Connected", "Scanning") → put in the header or a `StatCard`.
- Mode indicators ("Page 2/3") → put in the header title.
- Anything longer than 10 chars in the description.

### Canonical patterns

| Screen type | Hints |
|-------------|-------|
| Read-only / output | `[ESC] Exit` |
| Scrollable content | `[UP/DOWN] Scroll`, `[ESC] Exit` |
| Form / params | `[OK] Run`, `[ESC] Cancel` |
| Confirmable action | `[OK] Confirm`, `[ESC] Cancel` |
| Paginated (multi-page) | `[LEFT/RIGHT] Page`, `[ESC] Exit` |
| Selectable list | `[OK] Select`, `[UP/DOWN] Move`, `[ESC] Exit` |
| List with item actions | action bar: `["Delete", "Export"]` (keys 4, 5) |

```python
# Reserve footer space in content layout
content_bottom = img.height - HINT_H - _PAD_Y

# Render — always the last draw call in render()
render_key_hints(draw, img, hints=[("OK", "Run"), ("ESC", "Exit")], text_color=_t.muted)

# Screen with slot actions (number keys 4, 5) — instead of render_key_hints
render_action_bar(draw, img, ["Save", "Delete"])

# With keyboard awareness
render_key_hints(draw, img, hints=[("OK", "Save"), ("ESC", "Cancel")],
                 has_keyboard=ctx.capabilities.has_keyboard, text_color=_t.muted)
```

---

## Step 6 — Layout constants

Import the shared constants — never copy the numbers; heights derive from font
metrics (ADR-0020):

```python
from flint.ui.primitives import HEADER_H          # tool header strip
from flint.ui.key_hints import HINT_H             # footer (either kind)
from pixie.widgets import ROW_H                   # table row height
_PAD_X = 4    # px — horizontal padding
_PAD_Y = 4    # px — vertical padding; the action bar (ACTION_BAR_H = HINT_H + 3)
              #      rises 3 px into this pad, so never reserve less than 4 px
```

Content area:
```python
content_top    = HEADER_H + _PAD_Y
content_bottom = img.height - HINT_H - _PAD_Y
content_left   = _PAD_X
content_right  = img.width - _PAD_X
```

**Forbidden:** Magic numbers unique to a single file. If a constant isn't shared, define it at the module top with a name.

---

## Step 7 — Implement

Now write the code. Follow this template:

```python
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import SUCCESS, WARNING, ERROR, INFO  # semantic only
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.theme import Theme
from flint.ui.widgets import StatCard, StatsGrid, ScrollableTable  # as needed

_HEADER_H = 18
_PAD_X    = 4
_PAD_Y    = 2

class MyTool:
    def render(self, draw: ScaledDraw, img, theme=None):
        _t = theme or Theme()   # NEVER `_t = theme` — tests call render() without a theme arg
        w, h = img.width, img.height
        font_sm = _default_font(_t.font_size_sm)

        # Background
        draw.rectangle([(0, 0), (w, h)], fill=_t.bg)

        # Header
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=_t.status_bg)
        draw.text((4, 3), "MY TOOL", font=font_sm, fill=_t.accent)

        # Separator
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=_t.muted)

        # Content — use a widget here
        # ...

        # Footer hints — always pass text_color=_t.muted
        render_key_hints(draw, img, hints=[("OK", "Run"), ("ESC", "Exit")], text_color=_t.muted)

    def _render_something(self, draw: ScaledDraw, img, _t: Theme) -> None:
        # Helpers always receive _t as a parameter — never re-resolve theme here
        font_xs = _default_font(_t.font_size_xs)
        draw.text((4, 20), "info", fill=_t.muted, font=font_xs)
```

---

## Step 8 — Self-audit before committing

Run the ui-review checklist mentally before `make lint && make test`:

- [ ] `render()` signature is `(self, draw, img, theme=None)` — never `(self, draw, img)`
- [ ] Theme resolved as `_t = theme or Theme()` at top of `render()` — never `_t = theme`
- [ ] `_t` passed as explicit parameter to every `_render_*()` helper — never re-resolved inside helpers
- [ ] No hardcoded RGB tuples
- [ ] Background uses `_t.bg` — never raw `VOID` / `BG_PRIMARY`
- [ ] Header/status bar uses `_t.status_bg` — never raw `BG_SECONDARY` / `STONE_900`
- [ ] Separator lines use `_t.muted` — never raw `STONE_700`
- [ ] Primary text uses `_t.fg` — never raw `TEXT_PRIMARY`
- [ ] Dimmed/secondary text uses `_t.muted` — never raw `TEXT_MUTED` / `TEXT_SECONDARY`
- [ ] Accent/focus uses `_t.accent` — never raw `CYAN_500`
- [ ] Semantic states use direct constants: `SUCCESS` / `WARNING` / `ERROR` / `INFO`
- [ ] Fonts use `_default_font(_t.font_size_*)` — never `load_font()` or `TEXT_SIZE[]`
- [ ] Max 2 font sizes on screen
- [ ] Header / content / footer structure present
- [ ] Heights use constants, not magic numbers
- [ ] Spacing is multiple of 4px
- [ ] Tabular data uses `ScrollableTable` (not hand-rolled loop)
- [ ] Metric cards use `StatCard` / `StatsGrid`
- [ ] Multi-page layout uses `RichOutputScreen`
- [ ] No decoration (no gradients, no heavy shadows, radius ≤ 2px)
- [ ] Labels are short, uppercase or title-case
- [ ] No direct `draw.text()` / `draw.rectangle()` / `draw.line()` / `draw.ellipse()` in tool code — use existing widgets or `Canvas`
- [ ] Key assignment follows ADR-0022: `OK` primary, `ESC` exit, `TAB` focus only, slots `KEY1`→`KEY5` (keys 4–8) left to right without gaps
- [ ] Tool never handles `HELP`/`h` (`ToolScreen` owns it); text-field tools implement `is_text_editing()`
- [ ] Tool defines `help_text` (or `help_painter` for rich content) — mandatory (ADR-0014)
- [ ] Primary action reachable via OK (keyboard-optional); BACK exits in all states
- [ ] Slot labels and slot dispatch come from one list; slot actions that delete saved data confirm first; no `"F2"` bindings
- [ ] Footer uses `render_action_bar()` or `render_key_hints()` (never both) — not a hand-drawn bar
- [ ] `render_key_hints()` called with `text_color=_t.muted`
- [ ] Footer `HINT_H` space is subtracted from content bottom
- [ ] Text-footer key names are physical: `OK`, `ESC`, `TAB`, `▲▼`, `◄ ►` — never `BACK`, `F1`…`F4`, `KEY1`…`KEY5`, never `↑↓←→`, never plain words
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
# Theme object (preferred — use _t.bg, _t.fg, _t.muted, _t.accent, _t.status_bg, _t.font_size_*)
from flint.ui.theme import Theme
from flint.display.config import ScaledDraw, _default_font

# Semantic state constants (import directly — not on Theme)
from flint.display.theme import SUCCESS, WARNING, ERROR, INFO

# Raw constants — only import these when Theme attributes don't cover it
# (e.g. BG_ELEVATED for alternating table rows)
from flint.display.theme import BG_ELEVATED

# Widgets (re-exported from pixie via flint.ui.widgets)
from flint.ui.widgets import (
    Widget, StatCard, StatsGrid, Sparkline, LineChart,
    ScrollableTable, StringEditor, Button, TextInput, SelectField, Modal,
    Canvas,   # draw escape hatch — use when no widget fits
)

# Screens (re-exported from pixie via flint.ui.screens)
from flint.ui.screens import ParamScreen, OutputScreen, RichOutputScreen, WarningScreen

# Focus
from flint.ui.focus import FocusRing

# Key hints
from flint.ui.key_hints import render_key_hints, HINT_H

# Drawing primitives
from flint.ui.primitives import draw_button, draw_badge, draw_card, draw_alert
```

## Translations

User-visible text is translated with gettext (`docs/i18n.md`, ADR-0042).
Write it translatable from the first draft: `tr("…")` for labels and titles,
`N_("…")` for `name`/`category`/`help_text` class attributes (inside `pixie/`
import from `pixie.i18n`), placeholders in the msgid, no concatenation of
translated pieces. Before the PR run `/i18n-sync` so the catalogs and
`flint/lint/i18n_migrated.txt` are updated.
