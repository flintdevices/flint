from __future__ import annotations
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pixie.tokens import CYAN_500, STONE_600, STONE_700

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget


@dataclass
class ProgressBar:
    """Thin horizontal progress bar; ``fraction`` is clamped to 0..1."""

    fraction: float = 0.0
    color: tuple[int, int, int] = CYAN_500  # type: ignore[assignment]

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        if w < 3 or h < 1:
            return
        draw.rectangle([(x, y), (x + w - 1, y + h - 1)], fill=STONE_700, outline=STONE_600)
        inner = w - 2
        fill_w = round(max(0.0, min(1.0, self.fraction)) * inner)
        if fill_w > 0 and h > 2:
            draw.rectangle([(x + 1, y + 1), (x + fill_w, y + h - 2)], fill=self.color)
