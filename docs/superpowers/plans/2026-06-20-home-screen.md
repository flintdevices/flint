# Home Screen Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a persistent home screen to flint with a clock, mascot, speech bubble (notification channel), D-pad shortcuts to configured tools, and a help overlay.

**Architecture:** A `HomeTool` (`@flint_tool`, `hidden=True`) is pushed as the NavStack root by `Shell._build()`; it receives the pre-built menu screen and pushes it on OK. A module-level `NotificationBus` in `flint/notifications.py` allows any subsystem to post a message that the home displays passively. A new `InfoPanel` pixie widget provides a generic content overlay (distinct from the confirm/cancel `Modal`).

**Tech Stack:** Python, PIL/Pillow, pixie widget kit, `@flint_tool` contract, `Prefs` dataclass + `PrefsStore`.

---

## File Map

| File | Action | Responsibility |
|------|--------|---------------|
| `flint/notifications.py` | Create | Module-level `post / latest / clear` singleton |
| `pixie/widgets/info_panel.py` | Create | Generic content overlay widget with custom painter |
| `pixie/__init__.py` | Modify | Export `InfoPanel` |
| `flint/core/prefs.py` | Modify | Add 5 new fields (4 shortcuts + `show_home`) |
| `tools/system/home.py` | Create | `HomeTool` — clock, mascot, bubble, D-pad nav |
| `tools/system/settings.py` | Modify | Add 4 shortcut `ListItem` rows |
| `flint/shell/shell.py` | Modify | Push `HomeTool` as NavStack root when `show_home` |
| `tests/test_notifications.py` | Create | Unit tests for `NotificationBus` |
| `tests/test_info_panel.py` | Create | Unit tests for `InfoPanel` |
| `tests/test_home_tool.py` | Create | Unit tests for `HomeTool` |
| `tests/test_prefs.py` | Modify | Tests for new shortcut + `show_home` fields |

---

## Task 1: NotificationBus

**Files:**
- Create: `flint/notifications.py`
- Create: `tests/test_notifications.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_notifications.py
from __future__ import annotations
import importlib
import sys


def _fresh():
    """Reload module to reset singleton state between tests."""
    if "flint.notifications" in sys.modules:
        del sys.modules["flint.notifications"]
    import flint.notifications as m
    return m


def test_latest_is_none_initially():
    m = _fresh()
    assert m.latest() is None


def test_post_stores_message():
    m = _fresh()
    m.post("src", "hello")
    assert m.latest() == "hello"


def test_post_overwrites_previous():
    m = _fresh()
    m.post("a", "first")
    m.post("b", "second")
    assert m.latest() == "second"


def test_clear_resets_to_none():
    m = _fresh()
    m.post("x", "msg")
    m.clear()
    assert m.latest() is None
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_notifications.py -v
```

Expected: `ModuleNotFoundError` or `AttributeError` — module does not exist yet.

- [ ] **Step 3: Implement `flint/notifications.py`**

```python
from __future__ import annotations

_message: str | None = None


def post(source: str, message: str) -> None:
    global _message
    _message = message


def latest() -> str | None:
    return _message


def clear() -> None:
    global _message
    _message = None
```

- [ ] **Step 4: Run tests — must pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_notifications.py -v
```

Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add flint/notifications.py tests/test_notifications.py
git commit -m "feat(notifications): add NotificationBus singleton"
```

---

## Task 2: InfoPanel widget

**Files:**
- Create: `pixie/widgets/info_panel.py`
- Modify: `pixie/__init__.py`
- Create: `tests/test_info_panel.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_info_panel.py
from __future__ import annotations
from PIL import Image
from pixie.render_target import MockRenderTarget
from pixie.widgets.info_panel import InfoPanel


def _make():
    img = Image.new("RGB", (320, 170))
    draw = MockRenderTarget(320, 170)
    return draw, img


def _panel(title="HELP", painter=None):
    if painter is None:
        painter = lambda draw, img, rect: None
    return InfoPanel(title=title, painter=painter)


def test_active_initially():
    p = _panel()
    assert p.active is True


def test_back_deactivates():
    p = _panel()
    p.on_key("BACK")
    assert p.active is False


def test_other_keys_keep_active():
    p = _panel()
    p.on_key("OK")
    assert p.active is True


def test_back_returns_true():
    p = _panel()
    assert p.on_key("BACK") is True


def test_other_key_returns_true():
    p = _panel()
    assert p.on_key("UP") is True


def test_render_does_not_crash():
    draw, img = _make()
    p = _panel()
    p.render(draw, img)


def test_painter_called_on_render():
    draw, img = _make()
    calls = []
    painter = lambda d, i, rect: calls.append(rect)
    p = InfoPanel(title="T", painter=painter)
    p.render(draw, img)
    assert len(calls) == 1
    x0, y0, x1, y1 = calls[0]
    assert x1 > x0 and y1 > y0
```

