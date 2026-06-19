"""Design-system tokens and font loading for the flint display layer.

Token constants now live in ``pixie.tokens`` — this module re-exports them for
backward compatibility.  Font loading is delegated to ``pixie.font`` after
pointing it at flint's assets directory.

Drawing primitives (draw_button, draw_badge, draw_card, draw_alert) live in
flint.ui.primitives — the UI layer, not the display layer.
"""
from __future__ import annotations

import os

from PIL import ImageFont

# ---------------------------------------------------------------------------
# Re-export all tokens from pixie.tokens (single source of truth)
# ---------------------------------------------------------------------------

from pixie.tokens import (  # noqa: F401  (re-export)
    VOID, BG_PRIMARY, BG_SECONDARY, BG_ELEVATED,
    STONE_900, STONE_800, STONE_700, STONE_600, STONE_500,
    STONE_400, STONE_300, STONE_200, STONE_100, STONE_050,
    CYAN_500, CYAN_400, CYAN_300, CYAN_600, CYAN_700,
    FLIPPER_BG, FLIPPER_FG, FLIPPER_ACCENT, FLIPPER_MUTED, FLIPPER_STATUS,
    SUCCESS, WARNING, ERROR, INFO,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_ACCENT, TEXT_INVERSE,
    SPACE, TEXT_SIZE,
)

# ---------------------------------------------------------------------------
# Font loading — configure pixie.font with flint's asset paths
# ---------------------------------------------------------------------------

def _resolve_font_dir() -> str:
    candidate = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "assets", "fonts"))
    if os.path.isdir(candidate):
        return candidate
    src = "/opt/flint/flint/assets/fonts"
    if os.path.isdir(src):
        return src
    return candidate


_ASSETS_FONT_DIR = _resolve_font_dir()


def _font_path(filename: str) -> str | None:
    path = os.path.join(_ASSETS_FONT_DIR, filename)
    return path if os.path.isfile(path) else None


def _find_icon_ttf() -> str | None:
    try:
        entries = sorted(os.listdir(_ASSETS_FONT_DIR))
    except OSError:
        return None
    for name in entries:
        low = name.lower()
        if low.startswith("fa-") and low.endswith(".ttf"):
            return os.path.join(_ASSETS_FONT_DIR, name)
    for name in entries:
        low = name.lower()
        if "icon" in low and low.endswith(".ttf"):
            return os.path.join(_ASSETS_FONT_DIR, name)
    return None


_ICON_TTF_PATH: str | None = _find_icon_ttf()

# Named font slots:
#   regular  → haxrcorp4089  (secondary UI text, menus, forms)
#   bold     → haxrcorp4089  (same font — no bold variant; used for selected items)
#   display  → Born2bSportyV2 (primary UI font: headers, breadcrumbs, titles)
_HAXR_TTF    = _font_path("haxrcorp4089.ttf")
_BORN2B_TTF  = _font_path("Born2bSportyV2.ttf")

_SYSTEM_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
]


def _fallback_text_ttf() -> str | None:
    """System font used only when haxrcorp4089 is missing."""
    for path in _SYSTEM_FONTS:
        if os.path.isfile(path):
            return path
    return None


_REGULAR_TTF = _HAXR_TTF or _fallback_text_ttf()

# Wire pixie.font to flint's named font slots.
import pixie.font as _pf  # noqa: E402
_pf.configure(
    ttf=_REGULAR_TTF,
    bold_ttf=_HAXR_TTF,        # no separate bold TTF; haxr is used for selected items
    display_ttf=_BORN2B_TTF,   # Born2bSportyV2 for headers, breadcrumbs, titles
    icon_ttf=_ICON_TTF_PATH,
)

# Expose resolved paths for tests and diagnostics
_TTF_PATH: str | None = _REGULAR_TTF


def _load_font_px(px: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    candidates = ([_TTF_PATH] if _TTF_PATH else []) + _SYSTEM_FONTS
    for path in candidates:
        try:
            return ImageFont.truetype(path, px)
        except Exception:
            pass
    return ImageFont.load_default()


def load_icon_font(px: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the icon font at *px* size."""
    if _ICON_TTF_PATH:
        try:
            return ImageFont.truetype(_ICON_TTF_PATH, px)
        except Exception:
            pass
    return _load_font_px(px)


def load_font(size_key: str = "base") -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return a font for *size_key* (one of TEXT_SIZE keys)."""
    px = TEXT_SIZE.get(size_key, TEXT_SIZE["base"])
    return _load_font_px(px)


# ---------------------------------------------------------------------------
# Pre-configured Theme using design tokens
# ---------------------------------------------------------------------------

def _make_default_theme() -> "Theme":  # type: ignore[name-defined]  # noqa: F821
    from flint.ui.theme import Theme  # local import avoids circular dependency
    return Theme(
        bg=BG_PRIMARY,
        fg=TEXT_PRIMARY,
        accent=CYAN_500,
        muted=TEXT_MUTED,
        status_bg=STONE_900,
        font_size_sm=TEXT_SIZE["sm"],
        font_size_md=TEXT_SIZE["lg"],
        font_size_lg=TEXT_SIZE["2xl"],
    )


THEME = _make_default_theme()
