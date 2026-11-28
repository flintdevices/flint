from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pixie.font import load_font
from pixie.tokens import (
    BG_PRIMARY, CYAN_500, STONE_500, STONE_600, SUCCESS, TEXT_MUTED, TEXT_PRIMARY, TEXT_SIZE,
)

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget

_DOT_R = 6


@dataclass
class StepTracker:
    """Numbered steps joined by a line: done = green, current = cyan, next = dim.

    ``current`` may equal ``len(steps)`` to mark every step as done.
    """

    steps: list[str] = field(default_factory=list)
    current: int = 0

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        n = len(self.steps)
        x, y, w, h = rect
        if n == 0 or w < n * 2 * _DOT_R:
            return
        font = load_font(TEXT_SIZE["xs"])
        slot = w // n
        cy = y + _DOT_R + 1

        for i in range(n - 1):
            x0 = x + i * slot + slot // 2 + _DOT_R + 2
            x1 = x + (i + 1) * slot + slot // 2 - _DOT_R - 2
            done = i < self.current
            draw.line([(x0, cy), (x1, cy)], fill=SUCCESS if done else STONE_600, width=1)

        for i, name in enumerate(self.steps):
            cx = x + i * slot + slot // 2
            done, active = i < self.current, i == self.current
            ring = SUCCESS if done else (CYAN_500 if active else STONE_500)
            draw.ellipse(
                [(cx - _DOT_R, cy - _DOT_R), (cx + _DOT_R, cy + _DOT_R)],
                fill=ring if (done or active) else BG_PRIMARY,
                outline=ring,
            )
            num = str(i + 1)
            nw = int(draw.textlength(num, font=font))
            draw.text((cx - nw // 2, cy - TEXT_SIZE["xs"] // 2 - 1), num, font=font,
                      fill=BG_PRIMARY if (done or active) else TEXT_MUTED)
            label_y = cy + _DOT_R + 2
            if label_y + TEXT_SIZE["xs"] <= y + h:
                lw = int(draw.textlength(name, font=font))
                draw.text((cx - lw // 2, label_y), name, font=font,
                          fill=TEXT_PRIMARY if active else TEXT_MUTED)
