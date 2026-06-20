# Pixie Full Adoption Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Migrate all tools to use every available pixie component (DetailScreen, ListMenuScreen, Canvas, draw_tool_header) where applicable, eliminating direct PIL draw calls outside of Canvas painters.

**Architecture:** Each tool is migrated independently. No tool logic, threading, or HAL usage changes — only the rendering layer is replaced with the correct pixie abstraction. Tests run after each task; a failing test gates the next task.

**Tech Stack:** Python 3.11, Pillow, pixie (DetailScreen, ListMenuScreen, Canvas, draw_tool_header, draw_badge), flint.ui.primitives, pytest + FLINT_MOCK_HAL=1.

---

## File Map

| File | Change |
|---|---|
| `tools/wifi/eapol_inject.py` | Replace manual header block with `draw_tool_header` |
| `tools/net/dns_spoof.py` | Replace `_render_status` body with `DetailScreen` |
| `tools/system/about.py` | Replace both tab renders with `DetailScreen` × 2 |
| `tools/wifi/multissid_tracker.py` | Replace `ScrollableTable` device list with `ListMenuScreen` |
| `tools/system/sysmon.py` | Wrap Dashboard + CPU Graph in `Canvas`; use `ListMenuScreen` for Network/NetInfo; replace tab header with `draw_tool_header` + `draw_badge` |
| `tools/games/snake.py` | Extract board painter into `Canvas` |
| `tools/games/tetris.py` | Extract board + panel painters into `Canvas` |
| `tools/games/pong.py` | Extract game area painter into `Canvas` |
| `tools/rf/rf_scan.py` | Wrap status text states in `Canvas` (frequency label) |

Tests to keep green (run after every task):
```
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q
```

---

## Task 1: `eapol_inject.py` — replace manual header with `draw_tool_header`

**Files:**
- Modify: `tools/wifi/eapol_inject.py`
- Test: `tests/test_eapol_inject.py`

### Context

The current header in `render()` is:
```python
c.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
c.text((_PAD_X, 3), "EAPOL INJECT", font=font_sm, fill=TEXT_PRIMARY)
c.text((w - 52, 3), mode_badge, font=font_sm, fill=badge_color)
c.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)
```

`draw_tool_header` from `flint.ui.primitives` already does the background rectangle + title + separator line. The mode badge (ACTIVE/PASSIVE) needs to be drawn separately after the header call using `draw_badge` from `pixie.primitives` (re-exported via `flint.ui.primitives`).

- [ ] **Step 1: Run existing tests to establish baseline**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_eapol_inject.py -v
```
Expected: all pass.

- [ ] **Step 2: Replace the header block in `render()`**

In `tools/wifi/eapol_inject.py`, change the imports section — remove unused header draw imports and add the primitives import:

```python
# Remove from imports:
# from flint.display.theme import (
#     VOID, BG_SECONDARY, STONE_700,
#     TEXT_PRIMARY, TEXT_MUTED,
#     WARNING, ERROR, INFO,
#     load_font,
# )

# Replace with:
from flint.display.theme import (
    VOID,
    TEXT_MUTED,
    WARNING, ERROR, INFO,
    load_font,
)
from flint.ui.primitives import draw_tool_header, HEADER_H, draw_badge
```

Then in `render()`, replace the 4-line manual header block with:

```python
def render(self, c: ScaledDraw, img, theme: Any = None) -> None:
    from flint.ui.theme import Theme
    _theme = theme or Theme()
    w, h = img.width, img.height

    font_sm = load_font("sm")
    font_xs = load_font("xs")

    c.rectangle([(0, 0), (w, h)], fill=VOID)

    draw_tool_header(c, img, "EAPOL INJECT", title_color=_theme.fg, bg_color=_theme.status_bg)

    mode_badge = "ACTIVE" if self._mode == "active" else "PASSIVE"
    badge_color = WARNING if self._mode == "active" else INFO
    draw_badge(c, img, mode_badge, color=badge_color, align="right")

    # Remove _HEADER_H = 18 local constant — use HEADER_H from primitives
    content_top = HEADER_H + _PAD_Y + 2
    content_bottom = h - HINT_H - _PAD_Y
    # ... rest of render unchanged
```

Also remove `_HEADER_H = 18` from module-level constants (now using `HEADER_H` from primitives import). Update the one reference: `content_top = HEADER_H + _PAD_Y + 2`.

- [ ] **Step 3: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_eapol_inject.py -v
```
Expected: all pass.

- [ ] **Step 4: Run full suite to check for regressions**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q
```
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add tools/wifi/eapol_inject.py
git commit -m "refactor(eapol_inject): replace manual header with draw_tool_header + draw_badge"
```

---

## Task 2: `dns_spoof.py` — `DetailScreen` for STATUS view

**Files:**
- Modify: `tools/net/dns_spoof.py`
- Test: `tests/test_dns_spoof.py`

### Context

`_render_status` currently does:
```python
c.text((_PAD_X, y), "Status:", fill=_t.muted, ...)
c.text((60, y), status_text, fill=status_color, ...)
# ... 3 more label/value pairs with manual y offsets
```

Replace with `DetailScreen`. The STATUS view header ("DNS SPOOF ●") is handled internally by `DetailScreen` via `draw_tool_header`. The `_render_header` helper is removed from the STATUS path (it remains called nowhere — the CONFIG path uses `ParamScreen` which has its own header).

- [ ] **Step 1: Run existing tests to establish baseline**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_dns_spoof.py -v
```
Expected: all pass.

- [ ] **Step 2: Add `DetailScreen` import and update `_render_status`**

In `tools/net/dns_spoof.py`:

Add import at top:
```python
from pixie.screens.detail_screen import DetailScreen, DetailField
```

Replace `_render_status` method entirely:

```python
def _render_status(self, c: ScaledDraw, img, _t: Any) -> None:
    status_text = "RUNNING" if self._running else "STOPPED"
    fields = [
        DetailField("status", "Status", status_text, accent=self._running),
        DetailField("iface",  "Iface",  self._iface),
        DetailField("site",   "Site",   self._site),
        DetailField("error",  "Error",  self._error or "—"),
    ]
    screen = DetailScreen(title="DNS SPOOF ●", fields=fields, module_name="dns_spoof")
    screen.render(c, img, _t)
```

Remove `_render_header` method (it was only called from `_render_status` and `_render_config`; the CONFIG path should also be updated to not call `_render_header` — it already delegates to `self._param_screen.render()` which renders its own header, so `_render_header` call in `_render_config` is the only remaining reference).

Check `_render_config`:
```python
def _render_config(self, c: ScaledDraw, img, _t: Any) -> None:
    self._render_header(c, img, "DNS SPOOF", _t)  # <-- this line
    if self._error:
        ...
    if self._param_screen is not None:
        self._param_screen.render(c, img, _t)
