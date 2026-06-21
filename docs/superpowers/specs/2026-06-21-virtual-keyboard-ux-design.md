# Virtual Keyboard UX Improvement

**Date:** 2026-06-21  
**Status:** Approved  
**Scope:** `pixie/screens/virtual_keyboard_screen.py`, `pixie/text_entry.py`, `pixie/screens/form_screen_base.py`, `pixie/widgets/text_input.py`, 3 tool callers

---

## Problem

The virtual keyboard screen feels visually flat and disconnected from the rest of the FLINT interface. Two specific issues:

1. **No visual identity on keys** — focused key uses a solid `accent` fill but no glow or depth effect; normal keys have a plain `STONE_700` border. The result looks generic, not firmware/hacker-device.
2. **Missing context in header** — the screen title shows only the field name (e.g. `"Password"`). The user cannot tell which tool or form triggered the keyboard.

---

## Design

### 1. Glow effect on focused key

The focused key gains a diffuse LED-style glow using an RGBA overlay (ADR-0013 safe pattern):

```python
def _draw_glow(img, x, y, w, h, color_rgb, alpha=60, spread=3):
    overlay = Image.new("RGBA", (img.width, img.height), (0, 0, 0, 0))
    gx, gy = x - spread, y - spread
    gw, gh = w + spread * 2, h + spread * 2
    ImageDraw.Draw(overlay).rectangle([gx, gy, gx + gw, gy + gh],
                                       fill=(*color_rgb, alpha))
    img.paste(overlay, (0, 0), overlay)
```

- **Focused key:** `spread=3`, `alpha=60`, color = `t.accent` as `(r, g, b)` tuple (parse from hex string if needed)
- **Text input field border:** `spread=2`, `alpha=40`, color = `t.accent` RGB (subtler — does not compete with key glow)
- **Normal keys:** border changes from `STONE_700` to `STONE_800` to increase contrast with the focused state

The `accent` color comes from `ThemeProvider` — the glow follows the theme automatically. No hex values hardcoded.

Visual result:

```
┌─ WiFi Manager › Password ───────────────────┐
│                                              │
│ ···········································  │  ← soft glow border
│ · hunter2_                                · │
│ ···········································  │
│                                              │
│   1 2 3 4 5 6 7 8 9 0                       │
│   q w e r t y u i o p                       │
│   a s d f[g]h j k l                         │  ← glow halo around 'g'
│   z x c v b n m                             │
│        SPC  ⌫  OK                           │
└──────────────────────────────────────────────┘
  [▲▼◄►] Move  [OK] Type  [KEY1] Shift  [BACK] Cancel
```

### 2. Breadcrumb context in header

`VirtualKeyboardScreen` gains an optional `context` parameter. When set, the rendered title becomes `f"{context} › {title}"`. When empty, behavior is identical to today.

Example: `context="WiFi Manager"`, `title="Password"` → header shows `WiFi Manager › Password`.

---

## API Changes

All new parameters are optional with `default=""` — no breaking changes.

```python
# pixie/screens/virtual_keyboard_screen.py
VirtualKeyboardScreen(title, initial, on_submit, module_name, context="")

# pixie/text_entry.py
open_text_entry(title, initial, on_submit, has_keyboard, context="")

# pixie/widgets/text_input.py
TextInput(label, value, mask=False, context="")
```

`FormScreenBase` propagates `self._title` as `context` internally — no change to its public API or to `ParamScreen`.

---

## Caller Updates

| File | Change |
|------|--------|
| `tools/wifi/wifi_manager.py` | `open_text_entry(..., context="WiFi Manager")` |
| `tools/rf/nrf24_mousejack.py` | `open_text_entry(..., context="MouseJack")` |
| `tools/system/file_manager.py` | `open_text_entry(..., context="File Manager")` |
| `tools/system/web_server_tool.py` | `TextInput(..., context="Web Server")` × 2 |
| `pixie/screens/form_screen_base.py` | pass `context=self._title` to `open_text_entry` |

---

## Verification gates

All gates must pass before the implementation is considered complete:

1. **ui-review** — run the `ui-review` skill on `VirtualKeyboardScreen` after implementation; fix every issue raised before proceeding.
2. **`make lint`** — ruff + mypy clean, including any pre-existing errors in touched files.
3. **`make test`** — full pytest suite passes.
4. **`make test-pixie`** (or equivalent pixie-scoped test run) — pixie unit tests pass.

Pre-existing lint or test failures in files touched by this work must be fixed as part of this task, not deferred.

## Constraints

- All drawing must go through `draw.*` or `img.paste(rgba, mask)` — no raw PIL ops on `img` (ADR-0013).
- `_draw_glow` must only be called with an RGBA overlay and a mask — never `img.paste(rgb)` without mask.
- No new dependencies. Pillow's `Image.new("RGBA", ...)` is already available.

---

## Out of Scope

- Flash animation on key press (identified as follow-up, low priority)
- Changes to `StringEditor` inline editing mode (used when `has_keyboard=True`)
- New key layout or navigation changes
