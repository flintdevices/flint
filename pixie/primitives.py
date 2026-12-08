"""UI drawing primitives — semantic components built on design tokens."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PIL import Image, ImageDraw, ImageFont

if TYPE_CHECKING:
    from pixie.render_target import RenderTarget

from pixie.font import load_font as _load_font_fn
from pixie.layout import header_height
from pixie.tokens import (
    BG_ELEVATED,
    BG_SECONDARY,
    CYAN_500,
    EINK_INK,
    EINK_PAPER,
    ERROR,
    INFO,
    STONE_500,
    STONE_600,
    STONE_700,
    STONE_800,
    STONE_900,
    SUCCESS,
    TEXT_ACCENT,
    TEXT_INVERSE,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_SIZE,
    WARNING,
)


# Header title is drawn in TEXT_SIZE["sm"] (see draw_tool_header below); the
# height is derived from that font's metrics, not a hand-picked literal
# (ADR-0020).
HEADER_H: int = header_height(TEXT_SIZE["sm"])


def _blend_rgba_over_rgb(base: Image.Image, overlay: Image.Image) -> Image.Image:
    rgb_base = base.convert("RGBA")
    if rgb_base.size != overlay.size:
        rgb_base = rgb_base.resize(overlay.size, Image.Resampling.LANCZOS)
    result = Image.alpha_composite(rgb_base, overlay)
    return result.convert("RGB")


def _alpha_color(rgb: tuple[int, int, int], alpha: int) -> tuple[int, int, int, int]:
    return (rgb[0], rgb[1], rgb[2], alpha)


def _draw_shadow(
    img: Image.Image,
    xy: tuple[int, int, int, int],
    *,
    level: int,
) -> None:
    """Draw pixel-shadow around a bounding box.

    level=1 (shadow_sm): right+bottom +1px lines in STONE_900. Used for
    interactive elements (selected menu row, soft key buttons).

    level=2 (shadow_md): illuminated top+left border in STONE_600, shadow
    right+bottom +1px in STONE_800, corner pixel in STONE_900. Used for
    content cards/panels.
    """
    if level not in (1, 2):
        raise ValueError(f"_draw_shadow level must be 1 or 2, got {level}")

    x0, y0, x1, y1 = xy
    draw = ImageDraw.Draw(img)

    if level == 1:
        draw.line([(x1 + 1, y0), (x1 + 1, y1)], fill=STONE_900, width=1)
        draw.line([(x0, y1 + 1), (x1, y1 + 1)], fill=STONE_900, width=1)
        draw.point((x1 + 1, y1 + 1), fill=STONE_900)

    elif level == 2:
        draw.line([(x0, y0), (x1, y0)], fill=STONE_600, width=1)
        draw.line([(x0, y0), (x0, y1)], fill=STONE_600, width=1)
        draw.line([(x1 + 1, y0), (x1 + 1, y1)], fill=STONE_800, width=1)
        draw.line([(x0, y1 + 1), (x1, y1 + 1)], fill=STONE_800, width=1)
        draw.point((x1 + 1, y1 + 1), fill=STONE_900)


def draw_shadow(
    draw: "RenderTarget",
    xy: tuple[int, int, int, int],
    *,
    level: int,
) -> None:
    """Scale-aware shadow via RenderTarget. Use instead of _draw_shadow in screens/widgets."""
    if level not in (1, 2):
        raise ValueError(f"draw_shadow level must be 1 or 2, got {level}")
    x0, y0, x1, y1 = xy
    if level == 1:
        draw.line([(x1 + 1, y0), (x1 + 1, y1)], fill=STONE_900, width=1)
        draw.line([(x0, y1 + 1), (x1, y1 + 1)], fill=STONE_900, width=1)
        draw.rectangle([(x1 + 1, y1 + 1), (x1 + 1, y1 + 1)], fill=STONE_900)
    elif level == 2:
        draw.line([(x0, y0), (x1, y0)], fill=STONE_600, width=1)
        draw.line([(x0, y0), (x0, y1)], fill=STONE_600, width=1)
        draw.line([(x1 + 1, y0), (x1 + 1, y1)], fill=STONE_800, width=1)
        draw.line([(x0, y1 + 1), (x1, y1 + 1)], fill=STONE_800, width=1)
        draw.rectangle([(x1 + 1, y1 + 1), (x1 + 1, y1 + 1)], fill=STONE_900)


def draw_button(
    img: Image.Image,
    xy: tuple[int, int, int, int],
    label: str,
    *,
    variant: str = "primary",
    focused: bool = False,
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont | None = None,
) -> None:
    if font is None:
        font = _load_font_fn(TEXT_SIZE["sm"])

    x0, y0, x1, y1 = xy

    fills = {"primary": CYAN_500, "outline": None, "ghost": None, "danger": None}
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
    draw: "RenderTarget | None" = None,
    variant: str = "cyan",
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont | None = None,
) -> None:
    if font is None:
        font = _load_font_fn(TEXT_SIZE["xs"])

    from pixie.tokens import STONE_800, TEXT_MUTED  # local to keep top-level lean

    specs: dict[str, tuple[tuple[int, ...], tuple[int, int, int], tuple[int, int, int]]] = {
        "cyan":    ((0, 255, 204, 20),  CYAN_500,  CYAN_500),
        "success": ((0, 255, 157, 20),  SUCCESS,   SUCCESS),
        "warning": ((255, 184, 0, 20),  WARNING,   WARNING),
        "error":   ((255, 59, 92, 20),  ERROR,     ERROR),
        "muted":   (STONE_800,          TEXT_MUTED, STONE_500),
    }

    bg_color, text_c, border_c = specs.get(variant, specs["cyan"])

    x0, y0, x1, y1 = xy

    if draw is not None:
        # Scale-aware path: semi-transparent fill (alpha≈8%) is imperceptible — skip the
        # full-canvas blend that would downsample/upsample and blur ScaledDraw content.
        draw.rectangle([(x0, y0), (x1, y1)], outline=border_c, width=1)
        draw_shadow(draw, xy, level=1)
        try:
            tw = draw.textlength(label, font=font)
            th = TEXT_SIZE["xs"]
        except Exception:
            tw = len(label) * 5
            th = 8
        tx = x0 + ((x1 - x0) - int(tw)) // 2
        ty = y0 + ((y1 - y0) - th) // 2
        draw.text((tx, ty), label, fill=text_c, font=font)
    else:
        if len(bg_color) == 4 and img.mode != "RGBA":
            overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(overlay)
            d.rectangle([x0, y0, x1, y1], fill=bg_color)  # type: ignore[arg-type]
            blended = _blend_rgba_over_rgb(img, overlay)
            img.paste(blended)
        else:
            ImageDraw.Draw(img).rectangle([x0, y0, x1, y1], fill=bg_color)  # type: ignore[arg-type]
        pil_draw = ImageDraw.Draw(img)
        pil_draw.rectangle([x0, y0, x1, y1], outline=border_c, width=1)
        _draw_shadow(img, xy, level=1)
        try:
            tw = pil_draw.textlength(label, font=font)
            th = TEXT_SIZE["xs"]
        except Exception:
            tw = len(label) * 5
            th = 8
        tx = x0 + ((x1 - x0) - int(tw)) // 2
        ty = y0 + ((y1 - y0) - th) // 2
        pil_draw.text((tx, ty), label, fill=text_c, font=font)


def draw_card(
    img: Image.Image,
    xy: tuple[int, int, int, int],
    *,
    variant: str = "default",
) -> None:
    x0, y0, x1, y1 = xy

    # illuminated top/left accent color — variant overrides for error/warning
    accent_specs: dict[str, tuple[int, int, int]] = {
        "default": STONE_600,
        "error":   ERROR,
        "warning": WARNING,
    }
    accent = accent_specs.get(variant, STONE_600)

    draw = ImageDraw.Draw(img)
    draw.rectangle([x0, y0, x1, y1], fill=BG_ELEVATED)

    # shadow_md: right+bottom +1px in STONE_800, corner in STONE_900
    _draw_shadow(img, xy, level=2)

    # illuminated top and left edges (overlay on top of shadow)
    draw.line([(x0, y0), (x1, y0)], fill=accent, width=1)
    draw.line([(x0, y0), (x0, y1)], fill=accent, width=1)


def _wrap_alert_lines(message: str, font: Any, max_width: int) -> list[str]:
    """Greedy word-wrap ``message`` to fit ``max_width`` px in ``font``."""
    measurer = ImageDraw.Draw(Image.new("RGB", (1, 1)))

    def width_of(s: str) -> float:
        try:
            return measurer.textlength(s, font=font)
        except Exception:
            return len(s) * 6

    lines: list[str] = []
    for raw_line in message.splitlines() or [""]:
        words = raw_line.split()
        if not words:
            lines.append("")
            continue
        cur = words[0]
        for word in words[1:]:
            candidate = f"{cur} {word}"
            if width_of(candidate) <= max_width:
                cur = candidate
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
    return lines


def _ellipsize(line: str, font: Any, max_width: int) -> str:
    measurer = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    if measurer.textlength(line, font=font) <= max_width:
        return line
    while line and measurer.textlength(line + "…", font=font) > max_width:
        line = line[:-1]
    return line + "…"


def draw_alert(
    img: Image.Image,
    xy: tuple[int, int, int, int],
    message: str,
    *,
    draw: "RenderTarget | None" = None,
    variant: str = "info",
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont | None = None,
) -> None:
    if font is None:
        font = _load_font_fn(TEXT_SIZE["sm"])

    specs: dict[str, tuple[tuple[int, int, int, int], tuple[int, int, int]]] = {
        "info":    ((0,   204, 255, 18), INFO),
        "success": ((0,   255, 157, 18), SUCCESS),
        "warning": ((255, 184,   0, 18), WARNING),
        "error":   ((255,  59,  92, 18), ERROR),
    }

    bg_rgba, border_c = specs.get(variant, specs["info"])

    x0, y0, x1, y1 = xy
    text_x, text_y = x0 + 6, y0 + 2
    max_width = max(1, (x1 - text_x) - 2)
    line_h = TEXT_SIZE["sm"] + 3
    max_lines = max(1, (y1 - text_y) // line_h)
    lines = _wrap_alert_lines(message, font, max_width)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = _ellipsize(lines[-1], font, max_width)

    if img.mode == "RGBA":
        pil_draw = ImageDraw.Draw(img)
        pil_draw.rectangle([x0, y0, x1, y1], fill=bg_rgba)
        pil_draw.rectangle([x0, y0, x0 + 3, y1], fill=(*border_c, 255))
        text_target = draw if draw is not None else pil_draw
        for i, line in enumerate(lines):
            text_target.text((text_x, text_y + i * line_h), line, fill=TEXT_PRIMARY, font=font)
    else:
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        d.rectangle([x0, y0, x1, y1], fill=bg_rgba)
        d.rectangle([x0, y0, x0 + 3, y1], fill=(*border_c, 255))
        blended = _blend_rgba_over_rgb(img, overlay)
        img.paste(blended)
        text_target = draw if draw is not None else ImageDraw.Draw(img)
        for i, line in enumerate(lines):
            text_target.text((text_x, text_y + i * line_h), line, fill=TEXT_PRIMARY, font=font)


def draw_tool_header(
    draw: Any,
    img: "Image.Image",
    title: str,
    *,
    title_color: tuple[int, int, int] = TEXT_PRIMARY,
    bg_color: tuple[int, int, int] = BG_SECONDARY,
    sep_color: tuple[int, int, int] = STONE_700,
    breadcrumb: list[str] | None = None,
    status_text: str | None = None,
    eink: bool = False,
) -> int:
    """Draw header strip with gradient fade. Returns HEADER_H."""
    from pixie.font import load_display_font
    w = img.width

    # On e-ink, render a solid black bar with white title (EINK_INK/EINK_PAPER
    # are inverted by the panel backend) and skip the gradient fade, which would
    # dither into noise on the 1-bit panel.
    if eink:
        bg_color = EINK_INK
        title_color = EINK_PAPER
        top_color = EINK_INK
    else:
        top_color = STONE_600

    # illuminated top edge and solid fill — via ScaledDraw so scale is correct
    draw.line([(0, 0), (w, 0)], fill=top_color, width=1)

    fade_start = HEADER_H - 6
    draw.rectangle([(0, 1), (w, fade_start if not eink else HEADER_H)], fill=bg_color)

    if not eink:
        # gradient fade: single RGBA overlay (LogicalImage.paste scales it automatically)
        fade_steps = 6
        r, g, b = bg_color
        overlay = Image.new("RGBA", (w, HEADER_H), (0, 0, 0, 0))
        ol = ImageDraw.Draw(overlay)
        for step in range(fade_steps):
            alpha = int(200 * (1 - (step + 1) / (fade_steps + 1)))
            y = fade_start + step
            ol.line([(0, y), (w - 1, y)], fill=(r, g, b, alpha), width=1)
        img.paste(overlay, (0, 0), overlay)

    # title / breadcrumb text (rendered after fill so it's on top)
    if breadcrumb:
        crumb_font = load_display_font(TEXT_SIZE["xs"])
        trail = " > ".join(breadcrumb)
        draw.text((4, 3), trail, font=crumb_font, fill=title_color)
    else:
        draw.text((4, 3), title, font=_load_font_fn(TEXT_SIZE["sm"]), fill=title_color)

    if status_text:
        ann_font = _load_font_fn(TEXT_SIZE["xs"])
        try:
            aw = int(draw.textlength(status_text, font=ann_font))
        except Exception:
            aw = len(status_text) * 5
        draw.text((w - aw - 4, 3), status_text, font=ann_font, fill=EINK_PAPER if eink else TEXT_ACCENT)

    return HEADER_H


def draw_banner(
    draw: Any,
    rect: tuple[int, int, int, int],
    title: str,
    subtitle: str,
    color: tuple[int, int, int],
) -> None:
    x0, y0, x1, y1 = rect
    draw.rectangle([(x0, y0), (x1, y1)], fill=BG_SECONDARY)
    draw.rectangle([(x0, y0), (x1, y1)], outline=color)
    draw.text((x0 + 4, y0 + 4), title, font=_load_font_fn(TEXT_SIZE["sm"]), fill=color)
    draw.text((x0 + 4, y0 + 17), subtitle, font=_load_font_fn(TEXT_SIZE["xs"]), fill=WARNING)
