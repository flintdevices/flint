# Virtual Keyboard UX Improvement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add LED-style glow to the focused key and input field, and display a breadcrumb context (`Tool › Field`) in the virtual keyboard header.

**Architecture:** The glow is rendered via an RGBA overlay composited with `img.paste(overlay, mask)` per ADR-0013. The breadcrumb is propagated through an optional `context=""` parameter added to `open_text_entry`, `VirtualKeyboardScreen`, `TextInput`, and `FormScreenBase`. All changes are backward-compatible (optional parameters, default `""`).

**Tech Stack:** Python, Pillow (`PIL.Image`, `PIL.ImageDraw`), pixie widget/screen protocols.

---

## File Map

| File | Change |
|------|--------|
| `pixie/screens/virtual_keyboard_screen.py` | Add `_draw_glow` helper; apply glow to focused key and input border; add `context` param; render breadcrumb title |
| `pixie/text_entry.py` | Add `context=""` param; pass through to `VirtualKeyboardScreen` |
| `pixie/screens/form_screen_base.py` | Pass `context=self._title` to `open_text_entry` |
| `pixie/widgets/text_input.py` | Add `context: str = ""` dataclass field; pass to `open_text_entry` |
| `tools/wifi/wifi_manager.py` | Pass `context="WiFi Manager"` |
| `tools/rf/nrf24_mousejack.py` | Pass `context="MouseJack"` |
| `tools/system/file_manager.py` | Pass `context="File Manager"` |
| `tools/system/web_server_tool.py` | Pass `context="Web Server"` to both `TextInput` instances |
| `pixie/tests/test_virtual_keyboard_screen.py` | New test file (or extend existing) |

---

### Task 1: Add `context` parameter to `VirtualKeyboardScreen` and breadcrumb rendering

**Files:**
- Modify: `pixie/screens/virtual_keyboard_screen.py`
- Test: `pixie/tests/test_virtual_keyboard_screen.py`

- [ ] **Step 1: Write the failing test**

```python
# pixie/tests/test_virtual_keyboard_screen.py
from PIL import Image, ImageDraw
from pixie.screens.virtual_keyboard_screen import VirtualKeyboardScreen
from pixie.mocks import MockThemeProvider


def _render(screen):
    img = Image.new("RGB", (320, 170))
    draw = ImageDraw.Draw(img)
    screen.render(draw, img, MockThemeProvider())
    return img


def test_breadcrumb_in_header_when_context_set():
    screen = VirtualKeyboardScreen(
        title="Password",
        context="WiFi Manager",
    )
    # No assertion on pixels — just verify render() runs without error
    # and module_name is preserved
    _render(screen)
    assert screen.module_name == ""


def test_no_breadcrumb_when_context_empty():
    screen = VirtualKeyboardScreen(title="Password")
    _render(screen)  # must not raise
```

- [ ] **Step 2: Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  .venv/bin/pytest pixie/tests/test_virtual_keyboard_screen.py -v
```

Expected: `TypeError` — `__init__` does not accept `context`.

- [ ] **Step 3: Add `context` parameter and breadcrumb to `VirtualKeyboardScreen`**

In `pixie/screens/virtual_keyboard_screen.py`, update `__init__` and `render`:

```python
def __init__(
    self,
    title: str,
    initial: str = "",
    on_submit: Callable[[str], None] = lambda _: None,
    module_name: str = "",
    context: str = "",
) -> None:
    self._title = title
    self._text = initial
    self._on_submit = on_submit
    self._module_name = module_name
    self._context = context
    self._row = 0
    self._col = 0
    self._shift = False
```

In `render()`, replace the `draw_tool_header` call:

```python
display_title = f"{self._context} › {self._title}" if self._context else self._title
draw_tool_header(draw, img, display_title, title_color=t.fg, bg_color=t.status_bg)
```

- [ ] **Step 4: Run test to verify it passes**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  .venv/bin/pytest pixie/tests/test_virtual_keyboard_screen.py -v
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pixie/screens/virtual_keyboard_screen.py pixie/tests/test_virtual_keyboard_screen.py
git commit -m "feat(pixie): add context breadcrumb to VirtualKeyboardScreen"
```

