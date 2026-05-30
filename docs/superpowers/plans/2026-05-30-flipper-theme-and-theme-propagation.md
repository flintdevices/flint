# Flipper Theme & Automatic Theme Propagation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a "flipper" amber-on-dark theme and wire `ctx.theme` so all screens and tools receive the active theme automatically.

**Architecture:** `ctx.theme` becomes the single source of truth for the active theme; `AppShell` sets it on init and reload; `ToolScreen` forwards it to `tool.render()`; `ParamScreen` and `OutputScreen` already accept `theme` so no changes needed there — only their callers must pass `ctx.theme`.

**Tech Stack:** Python, PIL/Pillow, pytest, existing `flint.ui.theme.Theme` dataclass, `flint.core.context.FlintContext`

---

## File Map

| File | Change |
|------|--------|
| `flint/display/theme.py` | Add `FLIPPER_*` color tokens |
| `flint/core/prefs.py` | Add `"flipper"` palette to `resolve_theme()` |
| `flint/core/context.py` | Add `theme: Theme` field |
| `flint/ui/app_shell.py` | Set `ctx.theme = theme` on init |
| `flint/ui/tool_screen.py` | Forward `theme` to `tool.render(draw, img, theme)` |
| `tools/system/settings.py` | Add `"flipper"` to choices; replace hardcoded colors with `theme.*` tokens |
| `tests/test_prefs.py` | Add test for `"flipper"` palette |
| `tests/test_settings_tool.py` | Update cycle-wrap test; add render-with-theme test |
| `tests/test_app_shell.py` | Add test that `ctx.theme` is set after AppShell init |

---

### Task 1: Add FLIPPER color tokens to display theme

**Files:**
- Modify: `flint/display/theme.py`
- Test: `tests/test_theme.py`

- [ ] **Step 1: Write failing test**

Add to `tests/test_theme.py`:

```python
def test_flipper_tokens_exist():
    from flint.display.theme import (
        FLIPPER_BG, FLIPPER_FG, FLIPPER_ACCENT, FLIPPER_MUTED, FLIPPER_STATUS
    )
    assert FLIPPER_BG == (18, 12, 8)
    assert FLIPPER_FG == (255, 165, 0)
    assert FLIPPER_ACCENT == (255, 200, 50)
    assert FLIPPER_MUTED == (120, 75, 10)
    assert FLIPPER_STATUS == (10, 7, 4)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd /home/marivaldo/git/flint && python -m pytest tests/test_theme.py::test_flipper_tokens_exist -v
```

Expected: `FAILED` — `ImportError: cannot import name 'FLIPPER_BG'`

- [ ] **Step 3: Add tokens to `flint/display/theme.py`**

After the `CYAN_*` block (around line 37), add:

```python
FLIPPER_BG     = (18,  12,  8)
FLIPPER_FG     = (255, 165,  0)
FLIPPER_ACCENT = (255, 200, 50)
FLIPPER_MUTED  = (120,  75, 10)
FLIPPER_STATUS = (10,   7,  4)
```

- [ ] **Step 4: Run test to verify it passes**

```bash
python -m pytest tests/test_theme.py::test_flipper_tokens_exist -v
```

Expected: `PASSED`

- [ ] **Step 5: Commit**

```bash
git add flint/display/theme.py tests/test_theme.py
git commit -m "feat(theme): add FLIPPER color tokens"
```

---

### Task 2: Add "flipper" palette to `Prefs.resolve_theme()`

**Files:**
- Modify: `flint/core/prefs.py`
- Test: `tests/test_prefs.py`

- [ ] **Step 1: Write failing test**

Add to `tests/test_prefs.py`:

```python
def test_resolve_theme_flipper():
    from flint.display.theme import FLIPPER_BG, FLIPPER_FG, FLIPPER_ACCENT
    t = Prefs(theme="flipper").resolve_theme()
    assert t.bg == FLIPPER_BG
    assert t.fg == FLIPPER_FG
    assert t.accent == FLIPPER_ACCENT
```

- [ ] **Step 2: Run test to verify it fails**

```bash
python -m pytest tests/test_prefs.py::test_resolve_theme_flipper -v
```

Expected: `FAILED` — flipper palette falls back to dark-cyan, so `t.bg` will be `BG_PRIMARY` not `FLIPPER_BG`

- [ ] **Step 3: Add "flipper" palette to `flint/core/prefs.py`**

In `resolve_theme()`, update the imports and palettes dict:

