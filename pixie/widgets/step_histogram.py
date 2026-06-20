from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pixie.tokens import CYAN_500, STONE_700

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget


@dataclass
class StepHistogram:
    """Bar-chart histogram that plots the most recent N samples left-to-right.

    Each bar spans ``bar_width`` pixels wide and is proportional to
    ``sample / max_val``.  Older samples scroll off the left edge as new
    ones arrive.
    """

    samples: list[float] = field(default_factory=list)
    fg_color: tuple[int, int, int] = CYAN_500  # type: ignore[assignment]
    bg_color: tuple[int, int, int] = STONE_700  # type: ignore[assignment]
    max_val: float = 100.0
    bar_width: int = 4

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        draw.rectangle([(x, y), (x + w - 1, y + h - 1)], fill=self.bg_color)
        if not self.samples or self.max_val <= 0 or w < 2 or h < 2:
            return
        n = min(len(self.samples), w // self.bar_width)
        if n == 0:
            return
        disp = self.samples[-n:]
        for i, val in enumerate(disp):
            bar_h = max(0, int(val / self.max_val * (h - 1)))
            if bar_h == 0:
                continue
            bx = x + i * self.bar_width
            draw.rectangle(
                [(bx, y + h - 1 - bar_h), (bx + self.bar_width - 2, y + h - 1)],
                fill=self.fg_color,
            )
