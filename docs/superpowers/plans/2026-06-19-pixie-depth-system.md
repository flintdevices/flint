# Pixie Depth System Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Introduce a consistent depth/shadow language across pixie — pixel-shadow on cards and interactive elements, physical-button soft key bar, and gradient header — to replace the flat aesthetic with a "flipctl-style" windowed feel.

**Architecture:** All changes are confined to `pixie/`. A private `_draw_shadow(img, xy, level)` function in `primitives.py` is the single source of depth rendering, called by `draw_card`, `draw_badge`, the new `render_key_hints`, and `ListMenuScreen`. The gradient header replaces the solid fill + separator in `draw_tool_header`. No new files needed — all changes are surgical edits to existing files.

**Tech Stack:** Python, Pillow (PIL), existing pixie token system (`pixie/tokens.py`). No new dependencies.

---

## File Map

| File | Change |
|---|---|
| `pixie/primitives.py` | Add `_draw_shadow()`; update `draw_card`, `draw_badge`, `draw_tool_header` |
| `pixie/key_hints.py` | Rewrite `render_key_hints` internal rendering (signature unchanged) |
| `pixie/screens/list_menu_screen.py` | Update selected row: `BG_ELEVATED` fill + `shadow_sm`; non-selected rows to `TEXT_SECONDARY` |
| `pixie/tests/test_depth_system.py` | New test file for all depth changes |

---

## Task 1: Add `_draw_shadow` to primitives.py

**Files:**
- Modify: `pixie/primitives.py`
- Test: `pixie/tests/test_depth_system.py` (create)

- [ ] **Step 1: Write the failing tests**

Create `pixie/tests/test_depth_system.py`:

```python
"""Tests for the pixie depth/shadow system."""
from PIL import Image, ImageDraw
from pixie.primitives import _draw_shadow


def _make_img(w=64, h=64):
    img = Image.new("RGB", (w, h), (26, 27, 40))  # BG_ELEVATED
    return img


def test_shadow_sm_right_edge_is_dark():
    """Level 1 shadow: right edge pixel is STONE_900."""
    img = _make_img()
    _draw_shadow(img, (4, 4, 30, 20), level=1)
    # right edge +1px at midpoint of bottom half
    r, g, b = img.getpixel((31, 12))
    assert (r, g, b) == (15, 16, 24)  # STONE_900


def test_shadow_sm_bottom_edge_is_dark():
    """Level 1 shadow: bottom edge pixel is STONE_900."""
    img = _make_img()
    _draw_shadow(img, (4, 4, 30, 20), level=1)
    r, g, b = img.getpixel((17, 21))
    assert (r, g, b) == (15, 16, 24)  # STONE_900


def test_shadow_sm_corner_pixel():
    """Level 1 shadow: corner pixel (x1+1, y1+1) is STONE_900."""
    img = _make_img()
    _draw_shadow(img, (4, 4, 30, 20), level=1)
    r, g, b = img.getpixel((31, 21))
    assert (r, g, b) == (15, 16, 24)  # STONE_900


def test_shadow_md_top_edge_is_illuminated():
    """Level 2 shadow: top edge is STONE_600 (illuminated face)."""
    img = _make_img()
    _draw_shadow(img, (4, 4, 30, 20), level=2)
    r, g, b = img.getpixel((17, 4))
    assert (r, g, b) == (37, 38, 56)  # STONE_600


def test_shadow_md_left_edge_is_illuminated():
    """Level 2 shadow: left edge is STONE_600."""
    img = _make_img()
    _draw_shadow(img, (4, 4, 30, 20), level=2)
    r, g, b = img.getpixel((4, 12))
    assert (r, g, b) == (37, 38, 56)  # STONE_600


def test_shadow_md_right_edge_is_shadow():
    """Level 2 shadow: right +1px is STONE_800."""
    img = _make_img()
    _draw_shadow(img, (4, 4, 30, 20), level=2)
    r, g, b = img.getpixel((31, 12))
    assert (r, g, b) == (22, 23, 34)  # STONE_800


def test_shadow_md_bottom_edge_is_shadow():
    """Level 2 shadow: bottom +1px is STONE_800."""
    img = _make_img()
    _draw_shadow(img, (4, 4, 30, 20), level=2)
    r, g, b = img.getpixel((17, 21))
    assert (r, g, b) == (22, 23, 34)  # STONE_800


def test_shadow_md_corner_pixel_is_deep():
    """Level 2 shadow: corner pixel (x1+1, y1+1) is STONE_900."""
    img = _make_img()
    _draw_shadow(img, (4, 4, 30, 20), level=2)
    r, g, b = img.getpixel((31, 21))
    assert (r, g, b) == (15, 16, 24)  # STONE_900


def test_shadow_invalid_level_raises():
    img = _make_img()
    import pytest
    with pytest.raises(ValueError):
        _draw_shadow(img, (4, 4, 30, 20), level=3)
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest pixie/tests/test_depth_system.py -v
```

