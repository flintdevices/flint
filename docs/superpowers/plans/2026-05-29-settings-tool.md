# Settings Tool & List Menu Mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a SettingsTool under `tools/system/` that persists theme palette and menu mode, plus a list-style alternative menu screen.

**Architecture:** A `PrefsStore` singleton in `flint/core/prefs.py` owns JSON persistence and theme resolution. The shell reads prefs at boot to pick the menu screen and theme; when a tool returns `"RELOAD"` the shell rebuilds the home menu with new prefs. The `SettingsTool` and `ListMenuScreen` are self-contained — no changes to the tool contract.

**Tech Stack:** Python 3.11+, PIL/Pillow, existing `SelectField`, `FocusRing`, `draw_scrollbar`, `render_key_hints` widgets.

---

## File Map

| Action | Path | Responsibility |
|--------|------|----------------|
| Create | `flint/core/prefs.py` | `Prefs` dataclass + `PrefsStore` (load/save) + `resolve_theme()` |
| Create | `flint/ui/screens/list_menu_screen.py` | Scrollable list-style menu screen |
| Create | `tools/system/settings.py` | `SettingsTool` — theme + menu mode picker |
| Modify | `flint/shell/shell.py` | Boot prefs load; RELOAD handling; list vs carousel switch |
| Modify | `flint/ui/tool_screen.py` | Propagate tool return value to AppShell |
| Modify | `flint/ui/app_shell.py` | Handle `"RELOAD"` return from tool |
| Create | `tests/test_prefs.py` | Unit tests for PrefsStore and resolve_theme |
| Create | `tests/test_list_menu_screen.py` | Unit tests for ListMenuScreen navigation |
| Create | `tests/test_settings_tool.py` | Unit tests for SettingsTool on_key and value cycling |

---

## Task 1: PrefsStore

**Files:**
- Create: `flint/core/prefs.py`
- Create: `tests/test_prefs.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_prefs.py
from __future__ import annotations
import json
import pytest
from pathlib import Path
from flint.core.prefs import Prefs, PrefsStore


def test_prefs_defaults():
    p = Prefs()
    assert p.theme == "dark-cyan"
    assert p.menu_mode == "carousel"


def test_prefsstore_load_missing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    p = PrefsStore.load()
    assert p.theme == "dark-cyan"
    assert p.menu_mode == "carousel"


def test_prefsstore_save_and_reload(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    original = Prefs(theme="dark-green", menu_mode="list")
    PrefsStore.save(original)
    loaded = PrefsStore.load()
    assert loaded.theme == "dark-green"
    assert loaded.menu_mode == "list"


def test_prefsstore_load_corrupt_file(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    (tmp_path / "prefs.json").write_text("not json")
    p = PrefsStore.load()
    assert p.theme == "dark-cyan"


def test_resolve_theme_dark_cyan():
    from flint.ui.theme import Theme
    t = Prefs(theme="dark-cyan").resolve_theme()
    assert isinstance(t, Theme)


def test_resolve_theme_dark_green():
    from flint.display.theme import SUCCESS
    t = Prefs(theme="dark-green").resolve_theme()
    assert t.accent == SUCCESS


def test_resolve_theme_light():
    from flint.display.theme import STONE_050, VOID
    t = Prefs(theme="light").resolve_theme()
    assert t.bg == STONE_050
    assert t.fg == VOID


def test_resolve_theme_unknown_falls_back():
    t = Prefs(theme="nonexistent").resolve_theme()
    from flint.display.theme import CYAN_500
    assert t.accent == CYAN_500
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_prefs.py -v
```

Expected: ImportError or AttributeError — `flint.core.prefs` doesn't exist yet.

- [ ] **Step 3: Implement `flint/core/prefs.py`**

