from __future__ import annotations
from typing import TYPE_CHECKING

from pixie.font import load_font
from pixie.tokens import STONE_700, TEXT_MUTED, TEXT_SIZE

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget

_HINT_H = 13
HINT_H = _HINT_H


def render_key_hints(
    draw: "RenderTarget",
    img: "Image.Image",
    hints: list[tuple[str, str]],
    has_keyboard: bool = False,
    sep_color: tuple[int, int, int] = STONE_700,
    text_color: tuple[int, int, int] = TEXT_MUTED,
) -> None:
    """Render a footer bar with key-action pairs.

    hints: list of ([KEY], description) pairs, e.g. [("OK", "Run"), ("BACK", "Cancel")]
    has_keyboard: when True, key labels use a shorter bracket style

    Occupies the bottom _HINT_H pixels of the screen.
    """
    w, h = img.width, img.height
    y0 = h - _HINT_H
    draw.line([(0, y0), (w, y0)], fill=sep_color, width=1)

    font = load_font(TEXT_SIZE["xs"])
    x = 4
    for key_name, description in hints:
        label = f"[{key_name}]"
        text = f"{label} {description}"
        draw.text((x, y0 + 2), text, fill=text_color, font=font)
        try:
            x += int(draw.textlength(text, font=font)) + 10
        except Exception:
            x += len(text) * 5 + 10
        if x > w - 30:
            break
