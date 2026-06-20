from __future__ import annotations
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pixie.tokens import CYAN_500, STONE_600, STONE_700

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget


@dataclass
class PieChart:
    """Circular pie chart that fills a sector proportional to ``used_pct``.

    The pie is centred inside ``rect``.  The used sector starts at the top
    (−90°) and sweeps clockwise.  ``used_pct`` must be in the range 0–100.
    """

    used_pct: float = 0.0
    used_color: tuple[int, int, int] = CYAN_500  # type: ignore[assignment]
    bg_color: tuple[int, int, int] = STONE_700  # type: ignore[assignment]
    outline_color: tuple[int, int, int] = STONE_600  # type: ignore[assignment]

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        r = min(w, h) // 2
        if r < 1:
            return
        cx = x + w // 2
        cy = y + h // 2
        bbox = [(cx - r, cy - r), (cx + r, cy + r)]
        draw.ellipse(bbox, fill=self.bg_color, outline=self.outline_color, width=1)
        if self.used_pct > 0:
            end = -90.0 + self.used_pct / 100.0 * 360.0
            draw.pieslice(
                [(cx - r, cy - r), (cx + r, cy + r)],
                start=-90.0,
                end=end,
                fill=self.used_color,
            )