```python
from __future__ import annotations
import json
from dataclasses import dataclass, asdict
from pathlib import Path


def _default_path() -> Path:
    return Path.home() / ".flint" / "prefs.json"


@dataclass
class Prefs:
    theme: str = "dark-cyan"
    menu_mode: str = "carousel"

    def resolve_theme(self) -> "Theme":  # type: ignore[name-defined]
        from flint.ui.theme import Theme
        from flint.display.theme import (
            BG_PRIMARY, TEXT_PRIMARY, CYAN_500, SUCCESS,
            STONE_050, VOID, CYAN_700, TEXT_MUTED, STONE_900, TEXT_SIZE, SPACE,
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
        }
        palette = palettes.get(self.theme, palettes["dark-cyan"])
        return Theme(**palette)


class PrefsStore:
    @staticmethod
    def _path() -> Path:
        return _default_path()

    @staticmethod
    def load() -> Prefs:
        path = PrefsStore._path()
        try:
            data = json.loads(path.read_text())
            return Prefs(
                theme=data.get("theme", "dark-cyan"),
                menu_mode=data.get("menu_mode", "carousel"),
            )
        except Exception:
            return Prefs()

    @staticmethod
    def save(prefs: Prefs) -> None:
        path = PrefsStore._path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(prefs), indent=2))
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/test_prefs.py -v
```

Expected: all 8 tests PASS.

- [ ] **Step 5: Lint**

```bash
make lint
```

Fix any ruff/mypy errors before continuing.

- [ ] **Step 6: Commit**

```bash
git add flint/core/prefs.py tests/test_prefs.py
git commit -m "feat(core): add PrefsStore with theme resolution and JSON persistence"
```

---

## Task 2: ListMenuScreen

**Files:**
- Create: `flint/ui/screens/list_menu_screen.py`
- Create: `tests/test_list_menu_screen.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_list_menu_screen.py
from __future__ import annotations
import pytest
from unittest.mock import MagicMock
from flint.ui.screens.list_menu_screen import ListMenuItem, ListMenuScreen


def _make_screen(n_items: int = 5) -> tuple[ListMenuScreen, list[int]]:
    selected: list[int] = []
    items = [ListMenuItem(label=f"Tool {i}", icon=None) for i in range(n_items)]
    screen = ListMenuScreen(items=items, on_select=lambda i: selected.append(i), module_name="TestCat")
    return screen, selected


def test_initial_state():
    screen, _ = _make_screen()
    assert screen.module_name == "TestCat"
    assert screen._index == 0


def test_down_moves_selection():
    screen, _ = _make_screen()
    screen.on_key("DOWN")
    assert screen._index == 1


def test_up_wraps():
    screen, _ = _make_screen()
    screen.on_key("UP")
    assert screen._index == 4  # wraps from 0 to last


def test_down_wraps():
    screen, _ = _make_screen()
    for _ in range(5):
        screen.on_key("DOWN")
    assert screen._index == 0


def test_ok_calls_on_select():
    screen, selected = _make_screen()
    screen.on_key("DOWN")
    screen.on_key("DOWN")
    screen.on_key("OK")
    assert selected == [2]


def test_back_returns_back():
    screen, _ = _make_screen()
    result = screen.on_key("BACK")
    assert result == "BACK"


def test_other_keys_return_none():
    screen, _ = _make_screen()
    assert screen.on_key("LEFT") is None


def test_render_does_not_crash():
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    from flint.ui.theme import Theme
    screen, _ = _make_screen()
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())  # must not raise
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_list_menu_screen.py -v
```

Expected: ImportError — `list_menu_screen` doesn't exist yet.

- [ ] **Step 3: Implement `flint/ui/screens/list_menu_screen.py`**