- [ ] **Step 2: Run tests — must fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_info_panel.py -v
```

Expected: `ModuleNotFoundError`.

- [ ] **Step 3: Implement `pixie/widgets/info_panel.py`**

```python
from __future__ import annotations

from typing import Callable, TYPE_CHECKING

from pixie.font import load_font
from pixie.tokens import BG_ELEVATED, STONE_600, VOID, TEXT_SIZE, CYAN_500

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider

Rect = tuple[int, int, int, int]
Painter = Callable[["RenderTarget", "Image.Image", Rect], None]


class InfoPanel:
    """Generic content overlay closed by BACK. Body drawn by a painter callback."""

    def __init__(self, title: str, painter: Painter) -> None:
        self._title = title
        self._painter = painter
        self._active = True

    @property
    def active(self) -> bool:
        return self._active

    def on_key(self, key: str) -> bool:
        if key == "BACK":
            self._active = False
        return True  # always consume

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        theme: "ThemeProvider | None" = None,
    ) -> None:
        w, h = img.width, img.height
        pad_x, pad_y = 20, 28
        x0, y0 = pad_x, pad_y
        x1, y1 = w - pad_x, h - pad_y

        accent = theme.accent if theme else CYAN_500

        draw.rectangle([0, 0, w, h], fill=VOID)
        draw.rectangle([x0, y0, x1, y1], fill=BG_ELEVATED)
        draw.rectangle([x0, y0, x1, y1], outline=STONE_600, width=1)

        font_sm = load_font(TEXT_SIZE["sm"])
        draw.text((x0 + 8, y0 + 5), self._title, fill=accent, font=font_sm)
        draw.line([(x0, y0 + 18), (x1, y0 + 18)], fill=STONE_600, width=1)

        body_rect = (x0 + 4, y0 + 22, x1 - 4, y1 - 4)
        self._painter(draw, img, body_rect)
```

- [ ] **Step 4: Export from `pixie/__init__.py`**

Add to the imports block at the top of `pixie/__init__.py`:
```python
from pixie.widgets.info_panel import InfoPanel
```

Add `"InfoPanel"` to the `__all__` list.

- [ ] **Step 5: Run tests — must pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_info_panel.py -v
```

Expected: 8 passed.

- [ ] **Step 6: Commit**

```bash
git add pixie/widgets/info_panel.py pixie/__init__.py tests/test_info_panel.py
git commit -m "feat(pixie): add InfoPanel generic content overlay widget"
```

---

## Task 3: Prefs — shortcut fields

**Files:**
- Modify: `flint/core/prefs.py`
- Modify: `tests/test_prefs.py`

- [ ] **Step 1: Write failing tests** (append to existing `tests/test_prefs.py`)

```python
def test_prefs_shortcut_defaults():
    p = Prefs()
    assert p.shortcut_up == "settings"
    assert p.shortcut_down == "file_manager"
    assert p.shortcut_left == "codegotchi"
    assert p.shortcut_right == "sysmon"
    assert p.show_home is True


def test_prefsstore_saves_and_reloads_shortcuts(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    original = Prefs(
        shortcut_up="sysmon",
        shortcut_down="settings",
        shortcut_left="file_manager",
        shortcut_right="codegotchi",
        show_home=False,
    )
    PrefsStore.save(original)
    loaded = PrefsStore.load()
    assert loaded.shortcut_up == "sysmon"
    assert loaded.shortcut_down == "settings"
    assert loaded.shortcut_left == "file_manager"
    assert loaded.shortcut_right == "codegotchi"
    assert loaded.show_home is False


def test_prefsstore_load_missing_shortcuts_uses_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    (tmp_path / "prefs.json").write_text('{"theme": "light", "menu_mode": "list"}')
    p = PrefsStore.load()
    assert p.shortcut_up == "settings"
    assert p.show_home is True
```

