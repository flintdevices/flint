"""Design-system tokens and UI primitives for the flint display layer."""
from __future__ import annotations

import os

from PIL import Image, ImageDraw, ImageFont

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

_ASSETS_FONT_DIR = os.path.join(
    os.path.dirname(__file__), "..", "assets", "fonts"
)
_ASSETS_FONT_DIR = os.path.normpath(_ASSETS_FONT_DIR)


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
# Alpha-blend helpers
# ---------------------------------------------------------------------------

def _blend_rgba_over_rgb(base: Image.Image, overlay: Image.Image) -> Image.Image:
    """Composite an RGBA overlay onto an RGB base, returning RGB."""
    rgb_base = base.convert("RGBA")
    result = Image.alpha_composite(rgb_base, overlay)
    return result.convert("RGB")


def _alpha_color(rgb: tuple[int, int, int], alpha: int) -> tuple[int, int, int, int]:
    return (rgb[0], rgb[1], rgb[2], alpha)


# ---------------------------------------------------------------------------
# UI primitives
# ---------------------------------------------------------------------------

def draw_button(
    img: Image.Image,
    xy: tuple[int, int, int, int],
    label: str,
    *,
    variant: str = "primary",
    focused: bool = False,
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont | None = None,
) -> None:
    """Draw a button onto *img* (RGB or RGBA).

    xy = (x0, y0, x1, y1) bounding box.
    variant: "primary" | "outline" | "ghost" | "danger"
    """
    if font is None:
        font = _load_font_px(TEXT_SIZE["sm"])

    x0, y0, x1, y1 = xy

    fills = {
        "primary": CYAN_500,
        "outline": None,
        "ghost":   None,
        "danger":  None,
    }
    texts = {
        "primary": TEXT_INVERSE,
        "outline": CYAN_500,
        "ghost":   TEXT_SECONDARY,
        "danger":  ERROR,
    }
    borders = {
        "primary": None,
        "outline": CYAN_500,
        "ghost":   STONE_500,
        "danger":  ERROR,
    }

    fill   = fills.get(variant)
    text_c = texts.get(variant, TEXT_PRIMARY)
    border = borders.get(variant)

    draw = ImageDraw.Draw(img)

    if fill is not None:
        draw.rectangle([x0, y0, x1, y1], fill=fill)

    if border is not None:
        draw.rectangle([x0, y0, x1, y1], outline=border, width=1)

    if focused:
        _draw_focus_highlight(img, xy)

    # label
    try:
        tw = draw.textlength(label, font=font)
        th = TEXT_SIZE["sm"]
    except Exception:
        tw = len(label) * 6
        th = 8
    tx = x0 + ((x1 - x0) - tw) // 2
    ty = y0 + ((y1 - y0) - th) // 2
    draw.text((tx, ty), label, fill=text_c, font=font)


def _draw_focus_highlight(img: Image.Image, xy: tuple[int, int, int, int]) -> None:
    """Draw 1-px inner CYAN_500@60% highlight via RGBA composite."""
    x0, y0, x1, y1 = xy
    if img.mode == "RGBA":
        d = ImageDraw.Draw(img)
        d.rectangle([x0, y0, x1, y1], outline=(*CYAN_500, 153), width=1)
    else:
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        d.rectangle([x0, y0, x1, y1], outline=(*CYAN_500, 153), width=1)
        blended = _blend_rgba_over_rgb(img, overlay)
        img.paste(blended)


