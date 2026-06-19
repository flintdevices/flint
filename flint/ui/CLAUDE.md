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
| `screens/` | Re-exports pixie screens; tools import from `flint.ui.screens`, not `pixie.screens` directly |
| `widgets/` | Re-exports pixie widgets; tools import from `flint.ui.widgets`, not `pixie.widgets` directly |
| `nav_stack.py` | Re-export of `pixie.NavStack` |
| `primitives.py` | Re-export of `pixie.primitives` |
| `focus.py` | Re-export of `pixie.FocusRing` |
| `key_hints.py` | Re-export of `pixie.render_key_hints` and `HINT_H` |
| `status_bar.py` | Re-export of `pixie.StatusBar` |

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

Tools and screens import from the `flint.ui` namespace, not from `pixie` directly:

```python
# correct
from flint.ui.screens import ParamScreen, ParamDef
from flint.ui.widgets import Canvas, Button, TextInput
from flint.ui.primitives import draw_tool_header
from flint.ui.key_hints import render_key_hints, HINT_H

# wrong — bypasses the adapter layer
from pixie.screens.param_screen import ParamScreen
```

This keeps the adapter as the single seam. If pixie is ever extracted into its own package, only the re-export files in `flint/ui/` need updating.

## Theme

`Theme` is a frozen dataclass of tokens consumed by `AppShell`, `StatusBar`, `FormScreenBase`, and `ToolScreen`. Import color primitives from `flint.display.theme`; import layout/typography tokens via `Theme`. Never hardcode hex values or raw pixel constants in tool or screen code.

## Device capabilities

```python
ctx.capabilities.has_keyboard   # True on Cardputer / emulator; False on flipperone
ctx.capabilities.display_width  # 320
ctx.capabilities.display_height # 170
```

Pass `has_keyboard` to `TextInput.render()` and `TextInput.on_key()`. Do not assume keyboard availability.
