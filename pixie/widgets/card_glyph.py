from __future__ import annotations
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pixie.tokens import BG_PRIMARY, CYAN_500, STONE_500, STONE_600, STONE_700, SUCCESS

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget


@dataclass
class CardGlyph:
    """Contactless card / tag picture: rounded body, chip and signal arcs.

    ``found`` turns the outline green and adds a check mark; ``phase`` (0..1)
    from the caller's clock lights the arcs one after another while waiting.
    """

    found: bool = False
    phase: float = 0.0
    color: tuple[int, int, int] = CYAN_500  # type: ignore[assignment]

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        if w < 24 or h < 16:
            return
        edge = SUCCESS if self.found else self.color
        draw.rounded_rectangle([(x, y), (x + w - 1, y + h - 1)], radius=4, fill=STONE_700, outline=edge)
        # chip
        cw, ch = max(6, w // 5), max(5, h // 4)
        cx, cy = x + w // 8, y + h // 4
        draw.rectangle([(cx, cy), (cx + cw, cy + ch)], fill=STONE_500, outline=STONE_600)
        # signal arcs, lit in sequence
        ax, ay = x + w // 2 + w // 8, y + h // 2
        lit = int(self.phase * 4) % 4 if not self.found else 3
        for i in range(3):
            r = h // 8 * (i + 1) + 2
            bulge = r // 3 + 1
            draw.line([(ax, ay - r), (ax + bulge, ay), (ax, ay + r)],
                      fill=edge if i < lit or self.found else STONE_600, width=1)
        if self.found:
            bx, by = x + w - 12, y + h - 9
            draw.line([(bx, by), (bx + 3, by + 3), (bx + 9, by - 4)], fill=SUCCESS, width=2)
        else:
            draw.line([(x + 3, y + h - 4), (x + 3 + cw, y + h - 4)], fill=BG_PRIMARY, width=1)
