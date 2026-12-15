---
name: pixie-widget-authoring
description: Use when adding a new reusable UI component to the pixie kit — drives the Widget protocol, Canvas escape hatch rules, and reuse-before-create discipline.
---

# Pixie Widget Authoring

Build pixie widgets correctly the first time. This skill is **rigid** — complete every section before writing any code.

---

## Step 0 — Widget vs Screen decision

Before creating a widget, confirm you actually need one:

| Signals you need a **Widget** | Signals you need a **Screen** |
|-------------------------------|-------------------------------|
| It renders into a subrect of a screen | It occupies the full 320×170 px display |
| It has no independent `on_key` | It handles `on_key` directly |
| It's composed inside another screen | It's pushed onto a `NavStack` |
| It will be reused in 2+ places | It's a one-off full-screen view |

If you need a **Screen**, stop here and use the `pixie-screen-authoring` skill instead.

---

## Step 1 — Reuse before create

Check existing widgets before building a new one. Read:

1. `pixie/widgets/__init__.py` — full list of available widgets

Existing widgets:

| Widget | Use case |
|--------|----------|
| `StatCard` | Single labeled metric |
| `StatsGrid` | Up to 4 metrics in a grid |
| `Sparkline` | Time-series signal (compact) |
| `LineChart` | Time-series signal (full width) |
| `ScrollableTable` | Tabular rows, any count |
| `StringEditor` | In-place text editing |
| `Button` | Single clickable button |
| `TextInput` | Multi-char text field |
| `SelectField` | Cyclic enum field |
| `Modal` | Confirmation overlay |
| `Canvas` | Custom drawing in a clipped subrect |

**Rule:** If an existing widget covers 80% of the need, use and extend it — do not create a new one.

Only proceed if no existing widget covers the need and the new component will appear in **2 or more** distinct screens.

---

## Step 2 — Load context (always, before writing any code)

Read these files:

1. `pixie/widgets/widget.py` — the `Widget` protocol definition
2. `pixie/widgets/canvas.py` — Canvas implementation (the draw escape hatch)
3. `pixie/tokens.py` — color and size tokens
4. `pixie/render_target.py` — `RenderTarget` and `ClippedDraw` protocols
5. `pixie/theme_provider.py` — `ThemeProvider` protocol

Do not skip any of these. They are the authoring baseline.

---

## Step 3 — The Widget protocol contract

Every pixie widget must satisfy the `Widget` protocol:

```python
# pixie/widgets/widget.py — what the protocol expects
class Widget(Protocol):
    def render(
        self,
        draw: Any,           # RenderTarget (or ClippedDraw inside Canvas)
        img: Image.Image,
        rect: tuple[int, int, int, int],  # (x, y, w, h) in screen coordinates
    ) -> None: ...
```

**Rules:**
- `rect` is `(x, y, w, h)` — not `(x0, y0, x1, y1)`. Width and height, not corner coords.
- The widget must **only draw inside** the given `rect` — never outside it.
- Widgets do **not** handle key events. Keys belong to screens.
- Widgets receive `theme` as an argument if they need it — they never import the live theme.

---

## Step 4 — Canvas: the draw escape hatch

`Canvas` is the **only** sanctioned way to do custom raw drawing in a widget or in tool screens. Use it when no existing widget covers the need.

```python
from pixie.widgets.canvas import Canvas

# Canvas as a Widget — placed inside a screen's render()
canvas = Canvas(painter=self._draw_custom, bg=theme.bg)
canvas.render(draw, img, (x, y, w, h))

def _draw_custom(self, draw, img, rect):
    # draw is a ClippedDraw — coordinates are local: (0, 0) is top-left of the rect
    x, y, w, h = rect
    draw.rectangle([(0, 0), (w-1, h-1)], fill=self._fill)
    draw.text((4, 4), self._label, font=self._font, fill=self._text_color)
```

**Canvas rules:**
- The painter receives a `ClippedDraw` — all coordinates are **local** (0-based relative to the rect).
- The painter must not reference `img.width` / `img.height` for layout; use the `rect` dimensions instead.
- `bg` fills the canvas rect before calling the painter. Use `theme.bg` or `None` (transparent).
- Canvas is allowed in tool screens (`tools/`) because it wraps the raw draw calls.
- Canvas is **not** a free pass to bypass design tokens — colors and fonts still come from `theme.*` and `pixie.tokens`.