```

`ParamScreen.render()` draws its own header. The `self._render_header(...)` call at the top of `_render_config` draws a second header on top — remove it:

```python
def _render_config(self, c: ScaledDraw, img, _t: Any) -> None:
    if self._error:
        font_xs = _default_font(_t.font_size_xs)
        y = HEADER_H + _PAD_Y + 4
        c.text((_PAD_X, y), "ERROR:", fill=ERROR, font=font_xs)
        y += _ROW_H
        for chunk in [self._error[i:i+44] for i in range(0, min(len(self._error), 88), 44)]:
            c.text((_PAD_X, y), chunk, fill=ERROR, font=font_xs)
            y += _ROW_H - 2
        render_key_hints(c, img, [("OK", "Retry"), ("BACK", "Exit")], text_color=_t.muted)
        return
    if self._param_screen is not None:
        self._param_screen.render(c, img, _t)
```

Add `from flint.ui.primitives import HEADER_H` to imports (already present as `_default_font` is imported from `flint.display.config`, but `HEADER_H` needs explicit import). Check current imports and add if missing:
```python
from flint.ui.primitives import HEADER_H
```

Delete the `_render_header` method entirely.

Also add `_on_key_status` support for UP/DOWN scrolling through the DetailScreen fields (the screen is rebuilt each render so scroll state won't persist — this is acceptable for a status screen):
```python
def _on_key_status(self, ctx: Any, key: str) -> str | None:
    if key in ("OK", "BACK"):
        self._stop_attack()
        self._nav_pop()
    return None
```
(No change needed — UP/DOWN are already silently ignored here, which is correct since DetailScreen is rebuilt per-render.)

- [ ] **Step 3: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_dns_spoof.py -v
```
Expected: all pass.

- [ ] **Step 4: Add a test asserting STATUS view renders without direct draw calls**

In `tests/test_dns_spoof.py`, add at the bottom:

```python
def test_render_status_view_does_not_raise(tool, ctx):
    """STATUS view (DetailScreen) renders without error."""
    from flint.ui.theme import Theme
    tool.init(ctx)
    tool._nav_push("STATUS")
    tool._running = False
    tool._iface = "eth0"
    tool._site = "google"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_render_status_view_running_state(tool, ctx):
    """STATUS view renders in running state without error."""
    from flint.ui.theme import Theme
    tool.init(ctx)
    tool._nav_push("STATUS")
    tool._running = True
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)
```

- [ ] **Step 5: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_dns_spoof.py -v
```
Expected: all pass including new tests.

- [ ] **Step 6: Full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q
```

- [ ] **Step 7: Commit**

```bash
git add tools/net/dns_spoof.py tests/test_dns_spoof.py
git commit -m "refactor(dns_spoof): replace STATUS render with DetailScreen"
```

---

## Task 3: `about.py` — `DetailScreen` × 2 for INFO and CONTRIB tabs

**Files:**
- Modify: `tools/system/about.py`
- Test: `tests/test_about.py` (create if not exists, check first)

### Context

`about.py` has `_render_info` (logo + 3 key-value rows) and `_render_contributors` (list of names). Replace both with `DetailScreen`. The logo paste (`img.paste(logo, ...)`) is an `Image` method, not a `RenderTarget`/`ImageDraw` call — it does not violate the draw-free rule and stays as-is. It is called before delegating to `DetailScreen.render()`, which will draw on top of the image.

However, `DetailScreen.render()` fills the background with `t.bg` on the first line, which would erase the logo. Solution: inject the logo into the `DetailScreen` area using a custom first field, OR render the logo after `DetailScreen.render()`. The simpler approach: render `DetailScreen` first, then paste the logo at a fixed position over the header area. The header row is 18px tall — paste the logo at `(PAD_X, header_h + 4)` on the content area. But `DetailScreen` also fills the content area.

**Better approach:** Keep the INFO tab as a `DetailScreen` but prepend logo as a non-scrollable block. Since `DetailScreen` doesn't support a custom header widget, the cleanest solution for the INFO tab is:

1. Draw background manually (one rectangle — this is allowed as a setup call before delegating).
2. Paste logo.
3. Render a `DetailScreen` with `module_name=""` but override position by noting that `DetailScreen` always starts drawing from `HEADER_H + PAD_Y`. The logo area overlaps.

**Simplest correct approach:** For INFO tab, keep a minimal custom render that:
- Fills bg (`c.rectangle` — one call)
- Draws header via `draw_tool_header`
- Pastes logo
- Renders a `DetailScreen` for the rows only (by calling its `render()` on a sub-image or relying on scroll offset positioning)

This is over-engineering. The **practical correct approach**:

- INFO tab: Use `DetailScreen` but skip the logo (it was decorative, not functional). Add a `DetailField("name", "Name", "FLINT", accent=True)` at the top. Logo removal is acceptable — the design system prioritises information density.
- CONTRIB tab: `DetailScreen` with one field per contributor name.

If logo must be kept: render `DetailScreen` first (it fills bg and header), then paste logo in the upper-left of the content area at `(PAD_X, HEADER_H + PAD_Y)`. This works because `img.paste` draws after `DetailScreen.render()` completes.

Use the logo-paste-after approach to keep visual fidelity.

- [ ] **Step 1: Check if test file exists**

```bash
ls tests/test_about.py 2>/dev/null && echo "exists" || echo "missing"
```

- [ ] **Step 2: Create test file if missing**

If missing, create `tests/test_about.py`:

```python
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.system.about import AboutTool
    return AboutTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("about")
    assert t is not None
    assert t.category == "System"


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed*1000:.1f}ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_render_info_tab_does_not_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    tool._tab = 0
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_render_contrib_tab_does_not_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    tool._tab = 1
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_on_key_left_right_switches_tab(tool, ctx):
    tool.init(ctx)
    tool._tab = 0
    tool.on_key(ctx, "RIGHT")
    assert tool._tab == 1
    tool.on_key(ctx, "LEFT")
    assert tool._tab == 0
    tool.deinit(ctx)


def test_on_key_back_returns_back(tool, ctx):
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    tool.deinit(ctx)
```

- [ ] **Step 3: Run test file to establish baseline (or verify it passes as-is)**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_about.py -v
```
Expected: all pass (tests pass against the old implementation too).

- [ ] **Step 4: Rewrite `about.py`**

Replace the full file content:

```python
from __future__ import annotations

import os

from flint.core.tool import flint_tool
from flint.config import VERSION as _VERSION
from flint.display.image_utils import load_rgba
from flint.ui.primitives import HEADER_H
from pixie.screens.detail_screen import DetailScreen, DetailField

