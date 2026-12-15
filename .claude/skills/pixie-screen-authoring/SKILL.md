---
name: pixie-screen-authoring
description: Use when adding a new screen to the pixie kit — drives the full Screen protocol checklist, header/content/footer layout, key-hint footer, no-flint-import rule, and keyboard-optional flows.
---

# Pixie Screen Authoring

Build pixie screens correctly the first time. This skill is **rigid** — complete every section before writing any code.

---

## Step 0 — Screen vs Widget decision

Before creating a screen, answer: **is this a full-screen view, or a reusable component placed inside a screen?**

| Signals you need a **Screen** | Signals you need a **Widget** |
|------------------------------|-------------------------------|
| It occupies the full 320×170 px display | It renders into a subrect of a screen |
| It handles `on_key` directly | It has no independent key handling |
| It's pushed onto a `NavStack` | It's composed inside another Screen |
| It has its own header + footer | It's placed in the content zone only |

If you need a **Widget**, stop here and use the `pixie-widget-authoring` skill instead.

---

## Step 1 — Load context (always, before writing any code)

Read these files to have the current ground truth in context:

1. `docs/design-system.md` — visual rules, tone, layout constraints
2. `pixie/tokens.py` — all color and size tokens
3. `pixie/screen.py` — the `Screen` protocol definition
4. `pixie/theme_provider.py` — `ThemeProvider` protocol and `MockThemeProvider`
5. `pixie/widgets/__init__.py` — available widgets
6. `pixie/screens/rich_output_screen.py` — paginated layout helper (if needed)

Do not skip any of these. They are the authoring baseline.

---

## Step 2 — Plan the screen

Before any code, answer these questions:

1. **Module name**: What will `module_name` return? (Shown in the status bar — short, ALL-CAPS, ≤ 12 chars.)
2. **Layout**: Header / content / footer — what goes in each zone?
3. **Output type**: What kind of data? Use the widget decision table in Step 3.
4. **Interaction**: Are there focusable elements? Use `FocusRing`.
5. **Key map**: Which keys does this screen handle? Plan `on_key` and the `render_key_hints()` footer.
6. **Keyboard-optional**: Does this screen work with web buttons only (no physical keyboard)? It must — see Step 6.

Write a 4-line mental model:
```
Screen: <name>
module_name: <ALL-CAPS label>
Output: <metric cards | table | chart | text | paginated>
Keys: <UP/DOWN scroll | OK confirm | BACK exit | ...>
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
| Authorization gate | `WarningScreen` (from `pixie.screens.warning_screen`) |
| Form with key-value fields + action button | `FormScreenBase` |
| Scrollable text output | `OutputScreen` |
| Custom drawing that no widget covers | `Canvas` painter — **only when no widget fits** |
| Tool-specific, unreusable layout | inline `render()` — still use tokens, no direct `draw.*` |

**Rule:** If your layout matches a widget, use it. Never re-implement what already exists.

---

## Step 4 — The Screen protocol contract

Every pixie screen must satisfy the `Screen` protocol:

```python
# pixie/screen.py — what the protocol expects
class Screen(Protocol):
    @property
    def module_name(self) -> str: ...               # shown in status bar
    def render(self, draw: RenderTarget, img: Image.Image, theme: ThemeProvider) -> None: ...
    def on_key(self, key: str) -> str | None: ...   # returns "BACK" to pop, None otherwise
