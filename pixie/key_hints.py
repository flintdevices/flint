from __future__ import annotations

import threading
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
_HINT_H = text_row_height(TEXT_SIZE["xs"], pad=HINT_PAD)
HINT_H = _HINT_H

_BTN_MARGIN_TOP = 1
_BTN_MARGIN_SIDE = 3
_BTN_GAP = 3
_BTN_PAD_X = 3
_DIVIDER_PAD = 2

_local = threading.local()


def set_extra_hints(hints: list[tuple[str, str]]) -> None:
    """Append extra hints to every render_key_hints call on this thread."""
    _local.extra = hints


def clear_extra_hints() -> None:
    """Clear any pending extra hints for this thread."""
    _local.extra = []


def render_key_hints(
    draw: "RenderTarget",
    img: "ImageType",
    hints: list[tuple[str, str]],
    has_keyboard: bool = False,
    sep_color: tuple[int, int, int] = STONE_700,
    text_color: tuple[int, int, int] = TEXT_MUTED,
    eink: bool = False,
) -> None:
    extra: list[tuple[str, str]] = getattr(_local, "extra", [])
    if extra:
        existing_keys = {h[0] for h in hints}
        to_add = [h for h in extra if h[0] not in existing_keys]
        if to_add:
            hints = list(hints) + to_add

    if not hints:
        return

    w, h = img.width, img.height
    btn_h = _HINT_H - _BTN_MARGIN_TOP
    y0 = h - _HINT_H + _BTN_MARGIN_TOP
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

    # Allow 4 slots when extra hints were injected (e.g. F1=Help from ToolScreen),
    # keep the original limit of 3 for tools that pass their own hints only.
    max_slots = 4 if extra else 3
    n = min(len(hints), max_slots)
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