Expected: `ImportError` — `_draw_shadow` does not exist yet.

- [ ] **Step 3: Implement `_draw_shadow` in `pixie/primitives.py`**

Add the following imports to the top of `pixie/primitives.py` (after the existing token imports):

```python
from pixie.tokens import (
    # existing imports already present:
    BG_ELEVATED,
    BG_SECONDARY,
    CYAN_500,
    ERROR,
    INFO,
    STONE_500,
    STONE_700,
    SUCCESS,
    TEXT_ACCENT,
    TEXT_INVERSE,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_SIZE,
    WARNING,
    # new:
    STONE_600,
    STONE_800,
    STONE_900,
)
```

Then add this function immediately after the `_alpha_color` helper (before `draw_button`):

```python
def _draw_shadow(
    img: Image.Image,
    xy: tuple[int, int, int, int],
    *,
    level: int,
) -> None:
    """Draw pixel-shadow around a bounding box.

    level=1 (shadow_sm): right+bottom +1px lines in STONE_900. Used for
    interactive elements (selected menu row, soft key buttons).

    level=2 (shadow_md): illuminated top+left border in STONE_600, shadow
    right+bottom +1px in STONE_800, corner pixel in STONE_900. Used for
    content cards/panels.
    """
    if level not in (1, 2):
        raise ValueError(f"_draw_shadow level must be 1 or 2, got {level}")

    x0, y0, x1, y1 = xy
    draw = ImageDraw.Draw(img)

    if level == 1:
        # right edge +1px
        draw.line([(x1 + 1, y0), (x1 + 1, y1)], fill=STONE_900, width=1)
        # bottom edge +1px
        draw.line([(x0, y1 + 1), (x1, y1 + 1)], fill=STONE_900, width=1)
        # corner pixel
        draw.point((x1 + 1, y1 + 1), fill=STONE_900)

    elif level == 2:
        # illuminated top face
        draw.line([(x0, y0), (x1, y0)], fill=STONE_600, width=1)
        # illuminated left face
        draw.line([(x0, y0), (x0, y1)], fill=STONE_600, width=1)
        # shadow right edge +1px
        draw.line([(x1 + 1, y0), (x1 + 1, y1)], fill=STONE_800, width=1)
        # shadow bottom edge +1px
        draw.line([(x0, y1 + 1), (x1, y1 + 1)], fill=STONE_800, width=1)
        # deep corner pixel
        draw.point((x1 + 1, y1 + 1), fill=STONE_900)
```

- [ ] **Step 4: Run tests to confirm they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest pixie/tests/test_depth_system.py -v
```

Expected: all 9 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add pixie/primitives.py pixie/tests/test_depth_system.py
git commit -m "feat(pixie): add _draw_shadow primitive (shadow_sm + shadow_md)"
```

---

## Task 2: Apply `shadow_md` to `draw_card` and `draw_badge`

**Files:**
- Modify: `pixie/primitives.py`
- Test: `pixie/tests/test_depth_system.py`

- [ ] **Step 1: Add failing tests for `draw_card` and `draw_badge` depth**

Append to `pixie/tests/test_depth_system.py`:

```python
from pixie.primitives import draw_card, draw_badge


def test_draw_card_has_illuminated_top_edge():
    """draw_card must render STONE_600 on the top edge (illuminated face)."""
    img = _make_img(64, 64)
    draw_card(img, (4, 4, 40, 30))
    r, g, b = img.getpixel((22, 4))
    assert (r, g, b) == (37, 38, 56)  # STONE_600


def test_draw_card_has_shadow_bottom_edge():
    """draw_card must render STONE_800 on bottom +1px (shadow)."""
    img = _make_img(64, 64)
    draw_card(img, (4, 4, 40, 30))
    r, g, b = img.getpixel((22, 31))
    assert (r, g, b) == (22, 23, 34)  # STONE_800


def test_draw_card_has_shadow_right_edge():
    """draw_card must render STONE_800 on right +1px (shadow)."""
    img = _make_img(64, 64)
    draw_card(img, (4, 4, 40, 30))
    r, g, b = img.getpixel((41, 17))
    assert (r, g, b) == (22, 23, 34)  # STONE_800


def test_draw_badge_has_shadow_sm():
    """draw_badge must render STONE_900 on right +1px (shadow_sm)."""
    img = _make_img(64, 64)
    draw_badge(img, (4, 4, 30, 14), "OK")
    r, g, b = img.getpixel((31, 9))
    assert (r, g, b) == (15, 16, 24)  # STONE_900
```

- [ ] **Step 2: Run new tests to confirm they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest pixie/tests/test_depth_system.py::test_draw_card_has_illuminated_top_edge pixie/tests/test_depth_system.py::test_draw_card_has_shadow_bottom_edge pixie/tests/test_depth_system.py::test_draw_card_has_shadow_right_edge pixie/tests/test_depth_system.py::test_draw_badge_has_shadow_sm -v
```

Expected: FAIL — cards currently use uniform `STONE_700` border.

- [ ] **Step 3: Update `draw_card` in `pixie/primitives.py`**

Find `draw_card` (around line 156). Replace the current border logic:

**Before:**
```python
def draw_card(
    img: Image.Image,
    xy: tuple[int, int, int, int],
    *,
    variant: str = "default",
) -> None:
    x0, y0, x1, y1 = xy

    border_specs: dict[str, tuple[int, ...]] = {
        "default": (*STONE_700, 255),
        "error":   (*ERROR,     128),
        "warning": (*WARNING,   128),
    }

    border_rgba = border_specs.get(variant, border_specs["default"])
    draw = ImageDraw.Draw(img)
    draw.rectangle([x0, y0, x1, y1], fill=BG_ELEVATED)

    if img.mode == "RGBA":
        draw.rectangle([x0, y0, x1, y1], outline=border_rgba, width=1)
    else:
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        d.rectangle([x0, y0, x1, y1], outline=border_rgba, width=1)
        blended = _blend_rgba_over_rgb(img, overlay)
        img.paste(blended)
```

**After:**
```python
def draw_card(
    img: Image.Image,
    xy: tuple[int, int, int, int],
    *,
    variant: str = "default",
) -> None:
    x0, y0, x1, y1 = xy

    # illuminated top/left accent color — variant overrides for error/warning
    accent_specs: dict[str, tuple[int, int, int]] = {
        "default": STONE_600,
        "error":   ERROR,
        "warning": WARNING,
    }
    accent = accent_specs.get(variant, STONE_600)

    draw = ImageDraw.Draw(img)
    draw.rectangle([x0, y0, x1, y1], fill=BG_ELEVATED)

    # illuminated top and left edges
    draw.line([(x0, y0), (x1, y0)], fill=accent, width=1)
    draw.line([(x0, y0), (x0, y1)], fill=accent, width=1)

    # shadow_md: right+bottom +1px in STONE_800, corner in STONE_900
    _draw_shadow(img, xy, level=2)