---

### Task 2: Add `_draw_glow` helper and apply to focused key and input border

**Files:**
- Modify: `pixie/screens/virtual_keyboard_screen.py`
- Test: `pixie/tests/test_virtual_keyboard_screen.py`

- [ ] **Step 1: Write the failing test**

Add to `pixie/tests/test_virtual_keyboard_screen.py`:

```python
from PIL import Image as PILImage


def test_render_does_not_raise_with_focus_on_first_key():
    """Smoke test: glow overlay must not raise or corrupt the canvas."""
    screen = VirtualKeyboardScreen(title="SSID")
    img = PILImage.new("RGB", (320, 170))
    from PIL import ImageDraw as PILDraw
    draw = PILDraw.Draw(img)
    screen.render(draw, img, MockThemeProvider())
    # Canvas must still have correct dimensions after glow paste
    assert img.size == (320, 170)
```

- [ ] **Step 2: Run test to verify it passes already (smoke)**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  .venv/bin/pytest pixie/tests/test_virtual_keyboard_screen.py::test_render_does_not_raise_with_focus_on_first_key -v
```

This test passes before the glow is added — it's a regression guard. Confirm it passes, then continue.

- [ ] **Step 3: Add `_draw_glow` module-level helper**

Add near the top of `pixie/screens/virtual_keyboard_screen.py`, after the imports:

```python
from PIL import Image as _PILImage
from PIL import ImageDraw as _PILDraw


def _draw_glow(
    img: _PILImage.Image,
    x: int,
    y: int,
    w: int,
    h: int,
    color_rgb: tuple[int, int, int],
    alpha: int = 60,
    spread: int = 3,
) -> None:
    overlay = _PILImage.new("RGBA", (img.width, img.height), (0, 0, 0, 0))
    gx, gy = x - spread, y - spread
    gw, gh = w + spread * 2, h + spread * 2
    _PILDraw.Draw(overlay).rectangle(
        [gx, gy, gx + gw, gy + gh],
        fill=(*color_rgb, alpha),
    )
    img.paste(overlay, (0, 0), overlay)
```

- [ ] **Step 4: Apply glow to focused key in `render()`**

In the keyboard grid loop, replace the focused key rectangle block:

```python
fill = t.accent if focused else None
outline = t.accent if focused else STONE_800   # was STONE_700
draw.rectangle([x, y, x + key_w, y + _KEY_H], fill=fill, outline=outline, width=1)
if focused:
    _draw_glow(img, x, y, key_w, _KEY_H, t.accent, alpha=60, spread=3)
```

Also update the import at the top — replace `STONE_700` with `STONE_800`:

```python
from pixie.tokens import STONE_800, TEXT_INVERSE
```

- [ ] **Step 5: Apply glow to input field border in `render()`**

Replace the input field rectangle:

```python
draw.rectangle([(4, input_y), (w - 4, input_y + input_h)], fill=None, outline=t.accent, width=1)
_draw_glow(img, 4, input_y, w - 8, input_h, t.accent, alpha=40, spread=2)
```

- [ ] **Step 6: Run all virtual keyboard tests**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  .venv/bin/pytest pixie/tests/test_virtual_keyboard_screen.py -v
```

Expected: all PASS

- [ ] **Step 7: Commit**

```bash
git add pixie/screens/virtual_keyboard_screen.py pixie/tests/test_virtual_keyboard_screen.py
git commit -m "feat(pixie): add LED glow to focused key and input border in VirtualKeyboardScreen"
```

---

### Task 3: Propagate `context` through `open_text_entry` and `FormScreenBase`

**Files:**
- Modify: `pixie/text_entry.py`
- Modify: `pixie/screens/form_screen_base.py`
- Test: `pixie/tests/test_virtual_keyboard_screen.py`

- [ ] **Step 1: Write the failing test**