```python
from flint.display.theme import (
    BG_PRIMARY, TEXT_PRIMARY, CYAN_500, SUCCESS,
    STONE_050, VOID, CYAN_700, TEXT_MUTED, STONE_900,
    FLIPPER_BG, FLIPPER_FG, FLIPPER_ACCENT, FLIPPER_MUTED, FLIPPER_STATUS,
)

palettes = {
    "dark-cyan": dict(
        bg=BG_PRIMARY, fg=TEXT_PRIMARY, accent=CYAN_500,
        muted=TEXT_MUTED, status_bg=STONE_900,
    ),
    "dark-green": dict(
        bg=BG_PRIMARY, fg=TEXT_PRIMARY, accent=SUCCESS,
        muted=TEXT_MUTED, status_bg=STONE_900,
    ),
    "light": dict(
        bg=STONE_050, fg=VOID, accent=CYAN_700,
        muted=(100, 100, 120), status_bg=(190, 194, 210),
    ),
    "flipper": dict(
        bg=FLIPPER_BG, fg=FLIPPER_FG, accent=FLIPPER_ACCENT,
        muted=FLIPPER_MUTED, status_bg=FLIPPER_STATUS,
    ),
}
```

- [ ] **Step 4: Run test to verify it passes**

```bash
python -m pytest tests/test_prefs.py::test_resolve_theme_flipper -v
```

Expected: `PASSED`

- [ ] **Step 5: Run full prefs suite**

```bash
python -m pytest tests/test_prefs.py -v
```

Expected: all pass

- [ ] **Step 6: Commit**

```bash
git add flint/core/prefs.py tests/test_prefs.py
git commit -m "feat(prefs): add flipper palette to resolve_theme"
```

---

### Task 3: Add `"flipper"` to `SettingsTool` choices

**Files:**
- Modify: `tools/system/settings.py`
- Test: `tests/test_settings_tool.py`

- [ ] **Step 1: Write failing test**

Add to `tests/test_settings_tool.py`:

```python
def test_right_cycles_through_flipper():
    tool = _tool(theme="light")
    tool.on_key(MagicMock(), "RIGHT")
    assert tool._prefs.theme == "flipper"

def test_right_wraps_after_flipper():
    tool = _tool(theme="flipper")
    tool.on_key(MagicMock(), "RIGHT")
    assert tool._prefs.theme == "dark-cyan"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_settings_tool.py::test_right_cycles_through_flipper tests/test_settings_tool.py::test_right_wraps_after_flipper -v
```

Expected: `FAILED` — `"flipper"` is not in `_THEME_CHOICES`

- [ ] **Step 3: Add `"flipper"` to `_THEME_CHOICES` in `tools/system/settings.py`**

```python
_THEME_CHOICES = ["dark-cyan", "dark-green", "light", "flipper"]
```

- [ ] **Step 4: Update the existing wrap test** — the old `test_right_cycles_theme_wraps` assumed `"light"` wraps back to `"dark-cyan"`. It now wraps to `"flipper"` first. Update it:

```python
def test_right_cycles_theme_wraps():
    tool = _tool(theme="flipper")
    tool.on_key(MagicMock(), "RIGHT")
    assert tool._prefs.theme == "dark-cyan"
```

- [ ] **Step 5: Run tests to verify they pass**

```bash
python -m pytest tests/test_settings_tool.py -v
```

Expected: all pass

- [ ] **Step 6: Commit**

```bash
git add tools/system/settings.py tests/test_settings_tool.py
git commit -m "feat(settings): add flipper to theme choices"
```

---

### Task 4: Add `theme` field to `FlintContext`

**Files:**
- Modify: `flint/core/context.py`
- Test: `tests/test_app_shell.py`

- [ ] **Step 1: Write failing test**

Add to `tests/test_app_shell.py`:

```python
def test_ctx_has_theme_field(ctx):
    from flint.ui.theme import Theme
    assert hasattr(ctx, "theme")
    assert isinstance(ctx.theme, Theme)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
python -m pytest tests/test_app_shell.py::test_ctx_has_theme_field -v
```

Expected: `FAILED` — `FlintContext` has no attribute `theme`

- [ ] **Step 3: Add `theme` field to `flint/core/context.py`**

```python
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from flint.hal.base import FlintHAL
    from flint.hal.capabilities import DeviceCapabilities
    from flint.input.remote_input import RemoteInput
    from flint.web.screen_cast import ScreenCast
    from flint.ui.theme import Theme as ThemeType


@dataclass
class FlintContext:
    hal: "FlintHAL"
    tool_id: str = ""
    _extra: dict = field(default_factory=dict)
    screen_cast: Optional["ScreenCast"] = None
    remote_input: Optional["RemoteInput"] = None
    theme: "ThemeType" = field(default_factory=lambda: _default_theme())

    @property
    def capabilities(self) -> "DeviceCapabilities":
        return self.hal.capabilities()


def _default_theme() -> "ThemeType":
    from flint.ui.theme import Theme
    return Theme()
```

