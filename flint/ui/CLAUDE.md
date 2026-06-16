# UI Layer: Screens, Widgets & Design Rules

This layer owns all visual output: screens, widgets, focus management, drawing primitives, and key hint rendering. Tools consume this layer — they do not draw directly to PIL outside of `render()`.

## Widget library — `flint/ui/widgets/`

| Widget | Description |
|--------|-------------|
| `StatCard` | Label + value card |
| `StatsGrid` | 2×2 grid of StatCards |
| `Sparkline` | Minimal line mini-chart |
| `LineChart` | Full line chart with axes |
| `ScrollableTable` | Tabular data with scroll |
| `StringEditor` | In-place string editor (directional or keyboard) |
| `Button` | Focusable activatable element |
| `TextInput` | Labeled text field, adapts to keyboard availability |
| `SelectField` | LEFT/RIGHT enum picker |
| `Modal` | Confirmation overlay (title + message + YES/NO) |
| `draw_scrollbar` | Standalone function — vertical scrollbar, renders only when `total > visible` |

All widgets follow the `Widget` protocol: `render(draw, img, rect)`. Interactive widgets (`Button`, `TextInput`, `SelectField`) also expose `on_key(key) -> bool`, returning `True` when the key was consumed.

## Screens — `flint/ui/screens/`

| Screen | Description |
|--------|-------------|
| `FormScreenBase` | Base class for key-value forms; owns header, scrollable rows, button row, scrollbar, and key-hint footer. Subclass it — do not duplicate its logic. |
| `ParamScreen` | Form with multiple `ParamDef` fields and a RUN button (thin wrapper over `FormScreenBase`) |
| `OutputScreen` | Scrollable text output from a subprocess |
| `RichOutputScreen` | Multi-page widget layout for structured data |
| `CarouselScreen` | LEFT/RIGHT paginated layout for multi-view tools |
| `FileBrowserScreen` | Directory/file navigator with scroll |
| `ListMenuScreen` | Scrollable labeled list picker |
| `BootstrapScreen` | Startup splash / loading screen |
| `WarningScreen` | Full-screen authorization gate; blocks tool until user presses OK |

Choose the screen type that matches the data. Do not build custom layouts when an existing screen covers the use case.

`ParamDef` is an alias for `FormRow` (imported from `form_screen_base`). Use either name; they are the same type.

## Hardware settings screens — `flint/ui/hw_settings_base.py`

`HwSettingsBase` extends `FormScreenBase` for per-category hardware configuration (IR, GPS, BLE, etc.).

Declare three class-level attributes; the base handles everything else:

```python
class IrSettingsTool(HwSettingsBase):
    hw_category   = "ir"           # key in HwConfig
    pins_class    = IrPins         # frozen dataclass driving the pin form
    board_pins_attr = "ir_pins"    # attribute on BoardProfile
```

Source selector (`Onboard` / `External` / `None`) is automatic; pin rows appear or hide based on selection; SAVE persists to `HwConfigStore`.

## Screen protocol — `flint/ui/screen.py`

```python
class Screen(Protocol):
    @property
    def module_name(self) -> str: ...
    def render(self, draw, img, theme): ...
    def on_key(self, key) -> str | None: ...
```

`module_name` is shown in the `StatusBar`. Return `"BACK"` from `on_key` to tell `AppShell` to pop the screen.

## App shell & navigation — `flint/ui/app_shell.py`, `flint/ui/nav_stack.py`

`NavStack` is a simple push/pop stack of `Screen` objects.

`AppShell` owns the `NavStack` and drives the render/input loop:

- `AppShell.render()` → calls `screen.render(draw, img, theme)`, then overlays `StatusBar`
- `AppShell.on_key(key)` → delegates to the top screen; pops on `"BACK"` result
- Screens that return `"RELOAD"` bubble it up to the shell main loop

Never manage the stack manually in tool code — push/pop through `AppShell` or the shell layer.

## Status bar — `flint/ui/status_bar.py`

`StatusBar.render(draw, img, theme, ...)` draws the fixed top header: module name (left), battery + time (right), FA icon glyphs for status icons (e.g. web server active).

Status icons are sourced from `ctx.status_icons` (a list of FA glyph strings). `AppShell` passes them automatically.

## Theme — `flint/ui/theme.py`

`Theme` is a frozen dataclass of tokens consumed by `AppShell`, `StatusBar`, `FormScreenBase`, and `ToolScreen`:

```python
@dataclass
class Theme:
    bg, fg, accent, muted, status_bg   # color tuples
    font_size_xs/sm/md/lg/icon         # px sizes
    status_bar_h, module_label_h       # layout heights
    padding_x, padding_y               # spacing
    carousel_arrow_w                   # carousel layout
```

Import color primitives from `flint.display.theme`; import layout/typography tokens via `Theme`. Never hardcode hex values or raw px constants in tool or screen code.

## Tool screen — `flint/ui/tool_screen.py`

`ToolScreen` wraps a `FlintTool` as a `Screen`:

- Calls `tool.init(ctx)` in `__init__`; catches exceptions and renders an error overlay
- Delegates `render`, `on_key`, `is_text_editing`, and `destroy` → `tool.deinit`

Tools do **not** instantiate `ToolScreen` themselves — the shell layer does.

## Focus management — `flint/ui/focus.py`

`FocusRing` tracks which item has focus in a multi-element form:

```python
ring = FocusRing(count=3)
# in on_key:
if ring.wrap(key):      # UP/DOWN consumed by ring
    return
ring.is_focused(0)      # True if item 0 has focus
```

Use `FocusRing` for any screen with more than one interactive element. Never manage focus manually with index variables.

`FormScreenBase` handles focus internally — do not add a `FocusRing` on top of it.

## Drawing primitives — `flint/ui/primitives.py`

`draw_button`, `draw_badge`, `draw_card`, `draw_alert`, `draw_tool_header` — semantic UI components.

These live in `flint.ui.primitives`, **not** in `flint.display.theme`. `theme.py` holds only tokens (colors, `SPACE`, `TEXT_SIZE`) and font loading.

## Key hints — `flint/ui/key_hints.py`

```python
render_key_hints(draw, img, hints=[("OK", "Run"), ("BACK", "Cancel")], has_keyboard=False)
```

Renders a consistent footer bar. Reserve `HINT_H = 13` px at the bottom of the content area. Every screen that accepts input must call this — never hardcode `"[OK] ..."` strings in `render()`.

`FormScreenBase` calls `render_key_hints` automatically via `_key_hints()`. Override `_key_hints()` in subclasses to change the footer entries.

## Color and typography tokens — `flint/display/theme.py`

Import all colors and `TEXT_SIZE` from `flint.display.theme`. No hardcoded hex values anywhere in UI or tool code.

## Device capabilities

```python
ctx.capabilities.has_keyboard   # True on Cardputer / emulator; False on flipperone
ctx.capabilities.display_width  # 320
ctx.capabilities.display_height # 170
```

Pass `has_keyboard` to `TextInput.render()` and `TextInput.on_key()`. Do not assume keyboard availability.
