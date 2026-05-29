from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from flint.display.theme import CYAN_500, STONE_700

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw


@dataclass
class Sparkline:
    samples: list[float] = field(default_factory=list)
    color: tuple[int, int, int] = CYAN_500  # type: ignore[assignment]

    def render(
        self,
        draw: "ScaledDraw",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        draw.rectangle([x, y, x + w - 1, y + h - 1], fill=None, outline=STONE_700, width=1)

        if len(self.samples) < 2:
            return

        pad = 4
        chart_x = x + pad
        chart_y = y + pad
        chart_w = w - pad * 2
        chart_h = h - pad * 2

        lo = min(self.samples)
        hi = max(self.samples)
        span = hi - lo if hi != lo else 1.0

        def _px(val: float, idx: int) -> tuple[int, int]:
            px_x = chart_x + round(idx * chart_w / (len(self.samples) - 1))
            px_y = chart_y + chart_h - round((val - lo) / span * chart_h)
            return (px_x, px_y)

        points = [_px(v, i) for i, v in enumerate(self.samples)]
        for i in range(len(points) - 1):
            draw.line([points[i], points[i + 1]], fill=self.color, width=1)
