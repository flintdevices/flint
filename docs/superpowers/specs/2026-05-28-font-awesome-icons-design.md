# Font Awesome Icons & Icon Ownership Design

**Date:** 2026-05-28
**Scope:** Dual-font rendering for Font Awesome icons + move icon ownership to tool/category classes

---

## Problem

1. The current font system uses a single TTF for all text. Icon glyphs (Unicode symbols) and labels share the same font, so swapping to Font Awesome would break label rendering.
2. Icon assignments live in external dicts in `shell.py` (`_CATEGORY_ICONS`, `_TOOL_ICONS`), creating implicit coupling: renaming a category or tool ID silently breaks its icon.

---

## Goals

- Render icons using Font Awesome Free Solid (fa-solid-900.ttf).
- Keep label/text rendering on the existing font (DejaVu or system sans-serif).
- Each tool owns its icon via `icon = ""` (FA codepoint).
- Category fallback icons live in a dedicated `flint/shell/categories.py`, not in `shell.py`.
- Works in CI/CD and `.deb` packaging without network access (TTF committed to repo).

---

## Architecture

### Dual-font loading (`flint/display/theme.py`)

Add `_ICON_TTF_PATH: str | None` alongside `_TTF_PATH`. The icon font loader searches `assets/fonts/` for files matching `fa-*.ttf` or `*icon*.ttf`. Falls back to `_load_font_px` (text font) if none found, so the system degrades gracefully.

Expose `load_icon_font(px: int)` (public, used by carousel).

### Theme (`flint/ui/theme.py`)

Add `font_icon_ttf: str | None = None` field. When set, overrides the auto-discovery path. Allows tests or alternative deployments to inject a specific icon font.

### Carousel (`flint/ui/carousel.py`)

Replace `_default_font(icon_size)` with `load_icon_font(icon_size)` for the glyph render call only. Label rendering is unchanged.

### Category fallbacks (`flint/shell/categories.py`)  ← new file

```python
CATEGORY_ICONS: dict[str, str] = {
    "WiFi":      "",  # fa-wifi
    "Bluetooth": "",  # fa-bluetooth
    "IR":        "",  # fa-eye (no dedicated IR glyph)
    "NFC":       "",  # fa-sitemap
    "System":    "",  # fa-cog
    "Network":   "",  # fa-network-wired
    "Recon":     "",  # fa-search
    "BLE":       "",  # fa-bluetooth
    "RF":        "",  # fa-broadcast-tower
    "Files":     "",  # fa-folder
    "Utils":     "",  # fa-tools
    "Dummy":     "",  # fa-flask
}
```

### `shell.py` cleanup

- Remove `_CATEGORY_ICONS` and `_TOOL_ICONS` dicts.
- `_category_icon(cat)` → `from flint.shell.categories import CATEGORY_ICONS; return CATEGORY_ICONS.get(cat)`.
- `_tool_icon(tool_id, tool_icon, cat)` → returns `tool_icon` if set, else `CATEGORY_ICONS.get(cat)`. The per-tool dict is gone entirely; tools declare their own icon.

### Tool icon assignment

Each tool sets `icon = "\uf___"` using the FA6 Free Solid codepoint. Example:

```python
@flint_tool
class PingTool(ShellTool):
    id = "ping"
    icon = ""   # fa-network-wired
```

Tools that do not set an icon (or set `icon = None`) fall back to the category icon automatically.

### Assets

- Commit `flint/assets/fonts/fa-solid-900.ttf` (Font Awesome 6 Free Solid, OFL-1.1).
- Commit `flint/assets/fonts/README.md` with license attribution.

---

## File change summary

| File | Change |
|------|--------|
| `flint/display/theme.py` | Add `_ICON_TTF_PATH`, `load_icon_font(px)` |
| `flint/ui/theme.py` | Add `font_icon_ttf: str | None = None` field |
| `flint/ui/carousel.py` | Use `load_icon_font` for icon glyph |
| `flint/shell/categories.py` | New file — `CATEGORY_ICONS` dict |
| `flint/shell/shell.py` | Remove old dicts, use `categories.py` |
| `tools/**/*.py` | Add `icon = "\uf..."` to each tool |
| `flint/assets/fonts/fa-solid-900.ttf` | New — committed binary |
| `flint/assets/fonts/README.md` | New — license attribution |

---

## Error handling / degradation

- If `fa-solid-900.ttf` is missing at runtime, `load_icon_font` falls back to the text font. Icons will render as unknown glyphs (□) but the app won't crash.
- Tools without `icon` set get the category fallback. Categories not in `CATEGORY_ICONS` get `None` → no icon rendered (existing behavior).

---

## Testing

- `make lint` — ruff + mypy must pass clean.
- `make test` — registry validation checks tool contract; no new test fixtures needed.
- Visual check: `make run` (pygame emulator) to confirm icons render correctly at 80px.

---

## Out of scope

- Font Awesome Brands TTF (not needed for security tools).
- Dynamic icon theming or runtime font switching.
- Removing the `icon` field from the tool contract (it already exists as optional).
