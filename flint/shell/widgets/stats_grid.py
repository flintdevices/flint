from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from flint.shell.widgets.stat_card import StatCard

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw


@dataclass
class StatsGrid:
    """Renders up to 4 StatCards in a 2x2 grid within rect."""
    cards: list[StatCard] = field(default_factory=list)

    def render(
        self,
        draw: "ScaledDraw",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        cols, rows = 2, 2
        cell_w = w // cols
        cell_h = h // rows
        gap = 2

        for i, card in enumerate(self.cards[:4]):
            col = i % cols
            row = i // cols
            cx = x + col * cell_w + gap
            cy = y + row * cell_h + gap
            cw = cell_w - gap * 2
            ch = cell_h - gap * 2
            card.render(draw, img, (cx, cy, cw, ch))
