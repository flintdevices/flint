# Flipper Theme & Automatic Theme Propagation

**Date:** 2026-05-30  
**Status:** Approved

---

## Problem

1. The existing themes (`dark-cyan`, `dark-green`, `light`) are applied to menus but not to tool screens or infrastructure screens (e.g. `OutputScreen`, `ParamScreen`). These screens create a default `Theme()` internally, ignoring the user's preference.
2. There is no "flipper" theme inspired by the Flipper Zero device's amber-on-dark LCD aesthetic.

---

## Goal

- Add a `"flipper"` theme with authentic Flipper Zero visual identity.
- Ensure the active theme is automatically available everywhere — tools, infrastructure screens, and shell — with no manual wiring per caller.

---

## Approach: `ctx.theme` as single source of truth

### New color tokens — `flint/display/theme.py`

```python
FLIPPER_BG     = (18,  12,  8)    # near-black warm background
FLIPPER_FG     = (255, 165,  0)   # amber orange — primary text
FLIPPER_ACCENT = (255, 200, 50)   # yellow-amber — focus/highlight
FLIPPER_MUTED  = (120,  75, 10)   # dark orange — secondary text
FLIPPER_STATUS = (10,   7,  4)    # status bar background
```

### `Prefs.resolve_theme()` — `flint/core/prefs.py`

Add `"flipper"` palette entry:

```python
"flipper": dict(
    bg=FLIPPER_BG, fg=FLIPPER_FG, accent=FLIPPER_ACCENT,
    muted=FLIPPER_MUTED, status_bg=FLIPPER_STATUS,
),
```

### `SettingsTool` — `tools/system/settings.py`

Add `"flipper"` to `_THEME_CHOICES`:

```python
_THEME_CHOICES = ["dark-cyan", "dark-green", "light", "flipper"]
```

### `FlintContext` — `flint/core/context.py`

Add `theme` field (optional, defaults to `Theme()`):

```python
from flint.ui.theme import Theme

@dataclass
class FlintContext:
    hal: "FlintHAL"
    theme: Theme = field(default_factory=Theme)
    ...
```

### `AppShell` — `flint/ui/app_shell.py`

Set `ctx.theme` on construction and on reload:

```python
def __init__(self, stack, theme, ctx):
    ...
    ctx.theme = theme  # wire immediately

# When theme changes (RELOAD), caller must update both self._theme and ctx.theme.
```

### `ToolScreen` — `flint/ui/tool_screen.py`

Pass `ctx.theme` as optional third argument to `tool.render()`:

```python
def render(self, draw, img, theme):
    self._tool.render(draw, img, theme)
```

Tools that don't accept `theme` continue working — the argument is ignored. Tools that want theming add `theme=None` to their signature.

### Infrastructure screens

`OutputScreen`, `ParamScreen`, `RichOutputScreen` already accept `theme` as an argument. Their callers (inside tools) should pass `ctx.theme`. No changes needed to the screen classes themselves — only to the tools that instantiate them.

`SettingsTool` uses hardcoded `BG_PRIMARY`, `BG_SECONDARY`, `STONE_700`, `TEXT_ACCENT` directly in `render()`. These will be replaced with `theme.*` tokens sourced from `ctx.theme` (injected via a `theme` parameter on `render()`).

---

## Affected files

| File | Change |
|------|--------|
| `flint/display/theme.py` | Add `FLIPPER_*` color tokens |
| `flint/core/prefs.py` | Add `"flipper"` palette to `resolve_theme()` |
| `flint/core/context.py` | Add `theme: Theme` field |
| `flint/ui/app_shell.py` | Set `ctx.theme = theme` on init and reload |
| `flint/ui/tool_screen.py` | Forward `theme` to `tool.render(draw, img, theme)` |
| `tools/system/settings.py` | Add `"flipper"` to choices; use `ctx.theme` in `render()` |

---

## What does NOT change

- The `Theme` dataclass — no new fields required.
- The tool contract — `render(draw, img)` remains valid; `theme` is an optional third argument.
- Infrastructure screens (`OutputScreen`, `ParamScreen`, `RichOutputScreen`) — no changes to their class signatures.
- Existing themes (`dark-cyan`, `dark-green`, `light`) — unchanged.

---

## Testing

- `make test` must pass (registry validation, existing unit tests).
- `make lint` must pass clean.
- Manual: cycle through all 4 themes in Settings; verify flipper theme renders amber on all screens including OutputScreen.