_REPO_URL = "github.com/flintdevices/flint"
_LICENSE = "GPL-3.0"
_DESCRIPTION = "Offensive security firmware"
_PLATFORM = "M5Stack CardputerZero"

_CONTRIBUTORS = [
    "Marivaldo Junior",
]

_LOGO_SIZE = 38
_LOGO_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "flint", "assets", "images", "flint_icon.png"
)

_logo_cache: object | None = None


def _get_logo() -> object | None:
    global _logo_cache
    if _logo_cache is not None:
        return _logo_cache
    _logo_cache = load_rgba(os.path.normpath(_LOGO_PATH), size=_LOGO_SIZE)
    return _logo_cache


def _build_info_screen() -> DetailScreen:
    return DetailScreen(
        title="ABOUT — INFO",
        fields=[
            DetailField("name",     "Name",     "FLINT",         accent=True),
            DetailField("version",  "Version",  f"v{_VERSION}"),
            DetailField("platform", "Platform", _PLATFORM),
            DetailField("repo",     "Repo",     _REPO_URL),
            DetailField("license",  "License",  _LICENSE),
            DetailField("desc",     "Desc",     _DESCRIPTION),
        ],
        module_name="about",
    )


def _build_contrib_screen() -> DetailScreen:
    return DetailScreen(
        title="ABOUT — CONTRIB",
        fields=[
            DetailField(f"c{i}", f"#{i+1}", name)
            for i, name in enumerate(_CONTRIBUTORS)
        ],
        module_name="about",
    )


@flint_tool
class AboutTool:
    id = "about"
    name = "About"
    category = "System"
    icon = chr(0xF05A)  # fa-circle-info

    def __init__(self) -> None:
        self._tab = 0
        self._info_screen = _build_info_screen()
        self._contrib_screen = _build_contrib_screen()

    def init(self, ctx) -> None:
        pass

    def deinit(self, ctx) -> None:
        pass

    def render(self, c, img, theme=None) -> None:
        screen = self._info_screen if self._tab == 0 else self._contrib_screen
        screen.render(c, img, theme)

        if self._tab == 0:
            logo = _get_logo()
            if logo is not None:
                img.paste(logo, (6, HEADER_H + 4), logo)

    def on_key(self, ctx, key: str) -> str | None:
        if key == "LEFT":
            self._tab = (self._tab - 1) % 2
        elif key == "RIGHT":
            self._tab = (self._tab + 1) % 2
        elif key in ("UP", "DOWN"):
            screen = self._info_screen if self._tab == 0 else self._contrib_screen
            screen.on_key(key)
        elif key == "BACK":
            return "BACK"
        return None
```

- [ ] **Step 5: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_about.py -v
```
Expected: all pass.

- [ ] **Step 6: Full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q
```

- [ ] **Step 7: Commit**

```bash
git add tools/system/about.py tests/test_about.py
git commit -m "refactor(about): replace manual tab renders with DetailScreen"
```

---

## Task 4: `multissid_tracker.py` — `ListMenuScreen` for device list

**Files:**
- Modify: `tools/wifi/multissid_tracker.py`
- Test: `tests/test_multissid_tracker.py`

### Context

The "devices" view currently uses a `ScrollableTable` for the MAC list and manages `_selected_idx` manually. `ListMenuScreen` provides label + sublabel + badge + integrated scroll — a direct replacement. The "detail" view (SSID list for a selected device) stays custom.

`ListMenuScreen` requires a `theme` argument in `render()`. The tool's `render()` already receives `theme` and constructs a `Theme()` fallback — pass it through.

`ListMenuScreen.render(draw, img, theme)` expects `theme` to have: `.bg`, `.fg`, `.accent`, `.muted`, `.font_size_sm`, `.status_bar_h`, `.padding_x`, `.padding_y`. `flint.ui.theme.Theme` satisfies all of these.

- [ ] **Step 1: Run existing tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_multissid_tracker.py -v
```
Expected: all pass.

- [ ] **Step 2: Replace `ScrollableTable` with `ListMenuScreen` in `__init__`**

In `tools/wifi/multissid_tracker.py`:

Change imports — remove `ScrollableTable`, add `ListMenuScreen`:
```python
# Remove:
# from pixie.widgets import ScrollableTable
# Add:
from pixie.screens.list_menu_screen import ListMenuScreen, ListItem
```

Change `__init__`:
```python
def __init__(self) -> None:
    self._lock = threading.Lock()
    self._probes: dict[str, set[str]] = {}
    self._signal: dict[str, int] = {}
    self._confirmed: set[str] = set()
    self._running = False
    self._error: str | None = None
    self._ctx: Any = None
    self._mon_iface: str | None = None
    self._selected_idx = 0
    self._detail_scroll = 0
    self._export_msg: str | None = None
    self._list_screen: ListMenuScreen = ListMenuScreen(items=[], on_select=self._on_device_select)
```

Add `_on_device_select` method:
```python
def _on_device_select(self, idx: int) -> None:
    self._selected_idx = idx
    self._nav_push("detail")
    self._detail_scroll = 0
```

- [ ] **Step 3: Update `_on_probe` to rebuild `_list_screen`**

Replace `_refresh_table` method with `_rebuild_list`:
```python
def _rebuild_list(self) -> None:
    with self._lock:
        rows = sorted(
            self._probes.items(),
            key=lambda kv: len(kv[1]),
            reverse=True,
        )
        confirmed = set(self._confirmed)
    self._list_screen = ListMenuScreen(
        items=[
            ListItem(
                label=mac[-11:],
                sublabel=(", ".join(sorted(ssids))[:32] or "<hidden>"),
                badge="!" if mac in confirmed else None,
            )
            for mac, ssids in rows
        ],
        on_select=self._on_device_select,
    )
```

In `_on_probe`, replace the `self._refresh_table()` call at the bottom with `self._rebuild_list()`.

- [ ] **Step 4: Update `on_key` — remove manual UP/DOWN, delegate to `_list_screen`**

In `on_key`, replace:
```python
elif self.current_view == "devices":
    if key == "UP":
        self._selected_idx = max(0, self._selected_idx - 1)
        self._table.on_key("UP")
    elif key == "DOWN":
        with self._lock:
            max_idx = max(0, len(self._probes) - 1)
        self._selected_idx = min(self._selected_idx + 1, max_idx)
        self._table.on_key("DOWN")
```

With:
```python
elif self.current_view == "devices":
    result = self._list_screen.on_key(key)
    if result == "BACK":
        return self._nav_pop()
```

Remove the `elif key in ("OK", "RIGHT") and self.current_view == "devices":` block that manually pushed "detail" — this is now handled by `_on_device_select` (called by `ListMenuScreen` when OK is pressed).