```

- [ ] **Step 4: Update `draw_badge` in `pixie/primitives.py`**

Find `draw_badge` (around line 107). Add `_draw_shadow` call at the end, just before the text drawing. The complete updated function:

```python
def draw_badge(
    img: Image.Image,
    xy: tuple[int, int, int, int],
    label: str,
    *,
    variant: str = "cyan",
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont | None = None,
) -> None:
    if font is None:
        font = _load_font_fn(TEXT_SIZE["xs"])

    from pixie.tokens import STONE_800, TEXT_MUTED  # local to keep top-level lean

    specs: dict[str, tuple[tuple[int, ...], tuple[int, int, int], tuple[int, int, int]]] = {
        "cyan":    ((0, 255, 204, 20),  CYAN_500,  CYAN_500),
        "success": ((0, 255, 157, 20),  SUCCESS,   SUCCESS),
        "warning": ((255, 184, 0, 20),  WARNING,   WARNING),
        "error":   ((255, 59, 92, 20),  ERROR,     ERROR),
        "muted":   (STONE_800,          TEXT_MUTED, STONE_500),
    }

    bg_color, text_c, border_c = specs.get(variant, specs["cyan"])

    x0, y0, x1, y1 = xy

    if len(bg_color) == 4 and img.mode != "RGBA":
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        d.rectangle([x0, y0, x1, y1], fill=bg_color)  # type: ignore[arg-type]
        blended = _blend_rgba_over_rgb(img, overlay)
        img.paste(blended)
        draw = ImageDraw.Draw(img)
    else:
        draw = ImageDraw.Draw(img)
        draw.rectangle([x0, y0, x1, y1], fill=bg_color)  # type: ignore[arg-type]

    draw.rectangle([x0, y0, x1, y1], outline=border_c, width=1)

    # shadow_sm: badge sits on surface, gets lift
    _draw_shadow(img, xy, level=1)

    try:
        tw = draw.textlength(label, font=font)
        th = TEXT_SIZE["xs"]
    except Exception:
        tw = len(label) * 5
        th = 8
    tx = x0 + ((x1 - x0) - tw) // 2
    ty = y0 + ((y1 - y0) - th) // 2
    draw.text((tx, ty), label, fill=text_c, font=font)
```

- [ ] **Step 5: Run all depth tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest pixie/tests/test_depth_system.py -v
```

Expected: all 13 tests PASS.

- [ ] **Step 6: Run full pixie test suite to check regressions**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest pixie/ -v
```

Expected: all pass. Fix any failures before continuing.

- [ ] **Step 7: Commit**

```bash
git add pixie/primitives.py pixie/tests/test_depth_system.py
git commit -m "feat(pixie): apply shadow_md to draw_card, shadow_sm to draw_badge"
```

---

## Task 3: Gradient header in `draw_tool_header`

**Files:**
- Modify: `pixie/primitives.py`
- Test: `pixie/tests/test_depth_system.py`

- [ ] **Step 1: Add failing tests for gradient header**

Append to `pixie/tests/test_depth_system.py`:

```python
from pixie.primitives import draw_tool_header, HEADER_H
from pixie.render_target import MockRenderTarget


def test_header_top_line_is_stone600():
    """draw_tool_header must render STONE_600 at y=0 (illuminated top edge)."""
    img = _make_img(256, 170)
    draw = MockRenderTarget(256, 170)
    draw_tool_header(draw, img, "Test")
    r, g, b = img.getpixel((128, 0))
    assert (r, g, b) == (37, 38, 56)  # STONE_600