**When Canvas is NOT appropriate:**
- When `ScrollableTable`, `StatCard`, `Sparkline`, or another widget already covers the need.
- When the drawing is so tool-specific it will never be reused — just write it in a `_render_*` helper inside the tool and call it via Canvas.

---

## Step 5 — No flint imports rule

Widgets in `pixie/widgets/` must **never** import from `flint.*`.

**Allowed:**
```python
from pixie.tokens import ...
from pixie.font import load_font
from pixie.render_target import RenderTarget, ClippedDraw
from pixie.theme_provider import ThemeProvider
from PIL import Image
```

**Forbidden inside `pixie/`:**
```python
from flint.*   # any flint import
import flint.*
```

---

## Step 6 — Color contract inside widgets

Widgets receive a `ThemeProvider` (or specific color arguments) rather than accessing tokens directly. This keeps them theme-agnostic:

```python
class MyWidget:
    def __init__(self, text_color=None, bg=None):
        self._text_color = text_color  # caller passes theme.fg etc.
        self._bg = bg

    def render(self, draw, img, rect):
        x, y, w, h = rect
        if self._bg:
            draw.rectangle([(x, y), (x+w-1, y+h-1)], fill=self._bg)
        # ...
```

If the widget needs a full `ThemeProvider`, add it as a constructor argument — never import the live theme singleton.

---

## Step 7 — Canonical widget template

```python
from __future__ import annotations
from typing import TYPE_CHECKING

from pixie.font import load_font

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider


class MyWidget:
    """One-line description of what the widget displays."""

    def __init__(
        self,
        data: list[str],
        text_color: tuple[int, int, int] = (232, 234, 242),
        bg: tuple[int, int, int] | None = None,
        font_size: int = 10,
    ) -> None:
        self._data = data
        self._text_color = text_color
        self._bg = bg
        self._font_size = font_size

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        if self._bg is not None:
            draw.rectangle([(x, y), (x + w - 1, y + h - 1)], fill=self._bg)
        font = load_font(self._font_size)
        for i, item in enumerate(self._data):
            row_y = y + i * 14
            if row_y + 14 > y + h:
                break
            draw.text((x + 4, row_y + 2), item, font=font, fill=self._text_color)
```

---

## Step 8 — Export the widget

After implementing, export the widget from `pixie/widgets/__init__.py`:

```python
from pixie.widgets.my_widget import MyWidget

__all__ = [
    # ... existing exports ...
    "MyWidget",
]
```

---

## Step 9 — Self-audit before committing

- [ ] `render(self, draw, img, rect)` signature matches `Widget` protocol exactly
- [ ] `rect` is unpacked as `(x, y, w, h)` — not corner coords
- [ ] Widget only draws inside `rect` — no out-of-bounds drawing
- [ ] No `on_key` — widgets are passive
- [ ] No `flint.*` imports (if in `pixie/widgets/`)
- [ ] Colors are parameters or from `pixie.tokens` — never hardcoded RGB tuples
- [ ] Fonts from `load_font(size)` — never inline TTF paths
- [ ] Exported from `pixie/widgets/__init__.py`
- [ ] Canvas used (if needed) with local coordinates and tokens for colors

---

## Step 10 — Test

Every new widget needs a smoke-render test:

```python
from pixie import MockRenderTarget
from PIL import Image

def test_my_widget_renders():
    from pixie.widgets.my_widget import MyWidget
    widget = MyWidget(data=["item1", "item2"])
    rt = MockRenderTarget()
    img = Image.new("RGB", (320, 170))
    widget.render(rt, img, (0, 18, 320, 139))  # (x, y, w, h)
```

Then run:
```bash
make lint && make test
```

Both must pass clean before the widget is considered done.

## Translations

User-visible text is translated with gettext (`docs/i18n.md`, ADR-0042).
Write it translatable from the first draft: `tr("…")` for labels and titles,
`N_("…")` for `name`/`category`/`help_text` class attributes (inside `pixie/`
import from `pixie.i18n`), placeholders in the msgid, no concatenation of
translated pieces. Before the PR run `/i18n-sync` so the catalogs and
`flint/lint/i18n_migrated.txt` are updated.