def draw_badge(
    img: Image.Image,
    xy: tuple[int, int, int, int],
    label: str,
    *,
    variant: str = "cyan",
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont | None = None,
) -> None:
    """Draw a small badge onto *img*.

    variant: "cyan" | "success" | "warning" | "error" | "muted"
    """
    if font is None:
        font = _load_font_px(TEXT_SIZE["xs"])

    specs: dict[str, tuple[tuple[int, ...], tuple[int, int, int], tuple[int, int, int]]] = {
        "cyan":    ((0, 255, 204, 20),  CYAN_500,    CYAN_500),
        "success": ((0, 255, 157, 20),  SUCCESS,     SUCCESS),
        "warning": ((255, 184, 0, 20),  WARNING,     WARNING),
        "error":   ((255, 59, 92, 20),  ERROR,       ERROR),
        "muted":   (STONE_800,          TEXT_MUTED,  STONE_500),
    }

    bg_color, text_c, border_c = specs.get(variant, specs["cyan"])

    x0, y0, x1, y1 = xy

    if len(bg_color) == 4 and img.mode != "RGBA":
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        d.rectangle([x0, y0, x1, y1], fill=bg_color)  # type: ignore[arg-type]
        blended = _blend_rgba_over_rgb(img, overlay)
        img.paste(blended)
        draw = ImageDraw.Draw(img)
    else:
        draw = ImageDraw.Draw(img)
        draw.rectangle([x0, y0, x1, y1], fill=bg_color)  # type: ignore[arg-type]

    draw.rectangle([x0, y0, x1, y1], outline=border_c, width=1)

    try:
        tw = draw.textlength(label, font=font)
        th = TEXT_SIZE["xs"]
    except Exception:
        tw = len(label) * 5
        th = 8
    tx = x0 + ((x1 - x0) - tw) // 2
    ty = y0 + ((y1 - y0) - th) // 2
    draw.text((tx, ty), label, fill=text_c, font=font)


def draw_card(
    img: Image.Image,
    xy: tuple[int, int, int, int],
    *,
    variant: str = "default",
) -> None:
    """Draw a card background onto *img*.

    variant: "default" | "error" | "warning"
    """
    x0, y0, x1, y1 = xy

    border_specs: dict[str, tuple[int, ...]] = {
        "default": (*STONE_700, 255),
        "error":   (*ERROR,     128),
        "warning": (*WARNING,   128),
    }

    border_rgba = border_specs.get(variant, border_specs["default"])
    draw = ImageDraw.Draw(img)
    draw.rectangle([x0, y0, x1, y1], fill=BG_ELEVATED)

    if img.mode == "RGBA":
        draw.rectangle([x0, y0, x1, y1], outline=border_rgba, width=1)  # type: ignore[arg-type]
    else:
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        d.rectangle([x0, y0, x1, y1], outline=border_rgba, width=1)  # type: ignore[arg-type]
        blended = _blend_rgba_over_rgb(img, overlay)
        img.paste(blended)


def draw_alert(
    img: Image.Image,
    xy: tuple[int, int, int, int],
    message: str,
    *,
    variant: str = "info",
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont | None = None,
) -> None:
    """Draw an alert strip onto *img*.

    Left border 3px, bg at 7% opacity of accent color.
    variant: "info" | "success" | "warning" | "error"
    """
    if font is None:
        font = _load_font_px(TEXT_SIZE["sm"])

    specs: dict[str, tuple[tuple[int, int, int, int], tuple[int, int, int]]] = {
        "info":    ((0,   204, 255, 18), INFO),
        "success": ((0,   255, 157, 18), SUCCESS),
        "warning": ((255, 184,   0, 18), WARNING),
        "error":   ((255,  59,  92, 18), ERROR),
    }

    bg_rgba, border_c = specs.get(variant, specs["info"])

    x0, y0, x1, y1 = xy

    if img.mode == "RGBA":
        draw = ImageDraw.Draw(img)
        draw.rectangle([x0, y0, x1, y1], fill=bg_rgba)
        draw.rectangle([x0, y0, x0 + 3, y1], fill=(*border_c, 255))
        draw.text((x0 + 6, y0 + 2), message, fill=TEXT_PRIMARY, font=font)
    else:
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        d.rectangle([x0, y0, x1, y1], fill=bg_rgba)
        d.rectangle([x0, y0, x0 + 3, y1], fill=(*border_c, 255))
        blended = _blend_rgba_over_rgb(img, overlay)
        img.paste(blended)
        draw = ImageDraw.Draw(img)
        draw.text((x0 + 6, y0 + 2), message, fill=TEXT_PRIMARY, font=font)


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
