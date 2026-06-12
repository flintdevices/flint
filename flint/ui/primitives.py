"""UI drawing primitives — semantic components built on design tokens.

These belong in the UI layer, not in display/theme which holds only tokens.
"""
from __future__ import annotations

from typing import Any

from PIL import Image, ImageDraw, ImageFont

from flint.display.theme import (
    BG_ELEVATED,
    BG_SECONDARY,
    CYAN_500,
    ERROR,
    INFO,
    STONE_500,
    STONE_700,
    SUCCESS,
    TEXT_INVERSE,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_SIZE,
    WARNING,
    _load_font_px,
    load_font,
)


HEADER_H: int = 18


def _blend_rgba_over_rgb(base: Image.Image, overlay: Image.Image) -> Image.Image:
    """Composite an RGBA overlay onto an RGB base, returning RGB."""
    rgb_base = base.convert("RGBA")
    result = Image.alpha_composite(rgb_base, overlay)
    return result.convert("RGB")


def _alpha_color(rgb: tuple[int, int, int], alpha: int) -> tuple[int, int, int, int]:
    return (rgb[0], rgb[1], rgb[2], alpha)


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

    from flint.display.theme import STONE_800, TEXT_MUTED  # local to avoid top-level duplication

    specs: dict[str, tuple[tuple[int, ...], tuple[int, int, int], tuple[int, int, int]]] = {
        "cyan":    ((0, 255, 204, 20),  CYAN_500,  CYAN_500),
        "success": ((0, 255, 157, 20),  SUCCESS,   SUCCESS),
        "warning": ((255, 184, 0, 20),  WARNING,   WARNING),
        "error":   ((255, 59, 92, 20),  ERROR,     ERROR),
        "muted":   (STONE_800,          TEXT_MUTED, STONE_500),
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


def draw_tool_header(
    draw: Any,
    img: "Image.Image",
    title: str,
    *,
    title_color: tuple[int, int, int] = TEXT_PRIMARY,
    bg_color: tuple[int, int, int] = BG_SECONDARY,
    sep_color: tuple[int, int, int] = STONE_700,
) -> int:
    """Draw header strip + title + separator line.

    Returns the Y of the top of the content area (HEADER_H).
    Extras drawn to the right of the title (status dots, tabs) should be
    added by the caller after this call.
    """
    w = img.width
    draw.rectangle([(0, 0), (w, HEADER_H)], fill=bg_color)
    draw.text((4, 3), title, font=load_font("sm"), fill=title_color)
    draw.line([(0, HEADER_H), (w, HEADER_H)], fill=sep_color, width=1)
    return HEADER_H


def draw_banner(
    draw: Any,
    rect: tuple[int, int, int, int],
    title: str,
    subtitle: str,
    color: tuple[int, int, int],
) -> None:
    """Draw a centred game-over / result banner.

    rect: (x0, y0, x1, y1) — caller computes position on their board.
    color: accent color for outline and title text (e.g. ERROR or SUCCESS).
    """
    x0, y0, x1, y1 = rect
    draw.rectangle([(x0, y0), (x1, y1)], fill=BG_SECONDARY)
    draw.rectangle([(x0, y0), (x1, y1)], outline=color)
    draw.text((x0 + 4, y0 + 4), title, font=load_font("sm"), fill=color)
    draw.text((x0 + 4, y0 + 17), subtitle, font=load_font("xs"), fill=WARNING)
