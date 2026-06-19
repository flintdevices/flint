from __future__ import annotations
from dataclasses import dataclass
from typing import Callable, TYPE_CHECKING

from pixie.render_target import ClippedDraw

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget


@dataclass
class Canvas:
    """Widget that provides a clipped local-coordinate drawing surface.

    The painter callback draws in (0, 0)-based space where (0, 0) is the
    top-left of the Canvas rect. The kit owns the screen; the painter cannot
    draw outside the bounds it was handed.
    """

    painter: Callable[["RenderTarget", "Image.Image", tuple[int, int, int, int]], None]
    bg: tuple[int, int, int] | None = None

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        if self.bg is not None:
            draw.rectangle([(x, y), (x + w - 1, y + h - 1)], fill=self.bg)
        clipped = ClippedDraw(draw, ox=x, oy=y)
        self.painter(clipped, img, (0, 0, w, h))