- [ ] **Step 2: Run new tests — must fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_prefs.py::test_prefs_shortcut_defaults tests/test_prefs.py::test_prefsstore_saves_and_reloads_shortcuts tests/test_prefs.py::test_prefsstore_load_missing_shortcuts_uses_defaults -v
```

Expected: `AttributeError: 'Prefs' object has no attribute 'shortcut_up'`.

- [ ] **Step 3: Update `flint/core/prefs.py`**

Replace the `Prefs` dataclass definition:

```python
@dataclass
class Prefs:
    theme: str = "dark-cyan"
    menu_mode: str = "carousel"
    shortcut_up: str = "settings"
    shortcut_down: str = "file_manager"
    shortcut_left: str = "codegotchi"
    shortcut_right: str = "sysmon"
    show_home: bool = True
```

Update `PrefsStore.load()` to read the new fields:

```python
    @staticmethod
    def load() -> Prefs:
        path = PrefsStore._path()
        try:
            data = json.loads(path.read_text())
            return Prefs(
                theme=data.get("theme", "dark-cyan"),
                menu_mode=data.get("menu_mode", "carousel"),
                shortcut_up=data.get("shortcut_up", "settings"),
                shortcut_down=data.get("shortcut_down", "file_manager"),
                shortcut_left=data.get("shortcut_left", "codegotchi"),
                shortcut_right=data.get("shortcut_right", "sysmon"),
                show_home=bool(data.get("show_home", True)),
            )
        except Exception:
            return Prefs()
```

(`save()` uses `asdict()` so it automatically serializes the new fields — no changes needed there.)

- [ ] **Step 4: Run all prefs tests — must pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_prefs.py -v
```

Expected: all pass (existing + 3 new).

- [ ] **Step 5: Commit**

```bash
git add flint/core/prefs.py tests/test_prefs.py
git commit -m "feat(prefs): add D-pad shortcut fields and show_home flag"
```

---

## Task 4: HomeTool

**Files:**
- Create: `tools/system/home.py`
- Create: `tests/test_home_tool.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_home_tool.py
from __future__ import annotations
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from unittest.mock import MagicMock, patch
from PIL import Image
from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
from tools.system.home import HomeTool


def _img():
    return Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))


def _ctx(shortcuts=None):
    ctx = MagicMock()
    ctx.nav = MagicMock()
    from flint.core.prefs import Prefs
    prefs = Prefs(**(shortcuts or {}))
    # Registry stub: returns tool whose .name matches tool_id
    def get_tool(tool_id):
        t = MagicMock()
        t.id = tool_id
        t.name = tool_id.replace("_", " ").title()
        return t
    ctx.registry = MagicMock()
    ctx.registry.get.side_effect = lambda tid: get_tool(tid)
    return ctx, prefs


def _tool(ctx=None, prefs=None, menu_screen=None):
    if ctx is None:
        ctx, prefs = _ctx()
    if prefs is None:
        from flint.core.prefs import Prefs
        prefs = Prefs()
    t = HomeTool(menu_screen=menu_screen or MagicMock())
    with patch("tools.system.home.PrefsStore.load", return_value=prefs):
        t.init(ctx)
    return t, ctx


def test_init_returns_fast():
    import time
    ctx, prefs = _ctx()
    t = HomeTool(menu_screen=MagicMock())
    start = time.monotonic()
    with patch("tools.system.home.PrefsStore.load", return_value=prefs):
        t.init(ctx)
    assert (time.monotonic() - start) < 0.016


def test_hidden_attribute():
    assert HomeTool.hidden is True


def test_render_does_not_crash():
    t, ctx = _tool()
    img = _img()
    draw = ScaledDraw(img)
    t.render(draw, img)


def test_ok_pushes_menu_screen():
    menu = MagicMock()
    t, ctx = _tool(menu_screen=menu)
    t.on_key(ctx, "OK")
    ctx.nav.push.assert_called_once_with(menu)


def test_back_is_noop():
    t, ctx = _tool()
    result = t.on_key(ctx, "BACK")
    assert result is None
    ctx.nav.push.assert_not_called()


def test_up_pushes_tool_screen():
    t, ctx = _tool()
    t.on_key(ctx, "UP")
    ctx.nav.push.assert_called_once()


def test_tab_activates_info_panel():
    t, ctx = _tool()
    t.on_key(ctx, "TAB")
    assert t._help_panel is not None
    assert t._help_panel.active is True


def test_deinit_is_idempotent():
    t, ctx = _tool()
    t.deinit(ctx)
    t.deinit(ctx)  # must not raise
```