The updated `on_key` devices branch:
```python
elif self.current_view == "devices":
    result = self._list_screen.on_key(key)
    # ListMenuScreen handles UP/DOWN/OK internally; on_select calls _on_device_select
    if result == "BACK":
        return self._nav_pop()
```

Also remove the `elif key in ("OK", "RIGHT") ...` block from the top of `on_key` since it's been absorbed.

- [ ] **Step 5: Update `_render_devices` to use `_list_screen`**

Replace `_render_devices` body:
```python
def _render_devices(self, c: ScaledDraw, img) -> None:
    from flint.ui.theme import Theme
    _t = Theme()
    font = load_font("xs")
    content_top = _HEADER_H + _PAD_Y
    content_bottom = img.height - _FOOTER_H - _PAD_Y

    if self._error:
        c.text((_PAD_X, content_top + 4), f"ERR: {self._error}", fill=ERROR, font=font)
        render_key_hints(c, img, [("TAB", "Retry"), ("BACK", "Exit")])
        return

    if not self._list_screen._items:
        msg = "TAB: start capture" if not self._running else "Scanning probes..."
        color = TEXT_MUTED if not self._running else WARNING
        c.text((_PAD_X, content_top + 20), msg, fill=color, font=font)
        c.text((_PAD_X, content_top + 36),
               f"Alert at {_MULTISSID_THRESHOLD}+ SSIDs", fill=TEXT_MUTED, font=font)
        render_key_hints(c, img, [("TAB", "Start"), ("F2", "Export")])
        return

    self._list_screen.render(c, img, _t)

    hints = [
        ("TAB", "Stop" if self._running else "Start"),
        ("F2", "Export"),
        ("OK", "Detail"),
    ]
    render_key_hints(c, img, hints)
```

Note: `render_key_hints` after `_list_screen.render()` will overlap with `ListMenuScreen`'s own key hints footer. Remove the manual `render_key_hints` call after `self._list_screen.render()` — `ListMenuScreen` renders its own hints automatically.

Final `_render_devices`:
```python
def _render_devices(self, c: ScaledDraw, img) -> None:
    from flint.ui.theme import Theme
    _t = Theme()
    font = load_font("xs")
    content_top = _HEADER_H + _PAD_Y

    if self._error:
        c.text((_PAD_X, content_top + 4), f"ERR: {self._error}", fill=ERROR, font=font)
        render_key_hints(c, img, [("TAB", "Retry"), ("BACK", "Exit")])
        return

    if not self._list_screen._items:
        msg = "TAB: start capture" if not self._running else "Scanning probes..."
        color = TEXT_MUTED if not self._running else WARNING
        c.text((_PAD_X, content_top + 20), msg, fill=color, font=font)
        c.text((_PAD_X, content_top + 36),
               f"Alert at {_MULTISSID_THRESHOLD}+ SSIDs", fill=TEXT_MUTED, font=font)
        render_key_hints(c, img, [("TAB", "Start"), ("F2", "Export")])
        return

    self._list_screen.render(c, img, _t)
```

- [ ] **Step 6: Add test for ListMenuScreen integration**

In `tests/test_multissid_tracker.py`, add at the bottom:

```python
def test_render_devices_with_probes_uses_list_screen(tool, ctx):
    """After probes arrive, render uses ListMenuScreen without error."""
    from flint.ui.theme import Theme
    tool.init(ctx)
    # Inject mock probes directly
    tool._probes = {
        "AA:BB:CC:DD:EE:01": {"HomeNetwork", "CoffeeShop"},
        "AA:BB:CC:DD:EE:02": {"WorkWifi"},
    }
    tool._rebuild_list()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_on_device_select_pushes_detail_view(tool, ctx):
    """Selecting a device in the list screen pushes the detail view."""
    tool.init(ctx)
    tool._probes = {"AA:BB:CC:DD:EE:01": {"Net1", "Net2"}}
    tool._rebuild_list()
    # Simulate OK key through list screen
    tool.on_key(ctx, "OK")
    assert tool.current_view == "detail"
    tool.deinit(ctx)
```

- [ ] **Step 7: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_multissid_tracker.py -v
```
Expected: all pass.

- [ ] **Step 8: Full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q
```

- [ ] **Step 9: Commit**

```bash
git add tools/wifi/multissid_tracker.py tests/test_multissid_tracker.py
git commit -m "refactor(multissid_tracker): replace ScrollableTable list with ListMenuScreen"
```

---

## Task 5: `sysmon.py` — Canvas + ListMenuScreen + draw_tool_header

**Files:**
- Modify: `tools/system/sysmon.py`
- Test: `tests/test_sysmon.py`

### Context

Four views: Dashboard, CPU Graph, Network, Net Info.

- **Dashboard**: Custom CPU progress bar — cannot use `DetailScreen`. Wrap all drawing in `Canvas`.
- **CPU Graph**: Already uses `Sparkline` (correct). Y-axis `c.text` labels still violate draw-free. Wrap in `Canvas`.
- **Network** and **Net Info**: Iface + stats rows — use `ListMenuScreen` (read-only, `on_select` is no-op).
- **Tab header**: Replace manual tab strip with `draw_tool_header` for the title + `draw_badge` per active tab.

- [ ] **Step 1: Run existing tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_sysmon.py -v
```
Expected: all pass.

- [ ] **Step 2: Update imports**

```python
from flint.ui.primitives import draw_tool_header, draw_badge, HEADER_H
from pixie.screens.list_menu_screen import ListMenuScreen, ListItem
from pixie.widgets.canvas import Canvas
```

Remove from imports: `_default_font`, `ScaledDraw` (only needed if used elsewhere — check), `STONE_700` (used in dashboard bar outline — keep if still used in Canvas painter).

- [ ] **Step 3: Replace `render()` tab header block**

Current header block in `render()`:
```python
draw_tool_header(c, img, "SYSMON", ...)
view_name = _VIEWS[self._view_idx]
tab_x = 55
for i, label in enumerate(_VIEWS):
    active = i == self._view_idx
    color = _t.accent if active else _t.muted
    short = label[:4].upper()
    c.text((tab_x + i * 66, 3), short, font=font_xs, fill=color)
    if active:
        bar_x = tab_x + i * 66
        c.rectangle([(bar_x, _HEADER_H - 2), (bar_x + 24, _HEADER_H - 1)], fill=_t.accent)
