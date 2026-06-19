from __future__ import annotations
from typing import TYPE_CHECKING

from pixie.tokens import STONE_400, CYAN_500

if TYPE_CHECKING:
    from pixie.render_target import RenderTarget

_SCROLLBAR_W = 3


def draw_scrollbar(
    draw: "RenderTarget",
    *,
    x: int,
    y_top: int,
    height: int,
    total: int,
    visible: int,
    offset: int,
    accent: tuple[int, int, int] = CYAN_500,
    track: tuple[int, int, int] = STONE_400,
) -> None:
    """Draw a minimal vertical scrollbar when content overflows."""
    if total <= visible:
        return

    y_bot = y_top + height - 1
    draw.line([(x, y_top), (x, y_bot)], fill=track, width=_SCROLLBAR_W)

    thumb_h = max(4, round(height * visible / total))
    thumb_y = y_top + round((height - thumb_h) * offset / (total - visible))
    draw.line(
        [(x, thumb_y), (x, thumb_y + thumb_h - 1)],
        fill=accent,
        width=_SCROLLBAR_W,
    )