- [ ] **Step 2: Run tests — must fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_home_tool.py -v
```

Expected: `ModuleNotFoundError: No module named 'tools.system.home'`.

- [ ] **Step 3: Implement `tools/system/home.py`**

```python
from __future__ import annotations

import random
import time
from typing import TYPE_CHECKING

from flint.core.prefs import PrefsStore
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import TEXT_MUTED
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import HEADER_H
from flint.ui.theme import Theme
from pixie.tokens import STONE_600
from pixie.widgets.info_panel import InfoPanel

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from pixie.screen import Screen

_FALLBACK_MESSAGES = [
    "Ready to hack!",
    "Stay stealthy.",
    "All systems go.",
    "What will you break today?",
    "Keep it legal.",
]

_MASCOT_PATH = None


def _resolve_mascot_path() -> str:
    import os
    return os.path.normpath(os.path.join(
        os.path.dirname(__file__), "..", "..", "flint", "assets", "images", "flint_mascot_pixeled.png"
    ))


def _load_mascot():
    try:
        from PIL import Image
        path = _resolve_mascot_path()
        import os
        if os.path.exists(path):
            img = Image.open(path).convert("RGBA")
            img.thumbnail((48, 48), Image.LANCZOS)
            return img
    except Exception:
        pass
    return None


