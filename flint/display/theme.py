"""Design-system tokens and font loading for the flint display layer.

Drawing primitives (draw_button, draw_badge, draw_card, draw_alert) live in
flint.ui.primitives — the UI layer, not the display layer.
"""
from __future__ import annotations

import os

from PIL import ImageFont

# ---------------------------------------------------------------------------
# Color tokens
# ---------------------------------------------------------------------------

VOID          = (7,    8,   16)   # #070810
BG_PRIMARY    = (13,  13,  26)   # #0D0D1A
BG_SECONDARY  = (19,  20,  31)   # #13141F
BG_ELEVATED   = (26,  27,  40)   # #1A1B28

STONE_900 = (15,  16,  24)
STONE_800 = (22,  23,  34)
STONE_700 = (28,  29,  46)
STONE_600 = (37,  38,  56)
STONE_500 = (46,  48,  72)
STONE_400 = (58,  60,  84)
STONE_300 = (78,  80, 112)
STONE_200 = (120, 128, 160)
STONE_100 = (168, 174, 191)
STONE_050 = (212, 216, 232)

CYAN_500 = (0,   255, 204)
CYAN_400 = (51,  255, 214)
CYAN_300 = (102, 255, 224)
CYAN_600 = (0,   204, 163)
CYAN_700 = (0,   153, 119)

FLIPPER_BG     = (18,  12,  8)
FLIPPER_FG     = (255, 165,  0)
FLIPPER_ACCENT = (255, 200, 50)
FLIPPER_MUTED  = (120,  75, 10)
FLIPPER_STATUS = (10,   7,  4)

SUCCESS = (0,   255, 157)
WARNING = (255, 184,   0)
ERROR   = (255,  59,  92)
INFO    = (0,   204, 255)

TEXT_PRIMARY   = (232, 234, 242)
TEXT_SECONDARY = (120, 128, 160)
TEXT_MUTED     = (78,   80, 112)
TEXT_ACCENT    = (0,   255, 204)
TEXT_INVERSE   = (7,     8,  16)

# ---------------------------------------------------------------------------
# Spacing tokens (4px base)
# ---------------------------------------------------------------------------

SPACE: dict[int, int] = {
    1: 4, 2: 8, 3: 12, 4: 16, 5: 20, 6: 24, 8: 32, 10: 40, 12: 48, 16: 64
}

# ---------------------------------------------------------------------------
# Font-size tokens
# ---------------------------------------------------------------------------

TEXT_SIZE: dict[str, int] = {
    "xs": 9, "sm": 10, "base": 12,
    "md": 14, "lg": 16, "xl": 20, 
    "2xl": 24, "3xl": 32, "4xl": 40, "5xl": 56, "6xl": 64, "7xl": 80,
}

# ---------------------------------------------------------------------------
# Font loading
# ---------------------------------------------------------------------------

def _resolve_font_dir() -> str:
    # Primary: alongside this file in the installed package (wheel with package-data)
    candidate = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "assets", "fonts"))
    if os.path.isdir(candidate):
        return candidate
    # Fallback: raw source tree at /opt/flint (deb installs without package-data rebuild)
    src = "/opt/flint/flint/assets/fonts"
    if os.path.isdir(src):
        return src
    return candidate


_ASSETS_FONT_DIR = _resolve_font_dir()


def _find_ttf() -> str | None:
    try:
        for name in sorted(os.listdir(_ASSETS_FONT_DIR)):
            low = name.lower()
            if low.endswith(".ttf") and not low.startswith("fa-") and "icon" not in low:
                return os.path.join(_ASSETS_FONT_DIR, name)
    except OSError:
        pass
    return None


_TTF_PATH: str | None = _find_ttf()

_SYSTEM_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
]


def _find_icon_ttf() -> str | None:
    """Find FA-style icon TTF in assets/fonts/. Prefers fa-*.ttf, then *icon*.ttf."""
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


def load_icon_font(px: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the icon font at *px* size.

    Uses fa-solid-900.ttf (or any fa-*.ttf / *icon*.ttf) from assets/fonts/.
    Falls back to the text font so rendering never crashes.
    """
    if _ICON_TTF_PATH:
        try:
            return ImageFont.truetype(_ICON_TTF_PATH, px)
        except Exception:
            pass
    return _load_font_px(px)


def load_font(size_key: str = "base") -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return a font for *size_key* (one of TEXT_SIZE keys).

    Priority: flint/assets/fonts/ → system TrueType → PIL default.
    Never raises.
    """
    px = TEXT_SIZE.get(size_key, TEXT_SIZE["base"])
    return _load_font_px(px)


def _load_font_px(px: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    candidates = ([_TTF_PATH] if _TTF_PATH else []) + _SYSTEM_FONTS
    for path in candidates:
        try:
            return ImageFont.truetype(path, px)
        except Exception:
            pass
    return ImageFont.load_default()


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