Add to `pixie/tests/test_virtual_keyboard_screen.py`:

```python
from pixie.text_entry import open_text_entry


def test_open_text_entry_passes_context_to_screen():
    result = open_text_entry(
        title="SSID",
        initial="",
        on_submit=lambda v: None,
        has_keyboard=False,
        context="WiFi Manager",
    )
    assert result is not None
    kind, screen = result
    assert kind == "PUSH"
    assert screen._context == "WiFi Manager"
```

- [ ] **Step 2: Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  .venv/bin/pytest pixie/tests/test_virtual_keyboard_screen.py::test_open_text_entry_passes_context_to_screen -v
```

Expected: `TypeError` — `open_text_entry` does not accept `context`.

- [ ] **Step 3: Update `open_text_entry`**

Replace `pixie/text_entry.py` entirely:

```python
from __future__ import annotations

from typing import Callable


def open_text_entry(
    title: str,
    initial: str,
    on_submit: Callable[[str], None],
    has_keyboard: bool,
    context: str = "",
) -> tuple | None:
    """Return ("PUSH", VirtualKeyboardScreen) when no keyboard, else None.

    Callers open a StringEditor inline when None is returned.
    When a tuple is returned, propagate it up to AppShell.on_key.
    """
    if has_keyboard:
        return None
    from pixie.screens.virtual_keyboard_screen import VirtualKeyboardScreen
    return ("PUSH", VirtualKeyboardScreen(
        title=title,
        initial=initial,
        on_submit=on_submit,
        context=context,
    ))
```

- [ ] **Step 4: Update `FormScreenBase` to pass `context=self._title`**

In `pixie/screens/form_screen_base.py`, line 163, update the `open_text_entry` call:

```python
push = open_text_entry(row.label, current, _setter, self._has_keyboard, context=self._title)
```

- [ ] **Step 5: Run the test**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  .venv/bin/pytest pixie/tests/test_virtual_keyboard_screen.py -v
```

Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add pixie/text_entry.py pixie/screens/form_screen_base.py pixie/tests/test_virtual_keyboard_screen.py
git commit -m "feat(pixie): propagate context through open_text_entry and FormScreenBase"
```

---

### Task 4: Add `context` to `TextInput` widget

**Files:**
- Modify: `pixie/widgets/text_input.py`
- Test: `pixie/tests/test_virtual_keyboard_screen.py`

- [ ] **Step 1: Write the failing test**

Add to `pixie/tests/test_virtual_keyboard_screen.py`:

```python
from pixie.widgets.text_input import TextInput


def test_text_input_context_forwarded_to_virtual_keyboard():
    field = TextInput(label="PASSWORD", value="", context="Web Server")
    result = field.on_key("OK", has_keyboard=False)
    assert result is not None
    kind, screen = result
    assert kind == "PUSH"
    assert screen._context == "Web Server"
```

- [ ] **Step 2: Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  .venv/bin/pytest pixie/tests/test_virtual_keyboard_screen.py::test_text_input_context_forwarded_to_virtual_keyboard -v
```

Expected: `TypeError` — `TextInput` does not accept `context`.

- [ ] **Step 3: Add `context` field to `TextInput`**

`TextInput` is a `@dataclass`. Add `context: str = ""` field and pass it in `on_key`:

```python
@dataclass
class TextInput:
    """Single-line text field with dual-mode editing."""
    label: str
    value: str = ""
    mask: bool = False
    context: str = ""
    _editor: StringEditor | None = field(default=None, init=False, repr=False)
```

In `on_key`, update the `open_text_entry` call:

```python
push = open_text_entry(
    self.label, self.value,
    lambda v: setattr(self, "value", v),
    has_keyboard,
    context=self.context,
)
```

- [ ] **Step 4: Run test**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  .venv/bin/pytest pixie/tests/test_virtual_keyboard_screen.py -v
```

Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add pixie/widgets/text_input.py pixie/tests/test_virtual_keyboard_screen.py
git commit -m "feat(pixie): add context field to TextInput widget"
```

