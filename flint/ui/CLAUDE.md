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

All widgets follow the `Widget` protocol: `render(draw, img, rect)`. Interactive widgets (`Button`, `TextInput`, `SelectField`) also expose `on_key(key) -> bool`, returning `True` when the key was consumed.

## Screens — `flint/ui/screens/`

| Screen | Description |
|--------|-------------|
| `ParamScreen` | Form with multiple `ParamDef` fields and a RUN button |
| `OutputScreen` | Scrollable text output from a subprocess |
| `RichOutputScreen` | Multi-page widget layout for structured data |
| `CarouselScreen` | LEFT/RIGHT paginated layout for multi-view tools |
| `FileBrowserScreen` | Directory/file navigator with scroll |
| `ListMenuScreen` | Scrollable labeled list picker |
| `BootstrapScreen` | Startup splash / loading screen |

Choose the screen type that matches the data. Do not build custom layouts when an existing screen covers the use case.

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

## Drawing primitives — `flint/ui/primitives.py`

`draw_button`, `draw_badge`, `draw_card`, `draw_alert` — semantic UI components.

These live in `flint.ui.primitives`, **not** in `flint.display.theme`. `theme.py` holds only tokens (colors, `SPACE`, `TEXT_SIZE`) and font loading.

## Key hints — `flint/ui/key_hints.py`

```python
render_key_hints(draw, img, hints=[("OK", "Run"), ("BACK", "Cancel")], has_keyboard=False)
```

Renders a consistent footer bar. Reserve `HINT_H = 13` px at the bottom of the content area. Every screen that accepts input must call this — never hardcode `"[OK] ..."` strings in `render()`.

## Color and typography tokens — `flint/display/theme.py`

Import all colors and `TEXT_SIZE` from `flint.display.theme`. No hardcoded hex values anywhere in UI or tool code.

## Device capabilities

```python
ctx.capabilities.has_keyboard   # True on Cardputer / emulator; False on flipperone
ctx.capabilities.display_width  # 320
ctx.capabilities.display_height # 170
```

Pass `has_keyboard` to `TextInput.render()` and `TextInput.on_key()`. Do not assume keyboard availability.
