# UI Refactor — Single-Focus Firmware Interface

**Date:** 2026-05-28  
**Status:** Approved  
**Scope:** `flint/ui/` (new), `flint/shell/` (refactored)

---

## Goal

Refactor the menu system from a two-level list (category → tool list) into a single-focus, state-machine-driven interface modeled after embedded/handheld firmware. Navigation becomes a horizontal carousel. Layout is split into fixed regions. A theme system controls colors, typography, and spacing.

No changes to `tools/`, `flint/core/`, `flint/hal/`, `flint/input/`, `flint/web/`, or `flint/main.py`.

---

## Display constraints

- Resolution: 320×170 px (logical space, same as today)
- Target FPS: 30 (unchanged)
- Rendering: PIL Image → `ScaledDraw` → display (unchanged)

---

## Layout regions

All heights are defined in `Theme` — no hard-coded values in rendering code.

```
┌──────────────────────────────────────┐  y=0
│  STATUS BAR         (status_bar_h)   │
├──────────────────────────────────────┤  y=status_bar_h
│                                      │
│  <    MAIN AREA (icon + label)    >  │  height = 170 - status_bar_h - module_label_h
│                                      │
├──────────────────────────────────────┤  y=170-module_label_h
│         MODULE LABEL                 │
└──────────────────────────────────────┘  y=170
```

### Status bar
- Fixed at top, always visible, rendered last (nothing overdaws it).
- Content: module name (left), clock (right), battery (right of clock).
- Clock sourced from `datetime.now()` initially; `hal.clock()` when HAL exposes it.
- Battery sourced from `hal.battery_level()` if available, otherwise omitted.

### Main area
- Single focused element: icon (Unicode character or None) centered above label.
- No tables, no lists, no multiple competing elements.
- Left/right navigation arrows always visible in the lateral margins (`carousel_arrow_w` px each side).

### Module label
- Short centered text at the bottom identifying the current screen.
- Set by each `Screen` via a `module_name` property.

---

## Theme

```python
@dataclass
class Theme:
    # Colors
    bg: tuple[int,int,int]            = (0, 0, 0)
    fg: tuple[int,int,int]            = (220, 220, 220)
    accent: tuple[int,int,int]        = (255, 255, 100)
    muted: tuple[int,int,int]         = (120, 120, 120)
    status_bg: tuple[int,int,int]     = (20, 20, 20)

    # Typography (px sizes for PIL ImageFont)
    font_size_sm: int  = 10
    font_size_md: int  = 12
    font_size_lg: int  = 16

    # Spacing
    status_bar_h: int    = 14
    module_label_h: int  = 18
    padding_x: int       = 8
    padding_y: int       = 4
    carousel_arrow_w: int = 12
```

- A default `Theme()` is instantiated in `theme.py` and used if no theme is passed to `Shell`.
- Future themes loaded via `Theme(**dict)` from a JSON/TOML file on the device.
- `Shell.__init__` accepts `theme: Theme | None = None`.

---

## Module structure

### New: `flint/ui/`

| File | Responsibility |
|------|---------------|
| `flint/ui/theme.py` | `Theme` dataclass |
| `flint/ui/screen.py` | `Screen` Protocol — `render(draw, img, theme)` + `on_key(key)` + `module_name: str` |
| `flint/ui/nav_stack.py` | `NavStack` — generic screen stack with `push/pop/top/depth` |
| `flint/ui/status_bar.py` | `StatusBar` — renders into status bar region |
| `flint/ui/app_shell.py` | `AppShell` — orchestrates regions, delegates input |
| `flint/ui/carousel.py` | `CarouselScreen` — horizontal carousel, reusable |
| `flint/ui/tool_screen.py` | `ToolScreen` — wraps `FlintTool`, implements `Screen` |

### Refactored: `flint/shell/`

| File | Change |
|------|--------|
| `flint/shell/shell.py` | Thin wrapper: mounts `AppShell`, builds home carousel, exposes `on_key/render/exit` |
| `flint/shell/menu.py` | Deleted — replaced by `CarouselScreen` |
| `flint/shell/tool_screen.py` | Deleted — replaced by `flint/ui/tool_screen.py` |

---

## Screen protocol

```python
class Screen(Protocol):
    module_name: str

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Theme) -> None: ...
    def on_key(self, key: str) -> None: ...
```

All screens implement this protocol. `AppShell` only knows about `Screen` — never about specific screen types.

---

## NavStack

```python
class NavStack:
    def push(self, screen: Screen) -> None: ...
    def pop(self) -> Screen | None: ...
    def top(self) -> Screen | None: ...
    def depth(self) -> int: ...
```

- `AppShell.on_key` handles `BACK` by calling `stack.pop()` when `depth > 1`.
- All other keys are forwarded to `stack.top().on_key(key)`.
- Empty stack (`top() is None`) renders an idle/blank state.

---

## CarouselScreen

```python
@dataclass
class CarouselItem:
    label: str
    icon: str | None = None   # Unicode character or None

class CarouselScreen:
    def __init__(
        self,
        items: list[CarouselItem],
        on_select: Callable[[int], None],
        module_name: str = "",
    ): ...
```