---

### Task 5: Update tool callers

**Files:**
- Modify: `tools/wifi/wifi_manager.py`
- Modify: `tools/rf/nrf24_mousejack.py`
- Modify: `tools/system/file_manager.py`
- Modify: `tools/system/web_server_tool.py`

No new tests needed — the existing tool tests cover these callers. All changes are single-line additions of `context=`.

- [ ] **Step 1: Update `wifi_manager.py`**

Find the `open_text_entry` call (around `self._pending_push = open_text_entry(...)`):

```python
self._pending_push = open_text_entry(
    "Password", "", _on_pw, ctx.capabilities.has_keyboard, context="WiFi Manager",
)
```

- [ ] **Step 2: Update `nrf24_mousejack.py`**

```python
push = open_text_entry(
    "Payload", "",
    self._do_inject,
    ctx.capabilities.has_keyboard,
    context="MouseJack",
)
```

- [ ] **Step 3: Update `file_manager.py`**

Find the `open_text_entry` call for `"New Folder"`:

```python
push = open_text_entry(
    "New Folder", "",
    ...,  # existing callback unchanged
    ctx.capabilities.has_keyboard,
    context="File Manager",
)
```

- [ ] **Step 4: Update `web_server_tool.py`**

```python
self._inp_user = TextInput(label="USERNAME", value="", context="Web Server")
self._inp_pass = TextInput(label="PASSWORD", value="", mask=True, context="Web Server")
```

- [ ] **Step 5: Run full test suite**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  .venv/bin/pytest tests/ pixie/tests/ -q
```

Expected: all PASS, no errors.

- [ ] **Step 6: Commit**

```bash
git add tools/wifi/wifi_manager.py tools/rf/nrf24_mousejack.py \
        tools/system/file_manager.py tools/system/web_server_tool.py
git commit -m "feat(tools): pass context to open_text_entry and TextInput in all callers"
```

---

### Task 6: ui-review and fixes

**Files:**
- Modify: `pixie/screens/virtual_keyboard_screen.py` (if issues found)

- [ ] **Step 1: Run ui-review skill on `VirtualKeyboardScreen`**

Invoke the `ui-review` skill targeted at `pixie/screens/virtual_keyboard_screen.py`.

- [ ] **Step 2: Fix every issue raised**

Apply all fixes reported by ui-review to `pixie/screens/virtual_keyboard_screen.py`.

- [ ] **Step 3: Re-run tests after fixes**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  .venv/bin/pytest pixie/tests/test_virtual_keyboard_screen.py -v
```

Expected: all PASS

- [ ] **Step 4: Commit fixes**

```bash
git add pixie/screens/virtual_keyboard_screen.py
git commit -m "fix(pixie): apply ui-review corrections to VirtualKeyboardScreen"
```

---

### Task 7: Final verification gates

- [ ] **Step 1: Run lint**

```bash
.venv/bin/ruff check pixie/screens/virtual_keyboard_screen.py \
  pixie/text_entry.py pixie/screens/form_screen_base.py \
  pixie/widgets/text_input.py \
  tools/wifi/wifi_manager.py tools/rf/nrf24_mousejack.py \
  tools/system/file_manager.py tools/system/web_server_tool.py
```

Expected: `All checks passed!`

- [ ] **Step 2: Run mypy**

```bash
.venv/bin/mypy pixie/screens/virtual_keyboard_screen.py \
  pixie/text_entry.py pixie/widgets/text_input.py \
  --ignore-missing-imports
```

Expected: `Success: no issues found`

- [ ] **Step 3: Run full pixie test suite**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  .venv/bin/pytest pixie/tests/ -q
```

Expected: all PASS

- [ ] **Step 4: Run full project test suite**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  .venv/bin/pytest tests/ pixie/tests/ -q
```

Expected: all PASS

- [ ] **Step 5: Commit if any gate required fixes**

```bash
git add -p
git commit -m "fix(pixie): resolve lint/type issues in virtual keyboard UX changes"
```
