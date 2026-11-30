# UI Layer — `flint/ui/`

This layer is a thin **adapter** that wires Flint's HAL and `FlintContext` into the `pixie` UI kit. The actual widgets, screens, navigation stack, focus management, and rendering logic all live in `pixie/`. Code in `flint/ui/` exists only to bridge the two.

See [pixie/CLAUDE.md](../../pixie/CLAUDE.md) for the full kit reference: widget catalog, screen catalog, draw-free rule, input model, token system, and extraction-readiness checklist.

## What lives here

| File | Role |
|------|------|
| `app_shell.py` | `AppShell` subclass — constructs `_FlintStatusProvider` and `_FlintCapabilities` from `FlintContext`, passes `ScaledDraw` as the draw factory |
| `tool_screen.py` | `ToolScreen` — wraps a `FlintTool` as a pixie `Screen`; calls `init/deinit`, catches errors, renders error overlay |
| `hw_settings_base.py` | `HwSettingsBase` — extends `FormScreenBase` for per-category hardware config (IR, GPS, BLE, …) |
| `theme.py` | `Theme` frozen dataclass (re-exports tokens from `pixie.tokens` and `flint.display.theme`) |
| `screens/bootstrap_screen.py` | `BootstrapScreen` — injects Flint `VERSION` and mascot image into the pixie splash screen |
| `nav_stack.py` | Re-export of `pixie.NavStack` |
| `primitives.py` | Re-export of `pixie.primitives` |
| `focus.py` | Re-export of `pixie.FocusRing` |
| `key_hints.py` | Re-export of `pixie.render_key_hints`, `HINT_H`, `pixie.render_action_bar` and `ACTION_BAR_H` |
| `status_bar.py` | Re-export of `pixie.StatusBar` |

## Render scale and LogicalImage (ADR-0013)

When `render_scale > 1` (HiDPI emulator), `AppShell` wraps the physical PIL canvas in a `LogicalImage` proxy and passes it as `img` to `screen.render()`. The proxy reports logical dimensions (`320×170`) regardless of the actual physical canvas size.

- `img.width` / `img.height` always equal `caps.display_width` / `caps.display_height`.
- All `draw.*` calls receive logical coordinates; `ScaledDraw` scales them to physical pixels.
- Raw PIL ops on `img` (`tobytes`, `getpixel`, `putpixel`, direct array access) are banned — the object may not be a bare `PIL.Image`.
- The supported overlay pattern (`Image.new("RGBA", img.size, …)` + `img.paste(overlay, mask=overlay)`) works correctly through `LogicalImage`.
- Hardware target (`scale=1`) is unaffected — `img` remains a bare `PIL.Image`.

See `pixie/CLAUDE.md` for the full rule set applied to screen and widget authors.

## How Flint wires providers into pixie

```python
# flint/ui/app_shell.py (simplified)
class AppShell(_PixieAppShell):
    def __init__(self, stack, theme, ctx):
        super().__init__(
            stack=stack,
            theme=theme,
            status=_FlintStatusProvider(ctx),   # battery, icons, time via HAL
            caps=_FlintCapabilities(ctx),        # has_keyboard, display size via HAL
            draw_factory=_scaled_draw_factory,   # returns ScaledDraw(img)
        )
```

`_FlintStatusProvider` reads `ctx.hal.battery_level()`, `ctx.status_icons`, and wall time.
`_FlintCapabilities` delegates to `ctx.capabilities`.
`ScaledDraw` handles DPI scaling between the emulator window and the physical display buffer.

## Tool screen

`ToolScreen` is how the shell layer promotes a `FlintTool` into a navigable screen:

- `__init__` calls `tool.init(ctx)` and catches exceptions → renders an error overlay
- `render` delegates to `tool.render(draw, img)`
- `on_key` delegates to `tool.on_key(ctx, key)` and watches for `"BACK"`
- `destroy` calls `tool.deinit(ctx)` (idempotent)

Tools do **not** instantiate `ToolScreen` — the shell layer does.

## Hardware settings screens

`HwSettingsBase` extends `FormScreenBase` for per-category hardware configuration. Declare three class-level attributes; the base handles source selection, pin rows, and persistence:

```python
class IrSettingsTool(HwSettingsBase):
    hw_category     = "ir"        # key in HwConfig
    pins_class      = IrPins      # frozen dataclass driving the pin form
    board_pins_attr = "ir_pins"   # attribute on BoardProfile
```

`Onboard / External / None` source selection is automatic. SAVE persists to `HwConfigStore`.

## Import convention for tools

Tools import pixie screens and widgets directly from `pixie`, and flint-specific adapters from `flint.ui`:

```python
# pixie screens and widgets — import directly
from pixie.screens.param_screen import ParamScreen, ParamDef
from pixie.screens.output_screen import OutputScreen
from pixie.widgets import Canvas, Button, TextInput

# flint.ui adapters — for things that need FlintContext or flint-specific wiring
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.key_hints import render_key_hints, render_action_bar, HINT_H
from flint.ui.theme import Theme
from flint.ui.focus import FocusRing
```

## Theme

`Theme` is a frozen dataclass of tokens consumed by `AppShell`, `StatusBar`, `FormScreenBase`, and `ToolScreen`. Import color primitives from `flint.display.theme`; import layout/typography tokens via `Theme`. Never hardcode hex values or raw pixel constants in tool or screen code.

## Device capabilities

```python
ctx.capabilities.has_keyboard   # True on Cardputer / emulator; False on flipperone
ctx.capabilities.display_width  # 320
ctx.capabilities.display_height # 170
```

Pass `has_keyboard` to `TextInput.render()` and `TextInput.on_key()`. Do not assume keyboard availability.