@flint_tool
class HomeTool:
    id = "home"
    name = "Home"
    category = "System"
    icon = None
    hidden = True

    def __init__(self, menu_screen: "Screen") -> None:
        self._menu_screen = menu_screen
        self._mascot = None
        self._shortcut_up: str = "settings"
        self._shortcut_down: str = "file_manager"
        self._shortcut_left: str = "codegotchi"
        self._shortcut_right: str = "sysmon"
        self._help_panel: InfoPanel | None = None
        self._fallback_msg: str = random.choice(_FALLBACK_MESSAGES)

    def init(self, ctx: "FlintContext") -> None:
        prefs = PrefsStore.load()
        self._shortcut_up = prefs.shortcut_up
        self._shortcut_down = prefs.shortcut_down
        self._shortcut_left = prefs.shortcut_left
        self._shortcut_right = prefs.shortcut_right
        self._mascot = _load_mascot()
        self._help_panel = None

    def deinit(self, ctx: "FlintContext") -> None:
        self._mascot = None
        self._help_panel = None

    def _tool_name(self, ctx: "FlintContext", tool_id: str) -> str:
        try:
            tool = ctx.registry.get(tool_id)
            if tool:
                return tool.name
        except Exception:
            pass
        return "—"

    def _push_shortcut(self, ctx: "FlintContext", tool_id: str) -> None:
        try:
            tool = ctx.registry.get(tool_id)
            if tool is None:
                return
            from flint.ui.tool_screen import ToolScreen
            ctx.nav.push(ToolScreen(tool, ctx))
        except Exception:
            pass

    def on_key(self, ctx: "FlintContext", key: str) -> str | None:
        if self._help_panel and self._help_panel.active:
            self._help_panel.on_key(key)
            return None

        if key == "OK":
            ctx.nav.push(self._menu_screen)
            return None
        if key == "TAB":
            self._help_panel = InfoPanel(
                title="D-PAD SHORTCUTS",
                painter=lambda draw, img, rect: self._paint_help(draw, img, rect, ctx),
            )
            return None
        if key == "UP":
            self._push_shortcut(ctx, self._shortcut_up)
            return None
        if key == "DOWN":
            self._push_shortcut(ctx, self._shortcut_down)
            return None
        if key == "LEFT":
            self._push_shortcut(ctx, self._shortcut_left)
            return None
        if key == "RIGHT":
            self._push_shortcut(ctx, self._shortcut_right)
            return None
        if key == "BACK":
            return None
        return None

    def _paint_help(
        self,
        draw: ScaledDraw,
        img,
        rect: tuple[int, int, int, int],
        ctx: "FlintContext",
    ) -> None:
        from flint.display.config import _default_font
        from pixie.tokens import TEXT_INVERSE, CYAN_500, TEXT_MUTED
        x0, y0, x1, y1 = rect
        cx = (x0 + x1) // 2
        cy = (y0 + y1) // 2
        font = _default_font(9)

        up_name = self._tool_name(ctx, self._shortcut_up)
        down_name = self._tool_name(ctx, self._shortcut_down)
        left_name = self._tool_name(ctx, self._shortcut_left)
        right_name = self._tool_name(ctx, self._shortcut_right)

        def _label(text: str, x: int, y: int, anchor: str = "mm") -> None:
            draw.text((x, y), text, fill=TEXT_INVERSE, font=font, anchor=anchor)

        _label(f"▲ {up_name}", cx, cy - 20)
        _label(f"▼ {down_name}", cx, cy + 20)
        _label(f"◄ {left_name}", cx - 52, cy)
        _label(f"{right_name} ►", cx + 52, cy)

        draw.rectangle([cx - 16, cy - 8, cx + 16, cy + 8], fill=CYAN_500)
        draw.text((cx, cy), "OK", fill=(0, 0, 0), font=font, anchor="mm")

        draw.text((cx, y1 - 2), "[BACK] Close", fill=TEXT_MUTED, font=font, anchor="mb")

    def render(self, draw: ScaledDraw, img, theme: Theme | None = None) -> None:
        from flint import notifications
        t = theme or Theme()
        w, h = img.width, img.height

        draw.rectangle([0, 0, w, h], fill=t.bg)

        # ── Status bar ──────────────────────────────────────────────────
        font_xs = _default_font(t.font_size_xs)
        bar_h = HEADER_H
        draw.rectangle([0, 0, w, bar_h], fill=t.status_bg)
        now = time.localtime()
        date_str = time.strftime("%a, %d %b", now)
        draw.text((4, 3), "flint", fill=t.accent, font=font_xs)
        draw.text((w // 2, 3), date_str, fill=t.muted, font=font_xs, anchor="mt")

        body_top = bar_h + 2
        body_bottom = h - HINT_H - 2

        # ── Clock ───────────────────────────────────────────────────────
        font_clock = _default_font(36)
        time_str = time.strftime("%H:%M", now)
        clock_y = body_top + 6
        draw.text((w // 2, clock_y), time_str, fill=t.accent, font=font_clock, anchor="mt")

        # ── Mascot + speech bubble ──────────────────────────────────────
        mascot_y = clock_y + 44
        mascot_x = w // 4 - 24

        if self._mascot is not None:
            img.paste(self._mascot, (mascot_x, mascot_y), self._mascot)

        msg = notifications.latest() or self._fallback_msg
        if len(msg) > 28:
            msg = msg[:27] + "…"

        bx0 = mascot_x + 54
        by0 = mascot_y + 4
        bx1 = w - 8
        by1 = mascot_y + 28
        draw.rectangle([bx0, by0, bx1, by1], fill=t.status_bg, outline=t.accent, width=1)
        # Tail pointing left
        draw.polygon([(bx0, by0 + 6), (bx0, by0 + 12), (bx0 - 6, by0 + 9)], fill=t.accent)
        draw.text((bx0 + 6, by0 + 5), msg, fill=t.fg, font=font_xs)

        # ── D-pad shortcut labels ───────────────────────────────────────
        dpad_cx = w // 2
        dpad_cy = mascot_y + 52

        def _hint(txt: str, x: int, y: int, anchor: str = "mm") -> None:
            draw.text((x, y), txt, fill=t.muted, font=font_xs, anchor=anchor)

        _hint(f"▲ {self._shortcut_up.replace('_', ' ').title()}", dpad_cx, dpad_cy - 14)
        _hint(f"▼ {self._shortcut_down.replace('_', ' ').title()}", dpad_cx, dpad_cy + 14)
        _hint(f"◄ {self._shortcut_left.replace('_', ' ').title()}", dpad_cx - 60, dpad_cy)
        _hint(f"{self._shortcut_right.replace('_', ' ').title()} ►", dpad_cx + 60, dpad_cy)

        # ── Help panel overlay ──────────────────────────────────────────
        if self._help_panel and self._help_panel.active:
            self._help_panel.render(draw, img, t)

        # ── Key hints ───────────────────────────────────────────────────
        render_key_hints(draw, img, hints=[("OK", "Menu"), ("TAB", "Help")], text_color=t.muted)
```

- [ ] **Step 4: Run tests — must pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_home_tool.py -v
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add tools/system/home.py tests/test_home_tool.py
git commit -m "feat(home): add HomeTool with clock, mascot, notifications, D-pad shortcuts"
```

---

## Task 5: Shell integration

**Files:**
- Modify: `flint/shell/shell.py`

- [ ] **Step 1: Read existing `Shell._build()` (lines 137–146) to understand the push pattern**

The current flow: `stack.push(carousel_or_list)` → that becomes root.
New flow when `show_home=True`: build the menu screen, construct `HomeTool(menu_screen)`, push only the `HomeTool` `ToolScreen` as root. The home pushes the menu on OK.

- [ ] **Step 2: Update `flint/shell/shell.py`**

Add import at the top of the imports block (after existing tool-related imports):
```python
from flint.ui.tool_screen import ToolScreen
```

Replace `Shell._build()`:

```python
    def _build(self, ctx: "FlintContext", registry: "Registry") -> AppShell:
        from tools.system.home import HomeTool
        prefs = PrefsStore.load()
        theme = prefs.resolve_theme()
        stack = NavStack()
        ctx.nav = stack
        if prefs.menu_mode == "list":
            menu_screen = _build_home_list(registry, stack, ctx)
        else:
            menu_screen = _build_home_carousel(registry, stack, ctx)
        if prefs.show_home:
            home_tool = HomeTool(menu_screen=menu_screen)
            stack.push(ToolScreen(home_tool, ctx))
        else:
            stack.push(menu_screen)
        return AppShell(stack, theme, ctx)
```

- [ ] **Step 3: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -x -q
```

Expected: all pass. If `test_shell.py` fails, check that `ToolScreen` import doesn't create a circular import — if it does, move the `from flint.ui.tool_screen import ToolScreen` inside `_build()`.

- [ ] **Step 4: Commit**

```bash
git add flint/shell/shell.py
git commit -m "feat(shell): push HomeTool as NavStack root when show_home=True"
```

---

## Task 6: Settings — shortcut pickers

**Files:**
- Modify: `tools/system/settings.py`
- Modify: `tests/test_settings_tool.py`

- [ ] **Step 1: Write failing tests** (append to `tests/test_settings_tool.py`)

```python
def _tool_with_registry(shortcuts=None):
    from flint.core.prefs import Prefs
    from unittest.mock import MagicMock, patch

    tool = SettingsTool()
    ctx = MagicMock()

    # Minimal registry stub with two tools
    fake_tools = [MagicMock(id="sysmon", name="Sys Monitor"), MagicMock(id="settings", name="Settings")]
    ctx.registry.all.return_value = fake_tools

    prefs_kwargs = dict(theme="dark-cyan", menu_mode="carousel",
                        shortcut_up="settings", shortcut_down="file_manager",
                        shortcut_left="codegotchi", shortcut_right="sysmon")
    if shortcuts:
        prefs_kwargs.update(shortcuts)

    with patch("tools.system.settings.PrefsStore.load", return_value=Prefs(**prefs_kwargs)):
        tool.init(ctx)
    return tool, ctx


def test_settings_loads_shortcut_up():
    tool, _ = _tool_with_registry()
    assert tool._shortcut_up == "settings"


def test_settings_back_saves_shortcuts():
    from flint.core.prefs import Prefs
    from unittest.mock import patch
    tool, ctx = _tool_with_registry()
    with patch("tools.system.settings.PrefsStore.save") as mock_save:
        tool.on_key(ctx, "BACK")
    saved: Prefs = mock_save.call_args[0][0]
    assert saved.shortcut_up == "settings"
    assert saved.shortcut_right == "sysmon"
```

- [ ] **Step 2: Run new tests — must fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_settings_tool.py::test_settings_loads_shortcut_up tests/test_settings_tool.py::test_settings_back_saves_shortcuts -v
```

Expected: `AttributeError: 'SettingsTool' object has no attribute '_shortcut_up'`.

- [ ] **Step 3: Update `tools/system/settings.py`**

```python
from __future__ import annotations

from flint.core.prefs import Prefs, PrefsStore
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from pixie.screens.list_menu_screen import ListItem, ListMenuScreen

_THEME_CHOICES = ["dark-cyan", "dark-green", "light", "flipper"]
_MENU_CHOICES = ["carousel", "list"]
_DIR_LABELS = [
    ("shortcut_up",    "Shortcut ▲"),
    ("shortcut_down",  "Shortcut ▼"),
    ("shortcut_left",  "Shortcut ◄"),
    ("shortcut_right", "Shortcut ►"),
]


@flint_tool
class SettingsTool:
    id = "settings"
    name = "Settings"
    category = "System"
    icon = chr(0xF013)  # fa-gear

    def __init__(self) -> None:
        self._theme = _THEME_CHOICES[0]
        self._menu_mode = _MENU_CHOICES[0]
        self._shortcut_up: str = "settings"
        self._shortcut_down: str = "file_manager"
        self._shortcut_left: str = "codegotchi"
        self._shortcut_right: str = "sysmon"
        self._screen: ListMenuScreen | None = None

    def _build_screen(self, tool_choices: list[str]) -> ListMenuScreen:
        items = [
            ListItem(
                label="Theme",
                choices=_THEME_CHOICES,
                value=self._theme,
                on_change=self._on_theme_change,
            ),
            ListItem(
                label="Menu",
                choices=_MENU_CHOICES,
                value=self._menu_mode,
                on_change=self._on_menu_change,
            ),
        ]
        for attr, label in _DIR_LABELS:
            current = getattr(self, f"_{attr}")
            items.append(ListItem(
                label=label,
                choices=tool_choices,
                value=current if current in tool_choices else (tool_choices[0] if tool_choices else ""),
                on_change=lambda v, a=attr: setattr(self, f"_{a}", v),
            ))
        return ListMenuScreen(items=items, on_select=lambda i: None, module_name="Settings")

    def _on_theme_change(self, value: str) -> None:
        self._theme = value

    def _on_menu_change(self, value: str) -> None:
        self._menu_mode = value

    def init(self, ctx) -> None:
        prefs = PrefsStore.load()
        self._theme = prefs.theme
        self._menu_mode = prefs.menu_mode
        self._shortcut_up = prefs.shortcut_up
        self._shortcut_down = prefs.shortcut_down
        self._shortcut_left = prefs.shortcut_left
        self._shortcut_right = prefs.shortcut_right
        try:
            all_tools = ctx.registry.all()
            tool_choices = [t.id for t in all_tools]
        except Exception:
            tool_choices = []
        self._screen = self._build_screen(tool_choices)

    def deinit(self, ctx) -> None:
        pass

    def on_key(self, ctx, key: str) -> str | None:
        if self._screen is None:
            return None
        if key == "BACK":
            PrefsStore.save(Prefs(
                theme=self._theme,
                menu_mode=self._menu_mode,
                shortcut_up=self._shortcut_up,
                shortcut_down=self._shortcut_down,
                shortcut_left=self._shortcut_left,
                shortcut_right=self._shortcut_right,
            ))
            return "RELOAD"
        self._screen.on_key(key)
        return None

    def render(self, draw: ScaledDraw, img, theme=None) -> None:
        if self._screen is None:
            return
        from flint.ui.theme import Theme
        self._screen.render(draw, img, theme if theme is not None else Theme())
```

- [ ] **Step 4: Run all settings tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_settings_tool.py -v
```

Expected: all pass (existing + 2 new).

- [ ] **Step 5: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -x -q
```

Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add tools/system/settings.py tests/test_settings_tool.py
git commit -m "feat(settings): add D-pad shortcut pickers to Settings tool"
```

---

## Task 7: Final verification

- [ ] **Step 1: Run lint**

```bash
make lint
```

Fix any `ruff` or `mypy` errors before proceeding.

- [ ] **Step 2: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -v
```

Expected: all pass, no warnings about missing fixtures.

- [ ] **Step 3: Wire CodeGotchi to NotificationBus**

In `tools/companion/codegotchi.py`, add at the top:

```python
from flint import notifications as _notif
```

In `_resolve_state()`, after the state is determined, post a notification. Add at the end of the method, before `return`:

```python
        if _state in ("thinking", "working"):
            _notif.post("codegotchi", rt.last_tool or "Working…")
        elif _state == "happy":
            _notif.post("codegotchi", "Level up! 🎉")
```

Then run:

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -x -q
make lint
```

Expected: all pass.

- [ ] **Step 4: Final commit**

```bash
git add tools/companion/codegotchi.py
git commit -m "feat(codegotchi): post notifications to NotificationBus for home screen"
```