```

**Critical differences from the old flint.ui contract:**

| Old (`flint.ui`) | New (`pixie`) |
|------------------|---------------|
| `render(self, draw, img, theme=None)` | `render(self, draw: RenderTarget, img, theme: ThemeProvider)` |
| `theme or Theme()` at top of render | `theme` is always a `ThemeProvider` — never `None` |
| `on_key(self, ctx, key)` | `on_key(self, key: str)` — no ctx |
| Imports from `flint.ui.*` | **No `flint` imports** — pixie kit is `flint`-free |

---

## Step 5 — No flint imports rule (enforced)

Pixie is a portable kit. Screens and widgets in `pixie/` must **never** import from `flint.*`.

**Allowed imports inside `pixie/`:**

```python
from pixie.tokens import ...      # color/size tokens
from pixie.font import load_font  # font loader
from pixie.render_target import RenderTarget, ClippedDraw
from pixie.theme_provider import ThemeProvider
from pixie.key_hints import render_key_hints, HINT_H
from pixie.primitives import draw_tool_header, HEADER_H, draw_button, ...
from pixie.widgets import ...
from pixie.focus import FocusRing
from PIL import Image             # PIL is allowed
```

**Forbidden inside `pixie/`:**
```python
from flint.*     # any flint import — instant rejection
import flint.*
```

If the screen lives in `tools/` or `flint/`, it may import from `flint.ui.*` (which re-exports pixie). But it must still follow the **draw-free rule** in Step 7.

---

## Step 6 — Keyboard-optional flows

Every screen must be usable without a physical keyboard (web-button baseline):

- The primary action must be reachable via **OK** (web button always available).
- Navigation must be reachable via **UP / DOWN / LEFT / RIGHT**.
- **BACK** exits the screen in all states.
- If `TAB` or `KEY1`–`KEY5` trigger secondary actions, they are **enhancements**, not the only path.
- Never gate the core flow behind a key that has no web-button equivalent.

**`on_key` implementation pattern:**

```python
def on_key(self, key: str) -> str | None:
    if key == "BACK":
        return "BACK"        # pops the screen from NavStack
    if key in ("OK", "TAB"):  # TAB is a keyboard enhancement for OK
        self._run()
        return None
    if key == "UP":
        self._scroll(-1)
        return None
    if key == "DOWN":
        self._scroll(1)
        return None
    return None
```

---

## Step 7 — Draw-free rule (tools and screens outside pixie/)

Screens in `tools/` or `flint/` must **not** call `draw.text()`, `draw.rectangle()`, `draw.line()`, `draw.ellipse()` directly. Use `Canvas` for any custom drawing:

```python
from pixie.widgets.canvas import Canvas

def render(self, draw, img, theme):
    # Use existing widgets for standard elements
    self._table.render(draw, img, (x, y, w, h))

    # Use Canvas only when no widget covers the need
    Canvas(painter=self._draw_custom_thing).render(draw, img, (x, y, w, h))

def _draw_custom_thing(self, draw, img, rect):
    x, y, w, h = rect  # local coordinates (0, 0)-based
    draw.rectangle([(0, 0), (w-1, h-1)], fill=self._color)
    draw.text((4, 4), self._label, ...)
```

This rule is enforced by `make lint` → `draw-guard` CI check. Violations cause CI failure.

**Exception:** Screens that live inside `pixie/` itself (the kit source) may call `draw.*` directly because they are the implementation, not consumers.

---

## Step 8 — Color contract

Use `ThemeProvider` attributes — never raw token tuples in screen logic:

| Element | `ThemeProvider` attribute | Raw token it replaces |
|---------|---------------------------|-----------------------|
| Screen background | `theme.bg` | `VOID` / `BG_PRIMARY` |
| Header / status bar | `theme.status_bg` | `BG_SECONDARY` / `STONE_900` |
| Separator lines | `theme.muted` | `STONE_700` |
| Primary text | `theme.fg` | `TEXT_PRIMARY` |
| Secondary / dimmed text | `theme.muted` | `TEXT_SECONDARY` / `TEXT_MUTED` |
| Accent / focus / active | `theme.accent` | `CYAN_500` / `CYAN_400` |
| Success / Warning / Error / Info | `SUCCESS` / `WARNING` / `ERROR` / `INFO` from `pixie.tokens` | semantic constants — import directly |

---

## Step 9 — Layout constants

Use these exact constants:

```python
from pixie.primitives import HEADER_H   # 18 px
from pixie.key_hints import HINT_H      # footer height (derived from font metrics); keep a 4 px pad above it

_PAD_X = 4   # horizontal padding
_PAD_Y = 2   # vertical padding
_ROW_H = 14  # table row height
```

Content area:
```python
content_top    = HEADER_H + _PAD_Y
content_bottom = img.height - HINT_H - _PAD_Y
content_left   = _PAD_X
content_right  = img.width - _PAD_X
```

---

## Step 10 — Key hints contract

```python
from pixie.key_hints import render_key_hints, HINT_H

# Always the last draw call in render()
render_key_hints(draw, img, hints=[("OK", "Run"), ("ESC", "Exit")], text_color=theme.muted)
```

Rules:
- **Always** call `render_key_hints()` — never draw a custom footer by hand.
- Hint count: 2–4 pairs. Bar overflows beyond 320 px.
- Key names: `OK`, `ESC`, `TAB`, `◄ ►`, `▲▼`, `▲▼◄ ►`. Never `BACK`, `F1`…`F4` or `KEY1`…`KEY5` as display labels. Never `↑ ↓ ← →` Unicode arrows.
- A screen that binds slot keys (`KEY1`…`KEY5`, the number keys 4–8) draws `render_action_bar(draw, img, labels)` **instead of** `render_key_hints` (ADR-0022).
- Descriptions: verb, title-case, ≤ 10 chars. Example: `Run`, `Exit`, `Scroll`, `Select`.

---

## Step 11 — Canonical screen template

```python
from __future__ import annotations
from typing import TYPE_CHECKING

