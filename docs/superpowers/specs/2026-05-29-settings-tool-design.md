# Settings Tool & List Menu Mode — Design Spec

**Date:** 2026-05-29  
**Status:** Approved

## Overview

Add a `SettingsTool` under `tools/system/` that lets the user configure app-wide preferences (theme palette and menu mode). Preferences persist across reboots via a JSON file. A new `ListMenuScreen` provides a list-style alternative to the existing carousel menu, selectable via settings.

---

## 1. PrefsStore (`flint/core/prefs.py`)

A lightweight singleton that reads and writes `~/.flint/prefs.json`.

**Schema:**
```json
{
  "theme": "dark-cyan",
  "menu_mode": "carousel"
}
```

**API:**
```python
@dataclass
class Prefs:
    theme: str = "dark-cyan"       # "dark-cyan" | "dark-green" | "light"
    menu_mode: str = "carousel"    # "carousel" | "list"

    def resolve_theme(self) -> Theme: ...

class PrefsStore:
    @staticmethod
    def load() -> Prefs: ...   # reads ~/.flint/prefs.json; returns defaults on missing/corrupt
    @staticmethod
    def save(prefs: Prefs) -> None: ...
```

`PrefsStore.load()` is called once at boot by the shell. Any tool can call `PrefsStore.load()` to read current prefs.

---

## 2. Theme Resolution (`flint/core/prefs.py`)

`Prefs.resolve_theme()` maps palette name → `Theme` dataclass instance:

| Name | bg | fg | accent |
|------|----|----|--------|
| `dark-cyan` | `BG_PRIMARY` | `TEXT_PRIMARY` | `CYAN_500` (current default) |
| `dark-green` | `BG_PRIMARY` | `TEXT_PRIMARY` | `SUCCESS` |
| `light` | `STONE_050` | `VOID` | `CYAN_700` |

The shell instantiates `Theme` once via `prefs.resolve_theme()` and passes it to screens. No global mutable theme state. Theme is reloaded only when the shell handles a `"RELOAD"` return value from a tool.

---

## 3. ListMenuScreen (`flint/ui/screens/list_menu_screen.py`)

A scrollable list of tools grouped by category, as an alternative to the carousel.

**Layout:**
- **Header:** current category name + total count
- **Rows:** icon (if available) + tool name; selected row highlighted with `STONE_700` background
- **Scrollbar:** right edge via existing `draw_scrollbar`
- **Footer:** key hints via `render_key_hints` — `("OK", "Open")`, `("◄ ►", "Category")`, `("BACK", "Exit")`

**Navigation:**
- `UP` / `DOWN`: move selection within category
- `LEFT` / `RIGHT`: switch category (wraps)
- `OK`: activate selected tool
- `BACK`: exit to parent

**Public interface:** identical to the carousel — shell calls `on_key(key)` and `render(draw, img)` without knowing which mode is active. Returns tool id string on `OK`, `"BACK"` on back.

Uses `FocusRing` for selection tracking and existing `draw_scrollbar` widget.

---

## 4. SettingsTool (`tools/system/settings.py`)

A standard `@flint_tool` class with its own render logic (not `ParamScreen` — different semantics: no RUN button).

**Layout:**
- **Header:** "SETTINGS" label, styled like `AboutTool`
- **Rows:** two config rows, each label + `SelectField` value:
  - `THEME`: cycles `dark-cyan` → `dark-green` → `light`
  - `MENU`: cycles `carousel` → `list`
- Selected row highlighted (same style as `ParamScreen`)
- **Footer:** `render_key_hints` — `("OK", "Save")`, `("BACK", "Cancel")`, `("◄ ►", "Change")`

**Key handling:**
- `UP` / `DOWN`: move between rows
- `LEFT` / `RIGHT`: cycle value for selected row
- `OK`: call `PrefsStore.save(prefs)`, return `"RELOAD"` to shell
- `BACK`: discard changes, return `"BACK"`

**Shell side:** when a tool returns `"RELOAD"`, the shell calls `PrefsStore.load()`, resolves the new theme, and reinstantiates the menu screen (carousel or list based on `menu_mode`).

---

## 5. Shell Integration

Two changes to the shell state machine:

1. **Boot:** call `PrefsStore.load()` → `prefs.resolve_theme()` → pass `Theme` to all screens; instantiate `CarouselMenuScreen` or `ListMenuScreen` based on `prefs.menu_mode`.
2. **"RELOAD" handling:** when any tool returns `"RELOAD"`, re-run step 1 and return to menu.

---

## Out of Scope (v1)

- Live theme preview (no hot-reload within the settings screen itself)
- Per-tool theme overrides
- Custom accent color picker
- Settings categories / pagination (only 2 settings for now)