### Navigation

| Key | Action |
|-----|--------|
| LEFT | `index = (index - 1) % len(items)` — wraps circular |
| RIGHT | `index = (index + 1) % len(items)` — wraps circular |
| OK | `on_select(index)` |
| BACK | handled by `AppShell` (pop) |

- Arrows `<` and `>` always visible in `carousel_arrow_w` margin areas.
- Navigation is always circular (wrap=True, no clamp).

### Render layout (main area)

```
   <    [icon centered]    >
        label centered
```

- Icon rendered at vertical center minus half line height, horizontally centered.
- Label rendered below icon, horizontally centered.
- If `icon is None`, label is vertically centered alone.
- Position indicators (dots `●○○`) rendered below label: `show_dots: bool = True`.

---

## AppShell

```python
class AppShell:
    def __init__(self, stack: NavStack, theme: Theme, ctx: FlintContext): ...

    def on_key(self, key: str) -> None:
        if key == "BACK" and self._stack.depth() > 1:
            screen = self._stack.pop()
            if hasattr(screen, "destroy"):
                screen.destroy()   # ToolScreen releases tool resources
        elif self._stack.top():
            self._stack.top().on_key(key)

    def render(self) -> Image.Image:
        img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
        draw = ScaledDraw(img)
        # 1. fill background
        draw.rectangle([0, 0, DISPLAY_WIDTH, DISPLAY_HEIGHT], fill=theme.bg)
        # 2. render active screen into main area
        if self._stack.top():
            self._stack.top().render(draw, img, theme)
        # 3. render status bar on top (always visible)
        self._status_bar.render(draw, img, theme, ...)
        # 4. render module label at bottom
        self._render_module_label(draw, theme)
        return img
```

Status bar is rendered after the active screen — nothing can overdraw it.

---

## ToolScreen

```python
class ToolScreen:
    def __init__(self, tool: FlintTool, ctx: FlintContext): ...

    @property
    def module_name(self) -> str:
        return self._tool.name

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Theme) -> None:
        self._tool.render(draw, img)   # tool draws as today — no changes to tool API

    def on_key(self, key: str) -> None:
        on_key = getattr(self._tool, "on_key", None)
        if callable(on_key):
            on_key(self._ctx, key)

    def destroy(self) -> None:
        self._tool.deinit(self._ctx)
        self._ctx.tool_id = ""
```

**No existing tool needs to change.** The `FlintTool` contract (`render(draw, img)`) is preserved exactly.

---

## Shell (thin wrapper)

```python
class Shell:
    def __init__(self, ctx: FlintContext, registry: Registry, theme: Theme | None = None):
        theme = theme or Theme()
        stack = NavStack()
        stack.push(_build_home_carousel(registry, stack, ctx))
        self._app_shell = AppShell(stack, theme, ctx)
        self._running = True

    def on_key(self, key: str) -> None:
        self._app_shell.on_key(key)

    def render(self) -> Image.Image:
        return self._app_shell.render()

    def exit(self) -> None:
        self._running = False
```

`_build_home_carousel` builds the category `CarouselScreen` with:
- `on_select` → `stack.push(CarouselScreen(tools_in_category, on_select=open_tool))`
- inner `on_select` → `stack.push(ToolScreen(tool, ctx))`

`main.py` is unchanged.

---

## Navigation flow

```
NavStack at startup:
  [0] CarouselScreen(categories)         ← HOME

User presses RIGHT/LEFT:
  → index cycles through categories (circular)

User presses OK on "WiFi":
  stack.push(CarouselScreen(wifi_tools))
  [0] CarouselScreen(categories)
  [1] CarouselScreen(wifi_tools)         ← active

User presses OK on "WiFi Scan":
  stack.push(ToolScreen(wifi_scan, ctx))
  [0] CarouselScreen(categories)
  [1] CarouselScreen(wifi_tools)
  [2] ToolScreen(wifi_scan)              ← active

User presses BACK:
  stack.pop()
  [0] CarouselScreen(categories)
  [1] CarouselScreen(wifi_tools)         ← active

User presses BACK again:
  stack.pop()
  [0] CarouselScreen(categories)         ← active (HOME)

User presses BACK at HOME:
  depth == 1, AppShell does not pop (stays at HOME)
```

---

## Tests

- `test_nav_stack.py` — push/pop/top/depth, empty stack behavior.
- `test_carousel.py` — circular navigation, on_select callback, render output (PIL snapshot or mock draw).
- `test_app_shell.py` — BACK at depth 1 does not pop, BACK at depth 2 pops, key forwarding.
- `test_theme.py` — default instantiation, override via dict.
- Existing `test_shell.py` — updated to exercise the new thin wrapper.

---

## Out of scope

- No changes to `tools/`, `flint/core/`, `flint/hal/`, `flint/input/`, `flint/web/`.
- No new tool icons provided — tools keep `icon = None` until individually updated.
- No file-based theme loading in this iteration — `Theme(**dict)` is the interface; the loader is future work.
- No animations or transition effects.