from pixie.font import load_font
from pixie.key_hints import render_key_hints, HINT_H
from pixie.primitives import draw_tool_header, HEADER_H
from pixie.tokens import SUCCESS, WARNING, ERROR, INFO  # semantic only

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider

_PAD_X = 4
_PAD_Y = 2
_ROW_H = 14


class MyScreen:
    """One-line description."""

    @property
    def module_name(self) -> str:
        return "MY TOOL"   # ≤ 12 chars, ALL-CAPS

    def __init__(self) -> None:
        self._scroll: int = 0
        self._data: list[str] = []

    def render(self, draw: "RenderTarget", img: "Image.Image", theme: "ThemeProvider") -> None:
        w, h = img.width, img.height
        font_sm = load_font(theme.font_size_sm)

        # Background
        draw.rectangle([(0, 0), (w, h)], fill=theme.bg)

        # Header — use draw_tool_header for consistency
        draw_tool_header(img, self.module_name, theme)

        # Separator
        draw.line([(0, HEADER_H), (w, HEADER_H)], fill=theme.muted)

        # Content area
        content_top = HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y
        # ... render widgets or Canvas here ...

        # Footer — always last
        render_key_hints(draw, img, hints=[("OK", "Select"), ("ESC", "Exit")], text_color=theme.muted)

    def on_key(self, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        if key == "UP":
            self._scroll = max(0, self._scroll - 1)
        elif key == "DOWN":
            self._scroll += 1
        return None
```

---

## Step 12 — Self-audit before committing

- [ ] `module_name` property present — short, ALL-CAPS, ≤ 12 chars
- [ ] `render(self, draw, img, theme)` — no `theme=None` default; `theme` is always provided
- [ ] `on_key(self, key)` — no `ctx` parameter
- [ ] No `flint.*` imports (if in `pixie/`)
- [ ] No `draw.text()` / `draw.rectangle()` / `draw.line()` / `draw.ellipse()` directly in tool/screen outside `pixie/` — use `Canvas` or existing widgets
- [ ] Background uses `theme.bg`
- [ ] Header uses `theme.status_bg` (via `draw_tool_header` or manually)
- [ ] Separator uses `theme.muted`
- [ ] Primary text uses `theme.fg`
- [ ] Dimmed text uses `theme.muted`
- [ ] Accent uses `theme.accent`
- [ ] Fonts from `load_font(theme.font_size_*)` — never inline TTF paths
- [ ] Max 2 font sizes on screen
- [ ] Constants used for header/footer heights — no magic numbers
- [ ] Spacing is multiple of 4 px
- [ ] `render_key_hints()` is last draw call; called with `text_color=theme.muted`
- [ ] Key labels are hardware-agnostic (no `KEY1`…`KEY5`, no `↑↓←→`)
- [ ] Hint descriptions are verb, title-case, ≤ 10 chars
- [ ] Primary action reachable via OK (keyboard-optional)
- [ ] `BACK` exits in all states

---

## Step 13 — Test

Every new pixie screen needs a smoke-render test:

```python
from pixie import MockRenderTarget, MockThemeProvider

def test_my_screen_renders():
    from pixie.screens.my_screen import MyScreen
    screen = MyScreen()
    rt = MockRenderTarget()
    from PIL import Image
    img = Image.new("RGB", (320, 170))
    theme = MockThemeProvider()
    screen.render(rt, img, theme)  # must not raise
```

Then run:
```bash
make lint && make test
```

Both must pass clean before the screen is considered done.

## Translations

User-visible text is translated with gettext (`docs/i18n.md`, ADR-0042).
Write it translatable from the first draft: `tr("…")` for labels and titles,
`N_("…")` for `name`/`category`/`help_text` class attributes (inside `pixie/`
import from `pixie.i18n`), placeholders in the msgid, no concatenation of
translated pieces. Before the PR run `/i18n-sync` so the catalogs and
`flint/lint/i18n_migrated.txt` are updated.