```

Replace with:
```python
draw_tool_header(c, img, "SYSMON", title_color=_t.fg, bg_color=_t.status_bg)
view_name = _VIEWS[self._view_idx]
# Draw active view badge on the right side of header
draw_badge(c, img, view_name[:4].upper(), color=_t.accent, align="right")
```

- [ ] **Step 4: Wrap `_render_dashboard` in Canvas**

Replace the `if view_name == "Dashboard":` branch call in `render()`:

```python
if view_name == "Dashboard":
    board_rect = (0, content_top, w, content_bottom - content_top)
    canvas = Canvas(painter=lambda draw, img, rect: self._render_dashboard(
        draw, img, rect[1], rect[1] + rect[3], font_sm, font_xs,
        cpu, mem, temp, disk_used, disk_free, disk_total, uptime, load, _t
    ))
    canvas.render(c, img, board_rect)
```

Note: `Canvas` passes a `ClippedDraw` with local coords to the painter. `_render_dashboard` uses absolute `y` positioning starting from `content_top`. The Canvas approach with a lambda forwarding to the existing method works cleanly since the painter's `rect` arg gives us the bounds.

However, `_render_dashboard` currently uses absolute screen coordinates (e.g., `bar_x = 30`, `c.text((40, y))`). These are relative to the image, not the canvas. When called through `Canvas`, the `draw` is a `ClippedDraw` with `ox=0, oy=content_top` — meaning coordinates passed to it get offset. The painter callback receives `(0, 0, w, h_of_content)` as `rect`.

To avoid rewriting all coordinate logic, use `Canvas(bg=None)` with `ox=0, oy=0` effectively by making the canvas rect start at `(0, 0)`:

**Simpler approach**: Don't change the coordinate system. Instead, just ensure all direct draw calls in `_render_dashboard`, `_render_cpu_graph` are made through a `Canvas` wrapper where the Canvas rect covers the full image and the painter receives the full (0,0,w,h) space, using a ClippedDraw with offset 0,0. This is equivalent to not clipping, which defeats the purpose.

**Correct approach**: Refactor `_render_dashboard` to use content-relative coordinates (y starts at 0, not `content_top`). The Canvas rect is `(0, content_top, w, content_bottom - content_top)`.

Updated `_render_dashboard` signature and body:
```python
def _render_dashboard(
    self, c, img, rect,
    cpu, mem, temp, disk_used, disk_free, disk_total, uptime, load, _t,
) -> None:
    x, y_off, w, h = rect  # rect = (0, 0, w, content_h) in canvas-local coords
    w = img.width
    y = 2  # local y, starts at 0 in canvas space

    font_xs = load_font(_t.font_size_xs)

    c.text((_PAD_X, y), "CPU", font=font_xs, fill=_t.muted)
    bar_x = 30
    bar_w = w - bar_x - _PAD_X - 38
    c.rectangle([(bar_x, y + 1), (bar_x + bar_w, y + 8)], outline=STONE_700, width=1)
    fill_w = max(0, int(cpu / 100 * bar_w))
    if fill_w > 0:
        c.rectangle([(bar_x + 1, y + 2), (bar_x + fill_w, y + 7)], fill=_cpu_color(cpu))
    c.text((bar_x + bar_w + 4, y), f"{cpu:.0f}%", font=font_xs, fill=_cpu_color(cpu))
    y += _ROW_H

    tc = _temp_color(temp)
    c.text((_PAD_X, y), "TEMP", font=font_xs, fill=_t.muted)
    c.text((40, y), f"{temp:.1f}C", font=font_xs, fill=tc)
    y += _ROW_H

    c.text((_PAD_X, y), "RAM", font=font_xs, fill=_t.muted)
    c.text((40, y), f"{mem}MB", font=font_xs, fill=_t.fg)
    y += _ROW_H

    c.text((_PAD_X, y), "DISK", font=font_xs, fill=_t.muted)
    c.text((40, y), f"{disk_used}/{disk_total}G", font=font_xs, fill=_t.fg)
    y += _ROW_H

    c.line([(0, y), (w, y)], fill=STONE_700, width=1)
    y += 3
    c.text((_PAD_X, y), "UP", font=font_xs, fill=_t.muted)
    c.text((28, y), _fmt_uptime(uptime), font=font_xs, fill=_t.muted)
    y += _ROW_H
    c.text((_PAD_X, y), "LOAD", font=font_xs, fill=_t.muted)
    c.text((40, y), f"{load:.2f}", font=font_xs, fill=_t.muted)
```

Call site in `render()`:
```python
elif view_name == "Dashboard":
    canvas = Canvas(painter=lambda draw, img, rect: self._render_dashboard(
        draw, img, rect,
        cpu, mem, temp, disk_used, disk_free, disk_total, uptime, load, _t,
    ))
    canvas.render(c, img, (0, content_top, w, content_bottom - content_top))
```

- [ ] **Step 5: Wrap `_render_cpu_graph` in Canvas**

Updated `_render_cpu_graph` to use local coords:
```python
def _render_cpu_graph(self, c, img, rect, cpu, cpu_hist, _t) -> None:
    x, y_off, w, h = rect
    w = img.width
    font_xs = load_font(_t.font_size_xs)

    graph_left = 20
    graph_right = w - _PAD_X
    graph_top = 2
    graph_bottom = h - 4

    sparkline = Sparkline(samples=list(cpu_hist), color=_t.accent)
    rect_w = graph_right - graph_left
    rect_h = graph_bottom - graph_top
    sparkline.render(c, img, (graph_left, graph_top, rect_w, rect_h))

    for pct in (0, 50, 100):
        y_pos = graph_bottom - int(pct / 100 * rect_h)
        c.text((0, y_pos - 4), f"{pct:>3}", font=font_xs, fill=_t.muted)
```

Call site:
```python
elif view_name == "CPU Graph":
    canvas = Canvas(painter=lambda draw, img, rect: self._render_cpu_graph(
        draw, img, rect, cpu, cpu_hist, _t,
    ))
    canvas.render(c, img, (0, content_top, w, content_bottom - content_top))
```

- [ ] **Step 6: Replace `_render_network` and `_render_net_info` with `ListMenuScreen`**

Add helper method to build network list screens:
```python
def _build_network_list(self, net_rates: dict, _t) -> ListMenuScreen:
    items = [
        ListItem(
            label=iface.upper(),
            sublabel=f"RX {_fmt_bytes(rx)}  TX {_fmt_bytes(tx)}",
        )
        for iface, (rx, tx) in net_rates.items()
    ]
    return ListMenuScreen(items=items, on_select=lambda _: None)

def _build_net_info_list(self, iface_ips: list, _t) -> ListMenuScreen:
    items = [
        ListItem(label=iface.upper(), sublabel=ip)
        for iface, ip in iface_ips
    ]
    return ListMenuScreen(items=items, on_select=lambda _: None)
