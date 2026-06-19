"""Configurable font loader for pixie.

Call ``configure()`` once at startup (from the Flint adapter) to point pixie
at the TTF files on disk.  If left unconfigured, PIL's built-in bitmap font is
used — acceptable for tests and headless runs.
"""
from __future__ import annotations

from PIL import ImageFont

_ttf_path: str | None = None
_icon_ttf_path: str | None = None


def configure(ttf: str | None = None, icon_ttf: str | None = None) -> None:
    """Set the TTF paths used by :func:`load_font` and :func:`load_icon_font`."""
    global _ttf_path, _icon_ttf_path
    _ttf_path = ttf
    _icon_ttf_path = icon_ttf


def load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the text font at *size* pixels.  Never raises."""
    if _ttf_path:
        try:
            return ImageFont.truetype(_ttf_path, size)
        except Exception:
            pass
    return ImageFont.load_default()


def load_icon_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the icon font at *size* pixels, falling back to the text font."""
    if _icon_ttf_path:
        try:
            return ImageFont.truetype(_icon_ttf_path, size)
        except Exception:
            pass
    return load_font(size)