```python
from __future__ import annotations
from dataclasses import dataclass
from typing import Callable, TYPE_CHECKING

from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT, _default_font
from flint.display.theme import STONE_700
from flint.ui.focus import FocusRing
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.widgets.scrollbar import draw_scrollbar

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw
    from flint.ui.theme import Theme


@dataclass
class ListMenuItem:
    label: str
    icon: str | None = None


class ListMenuScreen:
    def __init__(
        self,
        items: list[ListMenuItem],
        on_select: Callable[[int], None],
        module_name: str = "",
    ) -> None:
        self._items = items
        self._on_select = on_select
        self._module_name = module_name
        self._focus = FocusRing(max(1, len(items)))
        self._scroll_offset = 0

    @property
    def module_name(self) -> str:
        return self._module_name

    @property
    def _index(self) -> int:
        return self._focus.index

    def on_key(self, key: str) -> str | None:
        if not self._items:
            return None
        if key == "DOWN":
            self._focus.move_next()
            self._follow_selection()
        elif key == "UP":
            self._focus.move_prev()
            self._follow_selection()
        elif key in ("OK", "ENTER"):
            self._on_select(self._focus.index)
        elif key == "BACK":
            return "BACK"
        return None

    def _follow_selection(self, visible: int = 8) -> None:
        idx = self._focus.index
        if idx < self._scroll_offset:
            self._scroll_offset = idx
        elif idx >= self._scroll_offset + visible:
            self._scroll_offset = idx - visible + 1

    def render(self, draw: "ScaledDraw", img: "Image.Image", theme: "Theme") -> None:
        row_h = theme.font_size_sm + theme.padding_y + 4
        top = theme.status_bar_h + theme.padding_y
        bottom = DISPLAY_HEIGHT - HINT_H - theme.padding_y
        content_h = bottom - top
        visible = max(1, content_h // row_h)

        self._follow_selection(visible)

        font = _default_font(theme.font_size_sm)
        icon_font = _default_font(theme.font_size_sm)

        y = top
        for rel_i in range(visible):
            abs_i = self._scroll_offset + rel_i
            if abs_i >= len(self._items):
                break
            item = self._items[abs_i]
            selected = abs_i == self._focus.index

            if selected:
                draw.rectangle([0, y - 2, DISPLAY_WIDTH, y + theme.font_size_sm + 2], fill=STONE_700)

            x = theme.padding_x
            if item.icon:
                draw.text((x, y), item.icon, fill=theme.accent if selected else theme.muted, font=icon_font)
                x += theme.font_size_sm + 4

            draw.text(
                (x, y),
                item.label,
                fill=theme.fg if selected else theme.muted,
                font=font,
            )
            y += row_h

        draw_scrollbar(
            draw,
            x=DISPLAY_WIDTH - 4,
            y_top=top,
            height=content_h,
            total=len(self._items),
            visible=visible,
            offset=self._scroll_offset,
        )

        render_key_hints(
            draw, img,
            hints=[("OK", "Open"), ("BACK", "Exit")],
        )
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/test_list_menu_screen.py -v
```

Expected: all 8 tests PASS.

- [ ] **Step 5: Lint**

```bash
make lint
```

- [ ] **Step 6: Commit**

```bash
git add flint/ui/screens/list_menu_screen.py tests/test_list_menu_screen.py
git commit -m "feat(ui): add ListMenuScreen — scrollable list-style menu alternative"
```

---

## Task 3: SettingsTool

