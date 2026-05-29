from __future__ import annotations
from flint.display.config import ScaledDraw
from flint.display.theme import STONE_600, CYAN_500


_SCROLLBAR_W = 3


def draw_scrollbar(
    draw: ScaledDraw,
    *,
    x: int,
    y_top: int,
    height: int,
    total: int,
    visible: int,
    offset: int,
) -> None:
    """Draw a minimal vertical scrollbar when content overflows.

    Only renders when total > visible. Track is a dim line; thumb is accent-colored.
    """
    if total <= visible:
        return

    y_bot = y_top + height - 1

    draw.line([(x, y_top), (x, y_bot)], fill=STONE_600, width=_SCROLLBAR_W)

    thumb_h = max(4, round(height * visible / total))
    thumb_y = y_top + round((height - thumb_h) * offset / (total - visible))
    draw.line(
        [(x, thumb_y), (x, thumb_y + thumb_h - 1)],
        fill=CYAN_500,
        width=_SCROLLBAR_W,
    )
