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


def load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the regular body font at *size* pixels. Never raises."""
    if _ttf_path:
        try:
            return ImageFont.truetype(_ttf_path, size, layout_engine=BASIC_LAYOUT)
        except Exception:
            pass
    return ImageFont.load_default()


def load_bold_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the bold font at *size* pixels, falling back to regular."""
    if _bold_ttf_path:
        try:
            return ImageFont.truetype(_bold_ttf_path, size, layout_engine=BASIC_LAYOUT)
        except Exception:
            pass
    return load_font(size)


def load_display_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the display/header font at *size* pixels, falling back to bold then regular."""
    if _display_ttf_path:
        try:
            return ImageFont.truetype(_display_ttf_path, size, layout_engine=BASIC_LAYOUT)
        except Exception:
            pass
    return load_bold_font(size)


def load_icon_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the icon font at *size* pixels, falling back to regular."""
    if _icon_ttf_path:
        try:
            return ImageFont.truetype(_icon_ttf_path, size, layout_engine=BASIC_LAYOUT)
        except Exception:
            pass
    return load_font(size)