**Files:**
- Create: `tools/system/settings.py`
- Create: `tests/test_settings_tool.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_settings_tool.py
from __future__ import annotations
import pytest
from unittest.mock import MagicMock, patch
from tools.system.settings import SettingsTool


def _tool(theme: str = "dark-cyan", menu_mode: str = "carousel") -> SettingsTool:
    from flint.core.prefs import Prefs
    tool = SettingsTool()
    with patch("tools.system.settings.PrefsStore.load", return_value=Prefs(theme=theme, menu_mode=menu_mode)):
        tool.init(MagicMock())
    return tool


def test_initial_values():
    tool = _tool(theme="dark-green", menu_mode="list")
    assert tool._prefs.theme == "dark-green"
    assert tool._prefs.menu_mode == "list"


def test_down_moves_focus():
    tool = _tool()
    tool.on_key(MagicMock(), "DOWN")
    assert tool._focus.index == 1


def test_right_cycles_theme():
    tool = _tool(theme="dark-cyan")
    tool.on_key(MagicMock(), "RIGHT")
    assert tool._prefs.theme == "dark-green"


def test_right_cycles_theme_wraps():
    tool = _tool(theme="light")
    tool.on_key(MagicMock(), "RIGHT")
    assert tool._prefs.theme == "dark-cyan"


def test_left_cycles_theme_back():
    tool = _tool(theme="dark-cyan")
    tool.on_key(MagicMock(), "LEFT")
    assert tool._prefs.theme == "light"


def test_right_on_menu_row_cycles_mode():
    tool = _tool(menu_mode="carousel")
    tool.on_key(MagicMock(), "DOWN")  # move to MENU row
    tool.on_key(MagicMock(), "RIGHT")
    assert tool._prefs.menu_mode == "list"


def test_ok_saves_and_returns_reload():
    tool = _tool()
    with patch("tools.system.settings.PrefsStore.save") as mock_save:
        result = tool.on_key(MagicMock(), "OK")
    mock_save.assert_called_once()
    assert result == "RELOAD"


def test_back_returns_back_without_saving():
    tool = _tool()
    with patch("tools.system.settings.PrefsStore.save") as mock_save:
        result = tool.on_key(MagicMock(), "BACK")
    mock_save.assert_not_called()
    assert result == "BACK"


def test_render_does_not_crash():
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    tool = _tool()
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    tool.render(draw, img)  # must not raise
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_settings_tool.py -v
```

Expected: ImportError — `tools.system.settings` doesn't exist yet.

- [ ] **Step 3: Implement `tools/system/settings.py`**

```python
from __future__ import annotations

from PIL import Image

from flint.core.prefs import Prefs, PrefsStore
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT, _default_font
from flint.display.theme import STONE_700, BG_SECONDARY, TEXT_ACCENT, TEXT_MUTED
from flint.ui.focus import FocusRing
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.widgets.select_field import SelectField

_HEADER_H = 18
_PAD_X = 6
_PAD_Y = 4

_THEME_CHOICES = ["dark-cyan", "dark-green", "light"]
_MENU_CHOICES = ["carousel", "list"]

_ROWS = ["THEME", "MENU"]


@flint_tool
class SettingsTool:
    id = "settings"
    name = "Settings"
    category = "System"
    icon = ""  # fa-gear

    def __init__(self) -> None:
        self._prefs: Prefs = Prefs()
        self._focus: FocusRing = FocusRing(len(_ROWS))
        self._fields: list[SelectField] = []

    def init(self, ctx) -> None:
        self._prefs = PrefsStore.load()
        self._focus = FocusRing(len(_ROWS))
        self._fields = [
            SelectField(label="Theme", choices=_THEME_CHOICES, value=self._prefs.theme),
            SelectField(label="Menu", choices=_MENU_CHOICES, value=self._prefs.menu_mode),
        ]

    def deinit(self, ctx) -> None:
        pass

    def on_key(self, ctx, key: str) -> str | None:
        if key == "OK":
            self._prefs = Prefs(
                theme=self._fields[0].value,
                menu_mode=self._fields[1].value,
            )
            PrefsStore.save(self._prefs)
            return "RELOAD"
        if key == "BACK":
            return "BACK"
        if self._focus.wrap(key):
            return None
        self._fields[self._focus.index].on_key(key)
        # Keep _prefs in sync for test introspection
        self._prefs = Prefs(
            theme=self._fields[0].value,
            menu_mode=self._fields[1].value,
        )
        return None

    def render(self, draw: ScaledDraw, img: Image.Image) -> None:
        w, h = img.width, img.height
        font_sm = _default_font(10)
        font_xs = _default_font(9)

        draw.rectangle([(0, 0), (w, h)], fill=(13, 13, 26))

        # Header
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=(19, 20, 31))
        draw.text((_PAD_X, 4), "SETTINGS", font=font_sm, fill=TEXT_ACCENT)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=(28, 29, 46), width=1)

        # Rows
        row_h = 22
        y = _HEADER_H + _PAD_Y + 6
        for i, field in enumerate(self._fields):
            focused = self._focus.is_focused(i)
            if focused:
                draw.rectangle([0, y - 2, w, y + row_h - 4], fill=STONE_700)
            field.render(draw, img, rect=(_PAD_X, y, w - _PAD_X * 2, row_h - 4), focused=focused)
            y += row_h

        render_key_hints(
            draw, img,
            hints=[("OK", "Save"), ("◄ ►", "Change"), ("BACK", "Cancel")],
        )
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/test_settings_tool.py -v
```