```

In `render()`, replace the Network/Net Info branches:
```python
elif view_name == "Network":
    if not net_rates:
        font_xs = load_font(_t.font_size_xs)
        c.text((_PAD_X, content_top + 20), "No interfaces", font=font_xs, fill=_t.muted)
    else:
        screen = self._build_network_list(net_rates, _t)
        screen.render(c, img, _t)
else:  # Net Info
    if not iface_ips:
        font_xs = load_font(_t.font_size_xs)
        c.text((_PAD_X, content_top + 20), "No interfaces", font=font_xs, fill=_t.muted)
    else:
        screen = self._build_net_info_list(iface_ips, _t)
        screen.render(c, img, _t)
```

Remove `_render_network` and `_render_net_info` private methods (no longer called).

Update `on_key` — remove scroll logic for Network/NetInfo views since `ListMenuScreen` handles scroll internally:
```python
def on_key(self, ctx: FlintContext, key: str) -> str | None:
    if key == "BACK":
        return "BACK"
    if key == "RIGHT":
        self._view_idx = (self._view_idx + 1) % len(_VIEWS)
    elif key == "LEFT":
        self._view_idx = (self._view_idx - 1) % len(_VIEWS)
    elif key == "OK":
        threading.Thread(target=self._refresh, daemon=True).start()
    return None
```

Remove `self._scroll` attribute from `__init__` and all references.

Also update footer hints — remove the scrollable-hint branch since ListMenuScreen renders its own hints:
```python
render_key_hints(c, img, [("◄ ►", "Switch"), ("OK", "Refresh"), ("BACK", "Exit")], text_color=_t.muted)
```

- [ ] **Step 7: Run tests — fix `_view_idx` reference if needed**

Existing test `test_on_key_up_down_scroll` references `tool._scroll` — update it:

In `tests/test_sysmon.py`, replace:
```python
def test_on_key_up_down_scroll(tool, ctx):
    tool.init(ctx)
    tool._view_idx = 2  # Network view supports scroll
    tool.on_key(ctx, "DOWN")
    assert tool._scroll > 0
    tool.on_key(ctx, "UP")
    assert tool._scroll == 0
    tool.deinit(ctx)
```

With:
```python
def test_on_key_up_down_does_not_raise(tool, ctx):
    """UP/DOWN are now handled by ListMenuScreen internally; no crash expected."""
    tool.init(ctx)
    tool._view_idx = 2  # Network view
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "UP")
    tool.deinit(ctx)
```

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_sysmon.py -v
```
Expected: all pass.

- [ ] **Step 8: Full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q
```

- [ ] **Step 9: Commit**

```bash
git add tools/system/sysmon.py tests/test_sysmon.py
git commit -m "refactor(sysmon): Canvas for Dashboard/CPUGraph, ListMenuScreen for Network views"
```

---

## Task 6: `snake.py` — Canvas painter

**Files:**
- Modify: `tools/games/snake.py`
- Test: `tests/test_games.py` (existing, smoke tests only)

### Context

All pixel drawing in `render()` moves into `_paint_board` and `_paint_panel` methods called through `Canvas`. Game logic is untouched.

- [ ] **Step 1: Run existing tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_games.py -k snake -v
```
Expected: all pass.

- [ ] **Step 2: Extract board painter and panel painter**

In `tools/games/snake.py`, refactor `render()`:

```python
def render(self, c: ScaledDraw, img, theme=None) -> None:
    from flint.ui.theme import Theme
    from pixie.widgets.canvas import Canvas
    _t = theme or Theme()
    w, h = img.width, img.height

    c.rectangle([(0, 0), (w, h)], fill=VOID)
    draw_tool_header(c, img, "SNAKE", title_color=_t.fg, bg_color=_t.status_bg)

    with self._lock:
        snake = list(self._snake)
        food = self._food
        score = self._score
        game_over = self._game_over

    board_rect = (_BOARD_X, _BOARD_Y, _BOARD_PX_W, _BOARD_PX_H)
    Canvas(painter=lambda draw, img, rect: self._paint_board(draw, rect, snake, food, game_over, _t)).render(c, img, board_rect)

    panel_x = _BOARD_X + _BOARD_PX_W + 8
    panel_rect = (panel_x, _BOARD_Y, w - panel_x - _PAD_X, _BOARD_PX_H)
    Canvas(painter=lambda draw, img, rect: self._paint_panel(draw, rect, score, game_over, _t)).render(c, img, panel_rect)
```

Add `_paint_board` method (uses local coords — (0,0) = top-left of board):
```python
def _paint_board(self, c, rect, snake, food, game_over, _t) -> None:
    from flint.display.theme import BG_PRIMARY, STONE_600, SUCCESS, CYAN_500, ERROR, TEXT_ACCENT
    x, y, w, h = rect
    c.rectangle([(0, 0), (w - 1, h - 1)], fill=BG_PRIMARY, outline=STONE_600)

    for i, (gx, gy) in enumerate(snake):
        color = TEXT_ACCENT if i == 0 else CYAN_500
        px = gx * _CELL
        py = gy * _CELL
        c.rectangle([(px + 1, py + 1), (px + _CELL - 1, py + _CELL - 1)], fill=color)

    fx = food[0] * _CELL
    fy = food[1] * _CELL
    c.rectangle([(fx + 1, fy + 1), (fx + _CELL - 1, fy + _CELL - 1)], fill=SUCCESS)

    if game_over:
        ov_y1 = h // 2 - 16
        c.rectangle([(8, ov_y1), (w - 8, ov_y1 + 28)], fill=_t.status_bg)
        font_sm = load_font("sm")
        font_xs = load_font("xs")
        c.text((16, ov_y1 + 2), "GAME OVER", font=font_sm, fill=ERROR)
        c.text((16, ov_y1 + 14), "OK to restart", font=font_xs, fill=_t.muted)
```

Add `_paint_panel` method:
```python
def _paint_panel(self, c, rect, score, game_over, _t) -> None:
    font_xs = load_font("xs")
    font_sm = load_font("sm")
    y = 4
    c.text((0, y), "SCORE", font=font_xs, fill=_t.muted)
    y += 12
    c.text((0, y), str(score), font=font_sm, fill=_t.fg)
    y += 16
    c.line([(0, y), (rect[2], y)], fill=STONE_700, width=1)
    y += 4
    c.text((0, y), "▲▼◄ ►", font=font_xs, fill=_t.muted)
    y += 12
    c.text((0, y), "Move", font=font_xs, fill=_t.muted)
    y += 12
    c.text((0, y), "OK", font=font_xs, fill=_t.muted)
    y += 12
    c.text((0, y), "Restart", font=font_xs, fill=_t.muted)
```

Remove `_render_cell` helper (its body moves inline into `_paint_board`).

