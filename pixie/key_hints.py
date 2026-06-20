from __future__ import annotations
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw

from pixie.font import load_font
from pixie.primitives import _draw_shadow
from pixie.tokens import (
    BG_ELEVATED,
    STONE_700,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SIZE,
)

if TYPE_CHECKING:
    from PIL import Image as ImageType
    from pixie.render_target import RenderTarget

_HINT_H = 13
HINT_H = _HINT_H

_BTN_MARGIN_TOP = 1
_BTN_MARGIN_SIDE = 3
_BTN_GAP = 3
_BTN_PAD_X = 3
_DIVIDER_PAD = 2


def render_key_hints(
    draw: "RenderTarget",
    img: "ImageType",
    hints: list[tuple[str, str]],
    has_keyboard: bool = False,
    sep_color: tuple[int, int, int] = STONE_700,
    text_color: tuple[int, int, int] = TEXT_MUTED,
) -> None:
    if not hints:
        return

    w, h = img.width, img.height
    btn_h = _HINT_H - _BTN_MARGIN_TOP
    y0 = h - _HINT_H + _BTN_MARGIN_TOP
    y1 = y0 + btn_h - 1

    font = load_font(TEXT_SIZE["xs"])
    pil_draw = ImageDraw.Draw(img)

    btn_widths: list[int] = []
    for key_name, label in hints:
        try:
            kw = int(pil_draw.textlength(key_name, font=font))
            lw = int(pil_draw.textlength(label, font=font))
        except Exception:
            kw = len(key_name) * 5
            lw = len(label) * 5
        total = _BTN_PAD_X + kw + _DIVIDER_PAD + 1 + _DIVIDER_PAD + lw + _BTN_PAD_X
        btn_widths.append(total)

    n = min(len(hints), 3)
    available = w - 2 * _BTN_MARGIN_SIDE - (n - 1) * _BTN_GAP
    btn_w = available // n

    x = _BTN_MARGIN_SIDE
    for i, (key_name, label) in enumerate(hints[:n]):
        bx0, bx1 = x, x + btn_w - 1

        pil_draw.rectangle([(bx0, y0), (bx1, y1)], fill=BG_ELEVATED)
        pil_draw.rectangle([(bx0, y0), (bx1, y1)], outline=STONE_700, width=1)
        _draw_shadow(img, (bx0, y0, bx1, y1), level=1)

        try:
            kw = int(pil_draw.textlength(key_name, font=font))
        except Exception:
            kw = len(key_name) * 5

        draw.text((bx0 + _BTN_PAD_X, y0 + 2), key_name, fill=TEXT_MUTED, font=font)

        divider_x = bx0 + _BTN_PAD_X + kw + _DIVIDER_PAD
        pil_draw.line([(divider_x, y0 + 1), (divider_x, y1 - 1)], fill=STONE_700, width=1)

        draw.text((divider_x + _DIVIDER_PAD, y0 + 2), label, fill=TEXT_PRIMARY, font=font)

        x += btn_w + _BTN_GAP