def test_header_solid_region_is_bg_secondary():
    """Solid portion of header (y=1 to HEADER_H-7) must be BG_SECONDARY."""
    img = _make_img(256, 170)
    draw = MockRenderTarget(256, 170)
    draw_tool_header(draw, img, "Test")
    # midpoint of solid band
    r, g, b = img.getpixel((128, HEADER_H // 2))
    assert (r, g, b) == (19, 20, 31)  # BG_SECONDARY


def test_header_bottom_row_is_transparent_over_bg():
    """Bottom pixel of header band must be lighter than BG_SECONDARY (faded)."""
    img = _make_img(256, 170)
    draw = MockRenderTarget(256, 170)
    draw_tool_header(draw, img, "Test")
    # At y=HEADER_H-1 (last row of fade), pixel must be between BG and BG_SECONDARY
    r, g, b = img.getpixel((128, HEADER_H - 1))
    # The fade makes the pixel closer to BG_ELEVATED (26,27,40) than BG_SECONDARY (19,20,31)
    # Just assert it's NOT pure BG_SECONDARY (fade has happened)
    assert (r, g, b) != (19, 20, 31)
```

- [ ] **Step 2: Run new tests to confirm they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest pixie/tests/test_depth_system.py::test_header_top_line_is_stone600 pixie/tests/test_depth_system.py::test_header_solid_region_is_bg_secondary pixie/tests/test_depth_system.py::test_header_bottom_row_is_transparent_over_bg -v
```

Expected: FAIL — header currently uses solid fill with `STONE_700` separator.

- [ ] **Step 3: Update `draw_tool_header` in `pixie/primitives.py`**

Find `draw_tool_header` (around line 220). Replace its body:

```python
def draw_tool_header(
    draw: Any,
    img: "Image.Image",
    title: str,
    *,
    title_color: tuple[int, int, int] = TEXT_PRIMARY,
    bg_color: tuple[int, int, int] = BG_SECONDARY,
    sep_color: tuple[int, int, int] = STONE_700,
    breadcrumb: list[str] | None = None,
    status_text: str | None = None,
) -> int:
    """Draw header strip with gradient fade. Returns HEADER_H."""
    from pixie.font import load_display_font
    w = img.width

    # illuminated top edge (STONE_600)
    pil_draw = ImageDraw.Draw(img)
    pil_draw.line([(0, 0), (w, 0)], fill=STONE_600, width=1)

    # solid fill from y=1 to HEADER_H - 7
    fade_start = HEADER_H - 6
    pil_draw.rectangle([(0, 1), (w, fade_start)], fill=bg_color)

    # gradient fade: 6 lines from bg_color (alpha~200) down to transparent
    fade_steps = 6
    for step in range(fade_steps):
        alpha = int(200 * (1 - (step + 1) / (fade_steps + 1)))
        y = fade_start + step
        r, g, b = bg_color
        overlay_line = Image.new("RGBA", (w, 1), (r, g, b, alpha))
        # paste with alpha compositing over existing RGB pixel row
        bg_row = img.crop((0, y, w, y + 1)).convert("RGBA")
        composited = Image.alpha_composite(bg_row, overlay_line)
        img.paste(composited.convert("RGB"), (0, y))

    # title / breadcrumb text (rendered after fill so it's on top)
    if breadcrumb:
        crumb_font = load_display_font(TEXT_SIZE["xs"])
        trail = " > ".join(breadcrumb)
        draw.text((4, 3), trail, font=crumb_font, fill=title_color)
    else:
        draw.text((4, 3), title, font=_load_font_fn(TEXT_SIZE["sm"]), fill=title_color)

    if status_text:
        ann_font = _load_font_fn(TEXT_SIZE["xs"])
        try:
            aw = int(draw.textlength(status_text, font=ann_font))
        except Exception:
            aw = len(status_text) * 5
        draw.text((w - aw - 4, 3), status_text, font=ann_font, fill=TEXT_ACCENT)

    return HEADER_H
```

- [ ] **Step 4: Run all depth tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest pixie/tests/test_depth_system.py -v
```

Expected: all 16 tests PASS.

- [ ] **Step 5: Run full pixie test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest pixie/ -v
```

Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add pixie/primitives.py pixie/tests/test_depth_system.py
git commit -m "feat(pixie): gradient fade header in draw_tool_header"
```

---

## Task 4: Physical-button soft key bar

**Files:**
- Modify: `pixie/key_hints.py`
- Test: `pixie/tests/test_depth_system.py`

- [ ] **Step 1: Add failing tests for button-style key hints**

Append to `pixie/tests/test_depth_system.py`:

```python
from pixie.key_hints import render_key_hints, HINT_H


def _render_hints(hints):
    img = Image.new("RGB", (256, 170), (13, 13, 26))
    draw = MockRenderTarget(256, 170)
    render_key_hints(draw, img, hints)
    return img, draw


def test_hint_h_is_unchanged():
    """HINT_H must remain 13 to avoid layout breakage."""
    assert HINT_H == 13


def test_key_hints_renders_without_error():
    img, draw = _render_hints([("OK", "Run"), ("BACK", "Cancel")])
    # non-blank: some pixels in the footer area should differ from background
    footer_pixels = [img.getpixel((x, 160)) for x in range(10, 250, 20)]
    assert any(p != (13, 13, 26) for p in footer_pixels)


def test_key_hints_empty_list_does_not_raise():
    img, draw = _render_hints([])
    # should complete without error


def test_key_hints_three_buttons_do_not_raise():
    img, draw = _render_hints([("OK", "Run"), ("BACK", "Cancel"), ("KEY1", "Scan")])


def test_key_hints_button_area_has_elevated_bg():
    """Button boxes must be drawn with BG_ELEVATED fill (26,27,40)."""
    img, draw = _render_hints([("OK", "Run")])
    # sample pixels across footer band — at least one should be BG_ELEVATED
    footer_pixels = [img.getpixel((x, 162)) for x in range(5, 250, 5)]
    assert (26, 27, 40) in footer_pixels
```

- [ ] **Step 2: Run new tests to confirm relevant ones fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest pixie/tests/test_depth_system.py::test_key_hints_button_area_has_elevated_bg -v
```

Expected: FAIL — current implementation uses plain text, no `BG_ELEVATED` boxes.

- [ ] **Step 3: Rewrite `render_key_hints` in `pixie/key_hints.py`**

Replace the entire file content:

```python
from __future__ import annotations
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw

from pixie.font import load_font
from pixie.primitives import _draw_shadow
from pixie.tokens import (
    BG_ELEVATED,
    STONE_700,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SIZE,
)

if TYPE_CHECKING:
    from PIL import Image as ImageType
    from pixie.render_target import RenderTarget

_HINT_H = 13
HINT_H = _HINT_H

_BTN_MARGIN_TOP = 1      # px above buttons
_BTN_MARGIN_SIDE = 3     # px left/right of entire bar
_BTN_GAP = 3             # px between buttons
_BTN_PAD_X = 3           # px padding inside button, left and right of text
_DIVIDER_PAD = 2         # px between key name and divider / divider and label


def render_key_hints(
    draw: "RenderTarget",
    img: "ImageType",
    hints: list[tuple[str, str]],
    has_keyboard: bool = False,
    sep_color: tuple[int, int, int] = STONE_700,
    text_color: tuple[int, int, int] = TEXT_MUTED,
) -> None:
    """Render a footer bar with physical-button style key-action boxes.

    hints: list of (key_name, action_label) pairs, e.g. [("OK", "Run"), ("BACK", "Cancel")]
    Signature unchanged from previous implementation — sep_color and text_color
    params are accepted but sep_color is now unused (no separator line).

    Occupies the bottom _HINT_H pixels of the screen.
    """
    if not hints:
        return

    w, h = img.width, img.height
    btn_h = _HINT_H - _BTN_MARGIN_TOP  # 12px tall buttons
    y0 = h - _HINT_H + _BTN_MARGIN_TOP
    y1 = y0 + btn_h - 1

    font = load_font(TEXT_SIZE["xs"])
    pil_draw = ImageDraw.Draw(img)

    # Measure each button's required width
    btn_widths: list[int] = []
    for key_name, label in hints:
        try:
            kw = int(pil_draw.textlength(key_name, font=font))
            lw = int(pil_draw.textlength(label, font=font))
        except Exception:
            kw = len(key_name) * 5
            lw = len(label) * 5
        # key_name + divider + label + padding
        total = _BTN_PAD_X + kw + _DIVIDER_PAD + 1 + _DIVIDER_PAD + lw + _BTN_PAD_X
        btn_widths.append(total)

    n = min(len(hints), 3)  # max 3 buttons
    available = w - 2 * _BTN_MARGIN_SIDE - (n - 1) * _BTN_GAP
    # distribute evenly: all buttons get the same width (widest drives it)
    btn_w = available // n

    x = _BTN_MARGIN_SIDE
    for i, (key_name, label) in enumerate(hints[:n]):
        bx0, bx1 = x, x + btn_w - 1

        # button background
        pil_draw.rectangle([(bx0, y0), (bx1, y1)], fill=BG_ELEVATED)
        # button border
        pil_draw.rectangle([(bx0, y0), (bx1, y1)], outline=STONE_700, width=1)
        # shadow_sm
        _draw_shadow(img, (bx0, y0, bx1, y1), level=1)

        # measure key_name to place divider
        try:
            kw = int(pil_draw.textlength(key_name, font=font))
        except Exception:
            kw = len(key_name) * 5

        # key name (left of divider)
        draw.text((bx0 + _BTN_PAD_X, y0 + 2), key_name, fill=TEXT_MUTED, font=font)

        # vertical divider
        divider_x = bx0 + _BTN_PAD_X + kw + _DIVIDER_PAD
        pil_draw.line([(divider_x, y0 + 1), (divider_x, y1 - 1)], fill=STONE_700, width=1)

        # action label (right of divider)
        draw.text((divider_x + _DIVIDER_PAD, y0 + 2), label, fill=TEXT_PRIMARY, font=font)

        x += btn_w + _BTN_GAP
```

- [ ] **Step 4: Run all depth tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest pixie/tests/test_depth_system.py -v
```

Expected: all 21 tests PASS.

- [ ] **Step 5: Run full pixie test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest pixie/ -v
```

Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add pixie/key_hints.py pixie/tests/test_depth_system.py
git commit -m "feat(pixie): physical-button soft key bar in render_key_hints"
```

---

## Task 5: Depth on selected menu row in `ListMenuScreen`

**Files:**
- Modify: `pixie/screens/list_menu_screen.py`
- Test: `pixie/tests/test_depth_system.py`

- [ ] **Step 1: Add failing tests for menu row depth**

Append to `pixie/tests/test_depth_system.py`:

```python
from pixie.screens.list_menu_screen import ListMenuScreen, ListItem
from pixie import MockCapabilities, MockThemeProvider, MockStatusProvider


def _make_menu_theme():
    tp = MockThemeProvider()
    return tp.theme()


def _render_menu(items, selected_index=0):
    """Render a ListMenuScreen and return the PIL image."""
    screen = ListMenuScreen(items, on_select=lambda i: None)
    # move focus to selected_index
    for _ in range(selected_index):
        screen.on_key("DOWN")

    img = Image.new("RGB", (256, 170), (13, 13, 26))
    draw = MockRenderTarget(256, 170)
    theme = _make_menu_theme()
    screen.render(draw, img, theme)
    return img


def test_selected_row_has_bg_elevated_fill():
    """Selected menu row fill must be BG_ELEVATED (26,27,40)."""
    img = _render_menu([ListItem("Alpha"), ListItem("Beta"), ListItem("Gamma")])
    # row 0 is selected; its vertical midpoint should be BG_ELEVATED
    # row starts at status_bar_h + padding_y ~ 20px; row height ~14px
    # check a pixel in the middle of row 0
    found_elevated = any(
        img.getpixel((x, 25)) == (26, 27, 40)
        for x in range(10, 240, 10)
    )
    assert found_elevated, "Selected row must have BG_ELEVATED fill"


def test_selected_row_has_shadow_right():
    """Selected menu row must have STONE_900 shadow on right edge +1px."""
    img = _render_menu([ListItem("Alpha"), ListItem("Beta")])
    # right shadow is at x = img.width (255) or img.width-1+1
    # check the rightmost column area in the selected row's vertical band
    found_shadow = any(
        img.getpixel((254, y)) == (15, 16, 24)  # STONE_900
        for y in range(18, 40)
    )
    assert found_shadow, "Selected row must have STONE_900 shadow pixel on right"


def test_nonselected_row_text_is_secondary():
    """Non-selected rows must not be brighter than TEXT_SECONDARY (120,128,160)."""
    img = _render_menu([ListItem("Alpha"), ListItem("Beta")], selected_index=0)
    # row 1 (Beta) is not selected — its label pixels should be TEXT_SECONDARY
    # We don't pixel-sniff text precisely; just verify row 1 has no BG_ELEVATED fill
    row1_y = 38  # approximate y of second row
    has_elevated = any(
        img.getpixel((x, row1_y)) == (26, 27, 40)
        for x in range(10, 240, 10)
    )
    assert not has_elevated, "Non-selected row must not have BG_ELEVATED fill"
```

- [ ] **Step 2: Run new tests to confirm they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest pixie/tests/test_depth_system.py::test_selected_row_has_bg_elevated_fill pixie/tests/test_depth_system.py::test_selected_row_has_shadow_right pixie/tests/test_depth_system.py::test_nonselected_row_text_is_secondary -v
```

Expected: FAIL — currently selected row uses `STONE_700` fill, no shadow.

- [ ] **Step 3: Update selected row rendering in `pixie/screens/list_menu_screen.py`**

Add to the imports at the top of the file:

```python
from pixie.primitives import _draw_shadow
from pixie.tokens import BG_ELEVATED, STONE_600, TEXT_SECONDARY
```

Find the selected row block (around line 135):

```python
            if selected:
                draw.rectangle([0, y - 2, w, y + row_h - 2], fill=STONE_700)
```

Replace with:

```python
            if selected:
                row_y0 = y - 2
                row_y1 = y + row_h - 3
                # fill with BG_ELEVATED (elevated surface)
                from PIL import ImageDraw as _IDraw
                _IDraw.Draw(img).rectangle(
                    [(0, row_y0), (w - 1, row_y1)], fill=BG_ELEVATED
                )
                # illuminated top edge
                _IDraw.Draw(img).line(
                    [(0, row_y0), (w - 1, row_y0)], fill=STONE_600, width=1
                )
                # shadow_sm on right+bottom
                _draw_shadow(img, (0, row_y0, w - 1, row_y1), level=1)
```

Also update the non-selected text color. Find the label text draw call (around line 149):

```python
            label_font = bold_font if selected else font
            draw.text(
                (x, y),
                item.label.upper(),
                fill=theme.fg if selected else theme.muted,
                font=label_font,
            )
```

Change `theme.muted` to `TEXT_SECONDARY` for non-selected rows:

```python
            label_font = bold_font if selected else font
            draw.text(
                (x, y),
                item.label.upper(),
                fill=theme.fg if selected else TEXT_SECONDARY,
                font=label_font,
            )
```

- [ ] **Step 4: Run all depth tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest pixie/tests/test_depth_system.py -v
```

Expected: all tests PASS.

- [ ] **Step 5: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest pixie/ -v && FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -v
```

Expected: all pass. Fix any failures before continuing.

- [ ] **Step 6: Lint**

```bash
make lint
```

Expected: no errors.

- [ ] **Step 7: Commit**

```bash
git add pixie/screens/list_menu_screen.py pixie/tests/test_depth_system.py
git commit -m "feat(pixie): depth on selected menu row — BG_ELEVATED fill + shadow_sm"
```

---

## Task 6: Final verification

- [ ] **Step 1: Run complete test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest pixie/ tests/ -v
```

Expected: all pass.

- [ ] **Step 2: Run lint**

```bash
make lint
```

Expected: clean.

- [ ] **Step 3: Close issue #193 (superseded)**

Issue #193 proposed `gradient` as an opt-in parameter. This implementation makes gradient the default behavior. Comment on the issue:

> "Superseded by the depth system implementation — gradient header is now the default in `draw_tool_header`, not opt-in. Closing."

```bash
gh issue close 193 --repo flintdevices/flint --comment "Superseded by the depth system implementation — gradient header is now the default in draw_tool_header, not opt-in. Closing."
```

- [ ] **Step 4: Final commit if any loose files**

```bash
git status
# if clean, nothing to do; otherwise:
git add -p
git commit -m "chore(pixie): depth system cleanup"
```