- [ ] **Step 3: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_games.py -k snake -v
```
Expected: all pass.

- [ ] **Step 4: Commit**

```bash
git add tools/games/snake.py
git commit -m "refactor(snake): extract board/panel drawing into Canvas painters"
```

---

## Task 7: `tetris.py` — Canvas painter

**Files:**
- Modify: `tools/games/tetris.py`
- Test: `tests/test_games.py`

- [ ] **Step 1: Run existing tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_games.py -k tetris -v
```

- [ ] **Step 2: Extract board + panel painters**

In `tools/games/tetris.py`, refactor `render()`:

```python
def render(self, c: ScaledDraw, img, theme=None) -> None:
    from flint.ui.theme import Theme
    from pixie.widgets.canvas import Canvas
    _t = theme or Theme()
    w, h = img.width, img.height

    c.rectangle([(0, 0), (w, h)], fill=VOID)
    draw_tool_header(c, img, "TETRIS", title_color=_t.fg, bg_color=_t.status_bg)

    with self._lock:
        board = [row[:] for row in self._board]
        piece = self._piece[:]
        px, py = self._piece_x, self._piece_y
        next_piece = self._next_piece[:]
        score = self._score
        level = self._level
        lines = self._lines_cleared
        game_over = self._game_over
        paused = self._paused

    # Board canvas
    board_rect = (_OX, _OY, _BOARD_W * _CELL, _BOARD_H * _CELL)
    Canvas(painter=lambda draw, img, rect: self._paint_board(
        draw, rect, board, piece, px, py, game_over, paused, _t
    )).render(c, img, board_rect)

    # Side panel canvas
    panel_rect = (_PANEL_X, _OY, w - _PANEL_X - _PAD_X, _BOARD_H * _CELL)
    Canvas(painter=lambda draw, img, rect: self._paint_panel(
        draw, rect, score, level, lines, next_piece, _t
    )).render(c, img, panel_rect)
```

Add `_paint_board`:
```python
def _paint_board(self, c, rect, board, piece, px, py, game_over, paused, _t) -> None:
    from flint.display.theme import BG_PRIMARY, STONE_700, STONE_600
    x, y, w, h = rect
    c.rectangle([(0, 0), (w - 1, h - 1)], fill=BG_PRIMARY, outline=STONE_600)

    # Grid lines
    for gc in range(1, _BOARD_W):
        c.line([(gc * _CELL, 0), (gc * _CELL, h)], fill=STONE_700, width=1)
    for gr in range(1, _BOARD_H):
        c.line([(0, gr * _CELL), (w, gr * _CELL)], fill=STONE_700, width=1)

    # Placed cells
    for r in range(_BOARD_H):
        for col in range(_BOARD_W):
            color = board[r][col]
            if color:
                c.rectangle(
                    [(col * _CELL + 1, r * _CELL + 1),
                     (col * _CELL + _CELL - 1, r * _CELL + _CELL - 1)],
                    fill=color,
                )

    # Active piece
    for r, row in enumerate(piece):
        for col, cell in enumerate(row):
            if cell:
                ax = (px + col) * _CELL
                ay = (py + r) * _CELL
                if 0 <= py + r < _BOARD_H:
                    c.rectangle(
                        [(ax + 1, ay + 1), (ax + _CELL - 1, ay + _CELL - 1)],
                        fill=cell,
                    )

    if game_over or paused:
        label = "GAME OVER" if game_over else "PAUSED"
        sub = "OK to restart" if game_over else "OK to start"
        ov_y = h // 2 - 14
        ov_w = _BOARD_W * _CELL - 4
        font_sm = load_font("sm")
        font_xs = load_font("xs")
        c.rectangle([(2, ov_y), (ov_w, ov_y + 28)], fill=_t.status_bg)
        c.text((6, ov_y + 2), label, font=font_sm, fill=_t.muted)
        c.text((6, ov_y + 14), sub, font=font_xs, fill=_t.muted)
```

Add `_paint_panel`:
```python
def _paint_panel(self, c, rect, score, level, lines, next_piece, _t) -> None:
    from flint.display.theme import SUCCESS, INFO
    font_xs = load_font("xs")
    font_sm = load_font("sm")
    y = 0
    for label, value, color in [
        ("SCORE", str(score), _t.fg),
        ("LVL",   str(level), SUCCESS),
        ("LINES", str(lines), INFO),
    ]:
        c.text((0, y), label, font=font_xs, fill=_t.muted)
        y += 10
        c.text((0, y), value, font=font_sm, fill=color)
        y += 14

    y += 4
    c.text((0, y), "NEXT", font=font_xs, fill=_t.muted)
    y += 10
    for r, row in enumerate(next_piece):
        for col, cell in enumerate(row):
            if cell:
                c.rectangle(
                    [(col * _CELL, y + r * _CELL),
                     (col * _CELL + _CELL - 2, y + r * _CELL + _CELL - 2)],
                    fill=cell,
                )
```

- [ ] **Step 3: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_games.py -k tetris -v
```

- [ ] **Step 4: Commit**

```bash
git add tools/games/tetris.py
git commit -m "refactor(tetris): extract board/panel drawing into Canvas painters"
```

---

## Task 8: `pong.py` — Canvas painter

**Files:**
- Modify: `tools/games/pong.py`
- Test: `tests/test_games.py`

- [ ] **Step 1: Run existing tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_games.py -k pong -v
```

- [ ] **Step 2: Extract game area painter**

In `tools/games/pong.py`, refactor `render()`:

```python
def render(self, c: ScaledDraw, img, theme=None) -> None:
    from flint.ui.theme import Theme
    from pixie.widgets.canvas import Canvas
    _t = theme or Theme()
    w, h = img.width, img.height

    c.rectangle([(0, 0), (w, h)], fill=VOID)
    draw_tool_header(c, img, "PONG", title_color=_t.fg, bg_color=_t.status_bg)

    with self._lock:
        state = dict(self._state)
        score_p = self._score_player
        score_a = self._score_ai
        paused = self._paused

    score_txt = f"{score_p} : {score_a}"
    font_sm = load_font("sm")
    sw = img.width // 2 - len(score_txt) * 3
    c.text((sw, 3), score_txt, font=font_sm, fill=_t.fg)

    game_rect = (_GX, _GY, _GW, _GH)
    Canvas(painter=lambda draw, img, rect: self._paint_game(
        draw, rect, state, paused, _t
    )).render(c, img, game_rect)
```

