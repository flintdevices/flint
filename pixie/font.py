"""Configurable font loader for pixie.

Call ``configure()`` once at startup to point pixie at TTF files on disk.
Three font roles are supported:
- regular (body/menu): ``load_font()``
- bold (selected items, section labels): ``load_bold_font()``
- display (headers, large titles): ``load_display_font()``

If a role is unconfigured, its load function falls back to the next role
down: display → bold → regular → PIL built-in.
"""
from __future__ import annotations

from PIL import ImageFont

_ttf_path: str | None = None
_icon_ttf_path: str | None = None
_bold_ttf_path: str | None = None
_display_ttf_path: str | None = None

# Force plain per-character shaping, no OpenType GSUB/GPOS features. Without
# this, Pillow silently switches to the raqm layout engine whenever libraqm
# is present on the host, which applies JetBrains Mono's programming
# ligatures — "<=" renders as a single "≤" glyph, "!=" as "≠", "->" as "→",
# and so on. That is wrong twice over here: it changes what raw tool output
# (captured payloads, thresholds, comparisons) actually displays, and it
# breaks the fixed-width column alignment a monospace terminal UI depends
# on. Whether this bug is visible depends on whether libraqm happens to be
# installed on a given machine — BASIC makes rendering deterministic across
# dev/CI/device regardless.
BASIC_LAYOUT: ImageFont.Layout = ImageFont.Layout.BASIC


# Opening a TTF costs ~1.3 ms on a Pi Zero-class CPU and used to happen on every
# draw call -- 180 opens in 30 frames of the home screen, ~8 ms of a ~58 ms
# frame. Fonts are immutable for our purposes, so each (role, size) is opened
# once. configure() drops the cache so a host that re-points the TTFs gets
# fresh fonts. Rendering happens on one thread (the UI loop), and every
# FreeType call holds the GIL anyway, so sharing the objects is safe.
_cache: dict[tuple[str, int], ImageFont.ImageFont | ImageFont.FreeTypeFont] = {}


def configure(
    ttf: str | None = None,
    icon_ttf: str | None = None,
    bold_ttf: str | None = None,
    display_ttf: str | None = None,
) -> None:
    """Set TTF paths for all font roles. Pass None to reset a role to fallback."""
    global _ttf_path, _icon_ttf_path, _bold_ttf_path, _display_ttf_path
    _ttf_path = ttf
    _icon_ttf_path = icon_ttf
    _bold_ttf_path = bold_ttf
    _display_ttf_path = display_ttf
    _cache.clear()


def _open(path: str | None, size: int) -> ImageFont.FreeTypeFont | None:
    if not path:
        return None
    try:
        return ImageFont.truetype(path, size, layout_engine=BASIC_LAYOUT)
    except Exception:
        return None


def load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the regular body font at *size* pixels. Never raises."""
    key = ("regular", size)
    font = _cache.get(key)
    if font is None:
        font = _open(_ttf_path, size) or ImageFont.load_default()
        _cache[key] = font
    return font


def load_bold_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the bold font at *size* pixels, falling back to regular."""
    key = ("bold", size)
    font = _cache.get(key)
    if font is None:
        font = _open(_bold_ttf_path, size) or load_font(size)
        _cache[key] = font
    return font


def load_display_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the display/header font at *size* pixels, falling back to bold then regular."""
    key = ("display", size)
    font = _cache.get(key)
    if font is None:
        font = _open(_display_ttf_path, size) or load_bold_font(size)
        _cache[key] = font
    return font


def load_icon_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the icon font at *size* pixels, falling back to regular."""
    key = ("icon", size)
    font = _cache.get(key)
    if font is None:
        font = _open(_icon_ttf_path, size) or load_font(size)
        _cache[key] = font
    return font