- [ ] **Step 4: Run test to verify it passes**

```bash
python -m pytest tests/test_app_shell.py::test_ctx_has_theme_field -v
```

Expected: `PASSED`

- [ ] **Step 5: Run full test suite to catch regressions**

```bash
python -m pytest tests/ -v --tb=short 2>&1 | tail -30
```

Expected: all existing tests pass

- [ ] **Step 6: Commit**

```bash
git add flint/core/context.py tests/test_app_shell.py
git commit -m "feat(context): add theme field to FlintContext"
```

---

### Task 5: Wire `ctx.theme` in `AppShell`

**Files:**
- Modify: `flint/ui/app_shell.py`
- Test: `tests/test_app_shell.py`

- [ ] **Step 1: Write failing test**

Add to `tests/test_app_shell.py`:

```python
def test_app_shell_sets_ctx_theme_on_init(ctx, theme):
    stack = NavStack()
    stack.push(FakeScreen())
    shell = AppShell(stack, theme, ctx)
    assert ctx.theme is theme
```

- [ ] **Step 2: Run test to verify it fails**

```bash
python -m pytest tests/test_app_shell.py::test_app_shell_sets_ctx_theme_on_init -v
```

Expected: `FAILED` — `ctx.theme` is default `Theme()`, not the injected `theme` instance

- [ ] **Step 3: Set `ctx.theme` in `AppShell.__init__`**

In `flint/ui/app_shell.py`, add one line in `__init__` after `self._ctx = ctx`:

```python
def __init__(self, stack: "NavStack", theme: "Theme", ctx: "FlintContext") -> None:
    self._stack = stack
    self._theme = theme
    self._ctx = ctx
    ctx.theme = theme  # wire active theme into context
    self._status_bar = StatusBar()
```

- [ ] **Step 4: Run test to verify it passes**

```bash
python -m pytest tests/test_app_shell.py::test_app_shell_sets_ctx_theme_on_init -v
```

Expected: `PASSED`

- [ ] **Step 5: Run full app shell suite**

```bash
python -m pytest tests/test_app_shell.py -v
```

Expected: all pass

- [ ] **Step 6: Commit**

```bash
git add flint/ui/app_shell.py tests/test_app_shell.py
git commit -m "feat(shell): wire ctx.theme in AppShell.__init__"
```

---

### Task 6: Forward `theme` from `ToolScreen` to `tool.render()`

**Files:**
- Modify: `flint/ui/tool_screen.py`
- Test: `tests/test_app_shell.py`

- [ ] **Step 1: Write failing test**

Add to `tests/test_app_shell.py`:

```python
def test_tool_screen_passes_theme_to_tool_render(ctx, theme):
    from flint.ui.tool_screen import ToolScreen
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    from PIL import Image
    from unittest.mock import MagicMock
    from flint.core.tool import flint_tool

    received = {}

    @flint_tool
    class _ThemeSpy:
        id = "theme_spy"
        name = "Theme Spy"
        category = "Test"
        icon = None
        def init(self, ctx): pass
        def deinit(self, ctx): pass
        def render(self, draw, img, theme=None):
            received["theme"] = theme
        def on_key(self, ctx, key): return None

    ctx.theme = theme
    ts = ToolScreen(_ThemeSpy(), ctx)
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    ts.render(draw, img, theme)
    assert received.get("theme") is theme
```

- [ ] **Step 2: Run test to verify it fails**

```bash
python -m pytest tests/test_app_shell.py::test_tool_screen_passes_theme_to_tool_render -v
```

Expected: `FAILED` — `received["theme"]` is `None` (tool receives no theme today)

- [ ] **Step 3: Update `ToolScreen.render()` in `flint/ui/tool_screen.py`**

```python
def render(self, draw: "ScaledDraw", img: "Image.Image", theme: "Theme") -> None:
    self._tool.render(draw, img, theme)
```

- [ ] **Step 4: Run test to verify it passes**

```bash
python -m pytest tests/test_app_shell.py::test_tool_screen_passes_theme_to_tool_render -v
```

Expected: `PASSED`

- [ ] **Step 5: Run full test suite to catch regressions**

```bash
python -m pytest tests/ -v --tb=short 2>&1 | tail -40
```

Expected: all pass (tools with `render(draw, img)` — no `theme` arg — still work because Python ignores extra positional args when the caller passes them but the callee doesn't declare them... wait: this will FAIL if tools don't accept `theme`. We need to verify.)

> **Note:** Tools that declare `render(self, draw, img)` with exactly 2 parameters will raise `TypeError: render() takes 3 positional arguments but 4 were given`. The test suite will catch these. Fix them by adding `theme=None` to their signature. Search and fix all of them:

```bash
grep -rn "def render(self, draw, img):" tools/ flint/ui/screens/ --include="*.py" | grep -v __pycache__
```

For each match that is a `FlintTool` subclass, add `theme=None`:

```python
def render(self, draw, img, theme=None):
    ...
```

- [ ] **Step 6: Run full test suite again after fixes**

```bash
python -m pytest tests/ -v --tb=short 2>&1 | tail -40
```

Expected: all pass

- [ ] **Step 7: Commit**

```bash
git add flint/ui/tool_screen.py tools/ tests/test_app_shell.py
git commit -m "feat(shell): forward theme to tool.render() via ToolScreen"
```

---

### Task 7: Fix `SettingsTool.render()` to use theme tokens

**Files:**
- Modify: `tools/system/settings.py`
- Test: `tests/test_settings_tool.py`

- [ ] **Step 1: Write failing test**

Add to `tests/test_settings_tool.py`:

```python
def test_render_uses_flipper_theme_colors():
    """render() must not crash and must use theme.bg for background fill."""
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    from flint.core.prefs import Prefs
    from unittest.mock import MagicMock, patch

    tool = SettingsTool()
    with patch("tools.system.settings.PrefsStore.load", return_value=Prefs(theme="flipper")):
        ctx = MagicMock()
        ctx.theme = Prefs(theme="flipper").resolve_theme()
        tool.init(ctx)

    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    tool.render(draw, img, ctx.theme)

    from flint.display.theme import FLIPPER_BG
    # top-left pixel should be the flipper background color
    assert img.getpixel((0, 0)) == FLIPPER_BG
```

- [ ] **Step 2: Run test to verify it fails**

```bash
python -m pytest tests/test_settings_tool.py::test_render_uses_flipper_theme_colors -v
```

Expected: `FAILED` — pixel is `BG_PRIMARY` (hardcoded), not `FLIPPER_BG`

- [ ] **Step 3: Refactor `SettingsTool.render()` to accept and use `theme`**

Replace the `render` method in `tools/system/settings.py`:

```python
def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
    from flint.ui.theme import Theme as _Theme
    t = theme or _Theme()
    w, h = img.width, img.height
    font_sm = _default_font(TEXT_SIZE["sm"])

    draw.rectangle([(0, 0), (w, h)], fill=t.bg)

    # Header
    draw.rectangle([(0, 0), (w, _HEADER_H)], fill=t.status_bg)
    draw.text((_PAD_X, 4), "SETTINGS", font=font_sm, fill=t.accent)
    draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=t.muted, width=1)

    # Rows
    row_h = 22
    y = _HEADER_H + _PAD_Y + 6
    for i, field in enumerate(self._fields):
        focused = self._focus.is_focused(i)
        if focused:
            draw.rectangle([0, y - 2, w, y + row_h - 4], fill=t.muted)
        field.render(draw, img, rect=(_PAD_X, y, w - _PAD_X * 2, row_h - 4), focused=focused)
        y += row_h

    render_key_hints(
        draw, img,
        hints=[("OK", "Save"), ("◄ ►", "Change"), ("BACK", "Cancel")],
    )
```

Also remove the now-unused imports `BG_PRIMARY`, `BG_SECONDARY`, `STONE_700`, `TEXT_ACCENT` from the top of the file. Keep `TEXT_SIZE`.

- [ ] **Step 4: Run test to verify it passes**

```bash
python -m pytest tests/test_settings_tool.py::test_render_uses_flipper_theme_colors -v
```

Expected: `PASSED`

- [ ] **Step 5: Run full settings tool suite**

```bash
python -m pytest tests/test_settings_tool.py -v
```

Expected: all pass

- [ ] **Step 6: Commit**

```bash
git add tools/system/settings.py tests/test_settings_tool.py
git commit -m "feat(settings): use theme tokens in render(), drop hardcoded colors"
```

---

### Task 8: Final verification

- [ ] **Step 1: Run full test suite**

```bash
cd /home/marivaldo/git/flint && python -m pytest tests/ -v 2>&1 | tail -20
```

Expected: all tests pass, 0 failures

- [ ] **Step 2: Run lint**

```bash
make lint
```

Expected: no errors from ruff or mypy

- [ ] **Step 3: Manual smoke test — cycle all 4 themes**

```bash
make run
```

Navigate to Settings → cycle through `dark-cyan → dark-green → light → flipper` with RIGHT key. On each theme, press OK to save and verify the carousel menu updates color. Open any tool (e.g. ping) and confirm the output screen uses the same theme colors.

- [ ] **Step 4: Commit if any lint fixes were needed, otherwise done**

```bash
git add -p
git commit -m "fix(lint): address ruff/mypy findings after theme propagation"
```