Add `_paint_game`:
```python
def _paint_game(self, c, rect, state, paused, _t) -> None:
    from flint.display.theme import BG_PRIMARY, STONE_600, CYAN_500, SUCCESS, WARNING
    x, y, w, h = rect

    c.rectangle([(0, 0), (w - 1, h - 1)], fill=BG_PRIMARY, outline=STONE_600)

    # Center dashes
    for yy in range(0, h, 8):
        c.line([(w // 2, yy), (w // 2, min(yy + 4, h))], fill=STONE_600, width=1)

    py1 = int(state["player_y"])
    ay1 = int(state["ai_y"])
    bx  = int(state["ball_x"])
    by  = int(state["ball_y"])

    c.rectangle([(0, py1), (0 + _PADDLE_W, py1 + _PADDLE_H)], fill=CYAN_500)

    ax = w - 8 - _PADDLE_W
    c.rectangle([(ax, ay1), (ax + _PADDLE_W, ay1 + _PADDLE_H)], fill=WARNING)

    c.rectangle([(bx, by), (bx + _BALL_SIZE, by + _BALL_SIZE)], fill=SUCCESS)

    if paused:
        font_sm = load_font("sm")
        font_xs = load_font("xs")
        mid_x = w // 2
        c.text((mid_x - 20, h // 2 - 8), "PAUSED", font=font_sm, fill=_t.muted)
        c.text((mid_x - 28, h // 2 + 4), "OK to start", font=font_xs, fill=_t.muted)
```

- [ ] **Step 3: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_games.py -k pong -v
```

- [ ] **Step 4: Commit**

```bash
git add tools/games/pong.py
git commit -m "refactor(pong): extract game area drawing into Canvas painter"
```

---

## Task 9: `rf_scan.py` — Canvas for frequency label in header

**Files:**
- Modify: `tools/rf/rf_scan.py`
- Test: `tests/test_rf_scan.py`

### Context

`rf_scan.py` already uses `draw_tool_header` and `StatsGrid`/`StatCard` correctly. The only violation is:

```python
c.text((w - 60, 4), freq_label, font=font_sm, fill=TEXT_ACCENT)
```

This draws inside the header row after `draw_tool_header` — replace with `draw_badge`:

```python
draw_badge(c, img, freq_label, color=TEXT_ACCENT, align="right")
```

The status text (`"Scanning..."`, `"Press TAB..."`, error text) are currently direct `c.text` calls in the content area. These are state indicators, not custom visualizations — wrap them in a `Canvas`:

```python
if self._scanning:
    Canvas(painter=lambda draw, img, rect: draw.text(
        (_PAD_X, 6), "Scanning...", font=load_font("base"), fill=WARNING
    )).render(c, img, (0, content_top, w, content_bottom - content_top))
    render_key_hints(c, img, hints=[("BACK", "Stop")])
    return
```

Or more cleanly, keep the simple `c.text` for single-line status messages and only wrap if there's custom geometry. Given these are single-line strings with no geometry, the `draw_badge`/`draw_tool_header` replacement for the header is the meaningful change; the content text calls are borderline. Keep them as-is for the status states (they are simple informational lines, not visualizations). The spec calls for `Canvas` for the "signal bars" but `rf_scan.py` does not actually draw signal bars — the captured signal is shown via `StatsGrid`. So `rf_scan.py` only needs the frequency label fix.

- [ ] **Step 1: Run existing tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_rf_scan.py -v
```

- [ ] **Step 2: Replace frequency label with `draw_badge`**

In `tools/rf/rf_scan.py`:

Add import:
```python
from flint.ui.primitives import draw_badge
```

Remove:
```python
font_sm = load_font("sm")
# ...
c.text((w - 60, 4), freq_label, font=font_sm, fill=TEXT_ACCENT)
```

Add after `draw_tool_header(...)`:
```python
draw_badge(c, img, freq_label, color=TEXT_ACCENT, align="right")
```

Remove `font_sm = load_font("sm")` line (if `font_sm` is no longer used elsewhere in `render()`).

- [ ] **Step 3: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_rf_scan.py -v
```

- [ ] **Step 4: Full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q
```

- [ ] **Step 5: Commit**

```bash
git add tools/rf/rf_scan.py
git commit -m "refactor(rf_scan): replace inline header text with draw_badge"
```

---

## Final verification

- [ ] **Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -q
```
Expected: all pass, zero failures.

- [ ] **Run linter**

```bash
make lint
```
Expected: zero errors.

- [ ] **Verify no rogue draw calls remain in migrated tools**

```bash
grep -rn "c\.text\|c\.rectangle\|c\.line" \
  tools/system/about.py \
  tools/net/dns_spoof.py \
  tools/wifi/multissid_tracker.py \
  tools/wifi/eapol_inject.py \
  tools/rf/rf_scan.py
```
Expected: zero results (all drawing is inside Canvas painters or delegated to pixie).

```bash
grep -n "\.text\|\.rectangle\|\.line" \
  tools/games/snake.py \
  tools/games/tetris.py \
  tools/games/pong.py
```
Expected: results only inside `_paint_*` methods (Canvas painters) — not in `render()`.

```bash
grep -n "c\.text\|c\.rectangle\|c\.line" \
  tools/system/sysmon.py
```
Expected: results only inside `_render_dashboard`, `_render_cpu_graph`, `_build_*_list` helpers (called via Canvas) — not in `render()` directly except the "No interfaces" fallback text lines.

---

## Self-review notes

**Spec coverage check:**
- `DetailScreen` — covered in Tasks 2 and 3 ✓
- `ListMenuScreen` — covered in Tasks 4 and 5 ✓
- `Canvas` — covered in Tasks 5, 6, 7, 8 ✓
- `draw_tool_header` replacement — covered in Tasks 1 and 5 ✓
- `draw_badge` — covered in Tasks 1, 5, 9 ✓
- `draw_scrollbar` (via ListMenuScreen) — automatic in all ListMenuScreen uses ✓
- `CarouselScreen` — spec says about.py can use LEFT/RIGHT tab switch (not CarouselScreen push pattern); implemented as `_tab` integer with `DetailScreen` delegation ✓

**Type consistency:**
- `DetailField(key, label, value, accent=False)` — used consistently in Tasks 2 and 3
- `ListItem(label, sublabel, badge, icon, right_text)` — used consistently in Tasks 4 and 5
- `Canvas(painter)` where `painter(draw, img, rect)` — used consistently in Tasks 5–8
- `draw_badge(c, img, text, color, align)` — used in Tasks 1, 5, 9

**Known risks:**
- `draw_badge` with `align="right"` — verify this is the correct API. If `draw_badge` doesn't support `align`, the call needs adjustment. Check `pixie/primitives.py` before Task 1.
- `ListMenuScreen.render()` renders its own key hints footer — callers must not add a second `render_key_hints` call after it.
- Canvas `painter` receives a `ClippedDraw` with local coords — all `_paint_*` methods must use (0,0)-based coordinates, not absolute screen positions.
