"""Positional action bar — one footer slot per physical action key (ADR-0022).

Some hardware has a row of keys directly below the display (on the
CardputerZero: the number keys 4–8). The action bar draws one fixed slot above
each of those keys, with a short tick pointing down to it, so the label sits
exactly over the key that fires it. Slots map to the ``KEY1``…``KEY5`` tokens
left to right.

Geometry is fixed, not derived from the number of actions: a slot's center and
width never change, so slots cannot overlap however many are used. Only the
label text can overflow; it is clipped with an ellipsis at render time, and
``tests/test_action_bar_labels.py`` rejects any literal label wider than
:data:`LABEL_MAX_W` so overflow is caught in CI rather than on the device.

Use this footer *instead of* :func:`pixie.key_hints.render_key_hints` on screens
that bind any of ``KEY1``…``KEY5``; never draw both. ``OK`` and ``ESC`` are
implicit in this mode.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Sequence

from PIL import ImageDraw

from pixie.font import load_font
from pixie.key_hints import HINT_H
from pixie.tokens import (
    BG_ELEVATED,
    EINK_INK,
    STONE_600,
    STONE_700,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_SIZE,
)

if TYPE_CHECKING:
    from PIL.Image import Image as ImageType
    from pixie.render_target import RenderTarget

# Slot centers on the 320 px logical canvas, from M5Stack's CardputerZero
# "Recommended Key Mapping Design" (keys 4–8 under the display). Scaled
# proportionally for other logical widths.
SLOT_CENTERS: tuple[int, ...] = (49, 105, 161, 217, 273)
_REF_W = 320
SLOT_COUNT = len(SLOT_CENTERS)

# 56 px pitch − 4 px gap.
SLOT_W = 52
# Label budget inside a slot: 2 px side padding each way.
LABEL_MAX_W = SLOT_W - 4

# The bar rises 3 px into the standard 4 px padding that screens leave above
# the footer (content_bottom = h - HINT_H - 4), so the tick down to the key is
# long enough to see on the real panel: 3 px at HINT_H height was invisible
# on a CardputerZero (verified on device 2026-11-29). Vendor guidance centers
# the slot at y = 153 with a line down to the bezel.
ACTION_BAR_H = HINT_H + 3
_TICK_H = 5
_TICK_W = 2
_BOX_TOP_MARGIN = 1

_ELLIPSIS = "…"


def _fit(measure: ImageDraw.ImageDraw, text: str, max_w: int, font: object) -> str:
    """Return *text*, or its longest prefix + ellipsis that fits in *max_w*."""
    if measure.textlength(text, font=font) <= max_w:  # type: ignore[arg-type]
        return text
    while text and measure.textlength(text + _ELLIPSIS, font=font) > max_w:  # type: ignore[arg-type]
        text = text[:-1]
    return text + _ELLIPSIS


def label_width(text: str) -> int:
    """Rendered width of an action label in the bar font (for tests/lint)."""
    from PIL import Image

    measure = ImageDraw.Draw(Image.new("1", (1, 1)))
    return int(measure.textlength(text, font=load_font(TEXT_SIZE["xs"])))


def slot_centers(width: int) -> tuple[int, ...]:
    """Slot x-centers for a canvas *width* px wide."""
    if width == _REF_W:
        return SLOT_CENTERS
    return tuple(round(c * width / _REF_W) for c in SLOT_CENTERS)


def render_action_bar(
    draw: "RenderTarget",
    img: "ImageType",
    actions: Sequence[str | None],
    *,
    eink: bool = False,
) -> None:
    """Draw the positional action bar at the bottom of *img*.

    *actions* lists the labels for slots 1…5 (``KEY1``…``KEY5``) left to
    right. ``None`` (or a missing entry) leaves a slot unused: only its tick is
    drawn, dimmed, so the key mapping stays visible. At most
    :data:`SLOT_COUNT` entries are used.
    """
    w, h = img.width, img.height
    font = load_font(TEXT_SIZE["xs"])
    from PIL import Image

    measure = ImageDraw.Draw(Image.new("1", (1, 1)))

    y0 = h - ACTION_BAR_H + _BOX_TOP_MARGIN
    y1 = h - _TICK_H - 1
    box_h = y1 - y0 + 1
    half = SLOT_W // 2

    border = EINK_INK if eink else STONE_700
    label_color = EINK_INK if eink else TEXT_PRIMARY
    tick_on = EINK_INK if eink else TEXT_SECONDARY
    tick_off = EINK_INK if eink else STONE_600

    labels = list(actions)[:SLOT_COUNT]
    for i, cx in enumerate(slot_centers(w)):
        label = labels[i] if i < len(labels) else None
        draw.rectangle(
            [(cx - _TICK_W // 2, y1 + 1), (cx - _TICK_W // 2 + _TICK_W - 1, h - 1)],
            fill=tick_on if label else tick_off,
        )
        if not label:
            continue

        x0, x1 = cx - half, cx + half - 1
        if not eink:
            draw.rectangle([(x0, y0), (x1, y1)], fill=BG_ELEVATED)
        draw.rectangle([(x0, y0), (x1, y1)], outline=border, width=1)

        text = _fit(measure, label, LABEL_MAX_W, font)
        tw = int(measure.textlength(text, font=font))
        ty = y0 + (box_h - TEXT_SIZE["xs"]) // 2 - 1
        draw.text((cx - tw // 2, ty), text, fill=label_color, font=font)