Expected: all 9 tests PASS.

- [ ] **Step 5: Lint**

```bash
make lint
```

- [ ] **Step 6: Commit**

```bash
git add tools/system/settings.py tests/test_settings_tool.py
git commit -m "feat(system): add SettingsTool for theme and menu mode preferences"
```

---

## Task 4: Shell Integration

**Files:**
- Modify: `flint/shell/shell.py`
- Modify: `flint/ui/tool_screen.py`
- Modify: `flint/ui/app_shell.py`

> No new test file — existing `make test` suite covers regressions. The RELOAD path is integration-level; covered by manual smoke test in Step 6.

- [ ] **Step 1: Propagate tool return value in `flint/ui/tool_screen.py`**

Current `on_key` discards the return value of `tool.on_key`. Change it to propagate:

```python
# flint/ui/tool_screen.py  — replace the on_key method
def on_key(self, key: str) -> str | None:
    on_key = getattr(self._tool, "on_key", None)
    if callable(on_key):
        return on_key(self._ctx, key)
    return None
```

- [ ] **Step 2: Handle `"RELOAD"` and `"BACK"` in `flint/ui/app_shell.py`**

`AppShell.on_key` currently handles `"BACK"` by popping the stack. Now it also needs to handle the return value from `top.on_key`. Replace the `on_key` method:

```python
# flint/ui/app_shell.py — replace on_key
def on_key(self, key: str) -> str | None:
    if key == "BACK" and self._stack.depth() > 1:
        screen = self._stack.pop()
        if screen is not None and hasattr(screen, "destroy"):
            screen.destroy()
        return None
    top = self._stack.top()
    if top is not None:
        result = top.on_key(key)
        if result == "BACK" and self._stack.depth() > 1:
            screen = self._stack.pop()
            if screen is not None and hasattr(screen, "destroy"):
                screen.destroy()
        elif result == "RELOAD":
            return "RELOAD"
    return None
```

- [ ] **Step 3: Update `flint/shell/shell.py` — load prefs at boot and handle RELOAD**

Replace the `Shell` class with:

```python
# flint/shell/shell.py — full file replacement
from __future__ import annotations
from typing import TYPE_CHECKING

from flint.core.prefs import PrefsStore
from flint.shell.categories import CATEGORY_ICONS
from flint.ui.app_shell import AppShell
from flint.ui.carousel import CarouselItem, CarouselScreen
from flint.ui.nav_stack import NavStack
from flint.ui.screens.list_menu_screen import ListMenuItem, ListMenuScreen
from flint.ui.tool_screen import ToolScreen

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from flint.core.registry import Registry
    from PIL import Image

RICH_UI_TOOL_IDS: frozenset[str] = frozenset({
    "ping", "mtr", "airodump_ng", "nmap", "arp_scan",
})


def _category_icon(cat: str) -> str | None:
    return CATEGORY_ICONS.get(cat)


def _tool_icon(tool_id: str, tool_icon: str | None, cat: str) -> str | None:
    if tool_icon:
        return tool_icon
    return CATEGORY_ICONS.get(cat)


def _rich_label(tool_id: str, name: str) -> str:
    if tool_id in RICH_UI_TOOL_IDS:
        return f"★ {name}"
    return name


def _build_home_carousel(
    registry: "Registry",
    stack: NavStack,
    ctx: "FlintContext",
) -> CarouselScreen:
    categories = registry.categories()

    def open_category(cat_index: int) -> None:
        cat = categories[cat_index]
        tools = [t for t in registry.all() if t.category == cat and not getattr(t, "hidden", False)]

        def open_tool(tool_index: int) -> None:
            tool = tools[tool_index]
            stack.push(ToolScreen(tool, ctx))

        items = [
            CarouselItem(
                label=_rich_label(t.id, t.name),
                icon=_tool_icon(t.id, getattr(t, "icon", None), cat),
            )
            for t in tools
        ]
        stack.push(CarouselScreen(items=items, on_select=open_tool, module_name=cat))

    items = [CarouselItem(label=cat, icon=_category_icon(cat)) for cat in categories]
    return CarouselScreen(items=items, on_select=open_category, module_name="Home")


def _build_home_list(
    registry: "Registry",
    stack: NavStack,
    ctx: "FlintContext",
) -> ListMenuScreen:
    categories = registry.categories()
    items: list[ListMenuItem] = []
    tool_refs: list = []

    for cat in categories:
        tools = [t for t in registry.all() if t.category == cat and not getattr(t, "hidden", False)]
        for t in tools:
            items.append(ListMenuItem(label=f"{cat} / {t.name}", icon=getattr(t, "icon", None)))
            tool_refs.append(t)

    def open_tool(index: int) -> None:
        stack.push(ToolScreen(tool_refs[index], ctx))

    return ListMenuScreen(items=items, on_select=open_tool, module_name="Home")


class Shell:
    def __init__(
        self,
        ctx: "FlintContext",
        registry: "Registry",
    ) -> None:
        self._ctx = ctx
        self._registry = registry
        self._app_shell = self._build(ctx, registry)
        self._running = True

    def _build(self, ctx: "FlintContext", registry: "Registry") -> AppShell:
        prefs = PrefsStore.load()
        theme = prefs.resolve_theme()
        stack = NavStack()
        if prefs.menu_mode == "list":
            stack.push(_build_home_list(registry, stack, ctx))
        else:
            stack.push(_build_home_carousel(registry, stack, ctx))
        return AppShell(stack, theme, ctx)

    def on_key(self, key: str) -> None:
        result = self._app_shell.on_key(key)
        if result == "RELOAD":
            self._app_shell = self._build(self._ctx, self._registry)

    def render(self) -> "Image.Image":
        return self._app_shell.render()

    def exit(self) -> None:
        self._running = False
```

- [ ] **Step 4: Run full test suite**

```bash
make test
```

Expected: all tests PASS. Fix any failures before continuing.

- [ ] **Step 5: Lint**

```bash
make lint
```

- [ ] **Step 6: Manual smoke test**

```bash
make run
```

Verify:
1. App starts normally in carousel mode
2. Navigate to `System → Settings`, change MENU to `list`, press OK
3. App rebuilds: home menu should now show a scrollable list
4. Navigate back to `System → Settings`, change THEME to `dark-green`, press OK
5. Accent color switches to green
6. Press BACK from settings without saving — no change applied

- [ ] **Step 7: Commit**

```bash
git add flint/ui/tool_screen.py flint/ui/app_shell.py flint/shell/shell.py
git commit -m "feat(shell): integrate PrefsStore — boot theme/menu mode and RELOAD support"
```

---

## Task 5: Implement in worktree, push to main

- [ ] **Step 1: Verify worktree setup**

If you're in a worktree, confirm you're on a feature branch:
```bash
git branch --show-current
```

- [ ] **Step 2: Run full suite one final time**

```bash
make test && make lint
```

Expected: clean pass.

- [ ] **Step 3: Push to main**

```bash
git push origin main
```

Or if on a feature branch:
```bash
git push -u origin <branch-name>
```

---

## Spec Coverage Check

| Spec section | Task |
|---|---|
| PrefsStore + JSON persistence | Task 1 |
| Theme resolution (3 palettes) | Task 1 |
| ListMenuScreen | Task 2 |
| SettingsTool (theme + menu fields) | Task 3 |
| OK saves + returns RELOAD | Task 3 |
| BACK discards + returns BACK | Task 3 |
| Shell boots with prefs | Task 4 |
| RELOAD rebuilds menu + theme | Task 4 |
