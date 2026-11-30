from __future__ import annotations

from typing import TYPE_CHECKING

from PIL import ImageDraw

from pixie.font import load_font
from pixie.layout import HINT_PAD, text_row_height
from pixie.primitives import draw_shadow
from pixie.tokens import (
    BG_ELEVATED,
    EINK_INK,
    STONE_700,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SIZE,
)

if TYPE_CHECKING:
    from PIL.Image import Image as ImageType
    from pixie.render_target import RenderTarget

# Hint labels are drawn in TEXT_SIZE["xs"]; height derived from font metrics,
# tuned tighter than a regular row (ADR-0020).
HINT_LINE_H = text_row_height(TEXT_SIZE["xs"], pad=HINT_PAD)

# ADR-0024: the text-hint footer reserves the same total height as the
# positional action bar (ACTION_BAR_H, ADR-0023), which also derives from
# HINT_LINE_H — so a screen's content area never resizes when it swaps
# between the two footer kinds. ADR-0025 shrank the action bar's tick from
# 7px to 5px; ADR-0026 removed it entirely, bringing the shared total down
# from +9 to +4.
HINT_H = HINT_LINE_H + 4

_BTN_MARGIN_TOP = 1
_BTN_MARGIN_SIDE = 3
_BTN_GAP = 3
_BTN_PAD_X = 3
_DIVIDER_PAD = 2

# Maximum hints the text footer shows. Help no longer takes a slot
# (ADR-0022), so all of them belong to the screen.
MAX_HINTS = 4


def render_key_hints(
    draw: "RenderTarget",
    img: "ImageType",
    hints: list[tuple[str, str]],
    has_keyboard: bool = False,
    sep_color: tuple[int, int, int] = STONE_700,
    text_color: tuple[int, int, int] = TEXT_MUTED,
    eink: bool = False,
) -> None:
    if not hints:
        return

    w, h = img.width, img.height
    btn_h = HINT_H - _BTN_MARGIN_TOP
    y0 = h - HINT_H + _BTN_MARGIN_TOP
    y1 = y0 + btn_h - 1

    font = load_font(TEXT_SIZE["xs"])
    _measure = ImageDraw.Draw(img)

    btn_widths: list[int] = []
    for key_name, label in hints:
        try:
            kw = int(_measure.textlength(key_name, font=font))
            lw = int(_measure.textlength(label, font=font))
        except Exception:
            kw = len(key_name) * 5
            lw = len(label) * 5
        total = _BTN_PAD_X + kw + _DIVIDER_PAD + 1 + _DIVIDER_PAD + lw + _BTN_PAD_X
        btn_widths.append(total)

    n = min(len(hints), MAX_HINTS)
    available = w - 2 * _BTN_MARGIN_SIDE - (n - 1) * _BTN_GAP
    btn_w = available // n

    # On e-ink the dark fills/grays vanish into the white paper, so draw
    # high-contrast bordered boxes (EINK_INK → black on panel) and skip the
    # gray fill and shadow (both become 1-bit noise).
    border_color = EINK_INK if eink else STONE_700
    key_color = EINK_INK if eink else TEXT_MUTED
    label_color = EINK_INK if eink else TEXT_PRIMARY

    x = _BTN_MARGIN_SIDE
    for i, (key_name, label) in enumerate(hints[:n]):
        bx0, bx1 = x, x + btn_w - 1

        if not eink:
            draw.rectangle([(bx0, y0), (bx1, y1)], fill=BG_ELEVATED)
        draw.rectangle([(bx0, y0), (bx1, y1)], outline=border_color, width=1)
        if not eink:
            draw_shadow(draw, (bx0, y0, bx1, y1), level=1)

        try:
            kw = int(_measure.textlength(key_name, font=font))
        except Exception:
            kw = len(key_name) * 5

        text_y = y0 + (btn_h - TEXT_SIZE["xs"]) // 2
        draw.text((bx0 + _BTN_PAD_X, text_y), key_name, fill=key_color, font=font)

        divider_x = bx0 + _BTN_PAD_X + kw + _DIVIDER_PAD
        draw.line([(divider_x, y0 + 1), (divider_x, y1 - 1)], fill=border_color, width=1)

        draw.text((divider_x + _DIVIDER_PAD, text_y), label, fill=label_color, font=font)

        x += btn_w + _BTN_GAP
