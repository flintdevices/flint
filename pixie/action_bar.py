"""Positional action bar — one footer slot per physical action key (ADR-0022).

Some hardware has a row of keys directly below the display (on the
CardputerZero: the number keys 4–8). The action bar draws one fixed slot above
each of those keys, with a short tick pointing down to it, so the label sits
exactly over the key that fires it. Slots map to the ``KEY1``…``KEY5`` tokens
left to right. Each slot label is prefixed with its dimmed physical digit
("4 Save", "5 Delete"...) so the mapping is explicit, not just positional.

Geometry is fixed, not derived from the number of actions: a slot's center and
width never change, so slots cannot overlap however many are used. Only the
label text can overflow; it is clipped with an ellipsis at render time, and
``tests/test_action_bar_labels.py`` rejects any literal label wider than
:data:`LABEL_TEXT_MAX_W` (the slot budget minus the digit prefix) so overflow
is caught in CI rather than on the device.

Use this footer *instead of* :func:`pixie.key_hints.render_key_hints` on screens
that bind any of ``KEY1``…``KEY5``; never draw both. ``OK`` and ``ESC`` are
implicit in this mode.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Sequence

from PIL import ImageDraw

from pixie.font import load_font
from pixie.key_hints import HINT_LINE_H
from pixie.tokens import (
    BG_ELEVATED,
    EINK_INK,
    FORM_RADIUS,
    STONE_600,
    STONE_700,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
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

# Number-row hint (2026-11-30): each slot shows the physical key ("4"…"8")
# dimmed in front of its label, so a user can map a slot to its key without
# memorizing left-to-right position. This is a deliberate, scoped exception
# to the ADR-0020 12px text floor for this component only — the M5Stack
# footer reference renders smaller than 12px for secondary labels, and at
# 12px there is no room left for the digit without truncating every label.
# Keep this font a documented exception, not a precedent for dropping the
# floor elsewhere.
ACTION_BAR_FONT_SIZE = 10
_DIGIT_KEYS = ("4", "5", "6", "7", "8")
_DIGIT_GAP = 3

# ADR-0023: the bar deliberately reaches past the screens' standard 4 px
# footer padding into content space, for a more substantial-looking slot box
# (14px -> 20px). Every render path that draws this bar must reserve
# ACTION_BAR_H (not HINT_H) for its content area — see
# tools/system/file_manager.py for the reference pattern.
# ADR-0024: derived from HINT_LINE_H (the text-hint footer's raw one-line
# height), not HINT_H, so this value stays fixed even though HINT_H now
# equals it — see pixie/key_hints.py.
# ADR-0025: the tick is 5px, not 7 — the box height is the lever that makes
# the bar look substantial; the tick is only a pointer to the key and the
# total footprint (box + tick) is what both footer kinds pay for. 5px is the
# floor verified on a real CardputerZero panel (ADR-0022: 3px was invisible).
ACTION_BAR_H = HINT_LINE_H + 9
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
    return int(measure.textlength(text, font=load_font(ACTION_BAR_FONT_SIZE)))


def _digit_budget() -> int:
    """Width reserved for the widest digit ("4"-"8") plus the gap before the label."""
    from PIL import Image

    measure = ImageDraw.Draw(Image.new("1", (1, 1)))
    font = load_font(ACTION_BAR_FONT_SIZE)
    widest = max(int(measure.textlength(d, font=font)) for d in _DIGIT_KEYS)
    return widest + _DIGIT_GAP


# Budget left for the label text alone once the digit + gap are drawn first.
# Literal labels in call sites (tools/pixie/flint) are checked against this,
# not the full slot width — see tests/test_action_bar_labels.py.
LABEL_TEXT_MAX_W = LABEL_MAX_W - _digit_budget()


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
    font = load_font(ACTION_BAR_FONT_SIZE)
    from PIL import Image

    measure = ImageDraw.Draw(Image.new("1", (1, 1)))

    y0 = h - ACTION_BAR_H + _BOX_TOP_MARGIN
    y1 = h - _TICK_H - 1
    box_h = y1 - y0 + 1
    half = SLOT_W // 2

    border = EINK_INK if eink else STONE_700
    label_color = EINK_INK if eink else TEXT_PRIMARY
    digit_color = EINK_INK if eink else TEXT_SECONDARY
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
            draw.rounded_rectangle([(x0, y0), (x1, y1)], radius=FORM_RADIUS, fill=BG_ELEVATED)
        draw.rounded_rectangle([(x0, y0), (x1, y1)], radius=FORM_RADIUS, outline=border, width=1)

        digit = _DIGIT_KEYS[i]
        full = f"{digit} {label}"
        text = _fit(measure, full, LABEL_MAX_W, font)
        tw = int(measure.textlength(text, font=font))
        ty = y0 + (box_h - ACTION_BAR_FONT_SIZE) // 2 - 1
        tx = cx - tw // 2

        # The digit prefix always survives _fit's truncation (it clips from
        # the end), so the first len(digit) chars are always the digit.
        digit_part = text[:len(digit)]
        rest_part = text[len(digit):]
        draw.text((tx, ty), digit_part, fill=digit_color, font=font)
        dw = int(measure.textlength(digit_part, font=font))
        draw.text((tx + dw, ty), rest_part, fill=label_color, font=font)
