from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from flint.display.config import _default_font
from flint.display.theme import CYAN_500, STONE_600, TEXT_MUTED, TEXT_SIZE

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw


@dataclass
class LineChart:
    samples: list[float] = field(default_factory=list)
    label: str = ""
    color: tuple[int, int, int] = CYAN_500  # type: ignore[assignment]

    def render(
        self,
        draw: "ScaledDraw",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        font = _default_font(TEXT_SIZE["xs"])

        axis_label_w = 24
        pad_bottom = 12
        pad_top = 4

        plot_x = x + axis_label_w
        plot_y = y + pad_top
        plot_w = w - axis_label_w - 4
        plot_h = h - pad_top - pad_bottom

        draw.line([(plot_x, plot_y), (plot_x, plot_y + plot_h)], fill=STONE_600, width=1)
        draw.line([(plot_x, plot_y + plot_h), (plot_x + plot_w, plot_y + plot_h)], fill=STONE_600, width=1)

        if self.label:
            draw.text((x, y), self.label, fill=TEXT_MUTED, font=font)

        if len(self.samples) < 2:
            return

        lo = min(self.samples)
        hi = max(self.samples)
        span = hi - lo if hi != lo else 1.0

        draw.text((x, plot_y), f"{hi:.0f}", fill=TEXT_MUTED, font=font)
        draw.text((x, plot_y + plot_h - 10), f"{lo:.0f}", fill=TEXT_MUTED, font=font)

        def _px(val: float, idx: int) -> tuple[int, int]:
            px_x = plot_x + round(idx * plot_w / (len(self.samples) - 1))
            px_y = plot_y + plot_h - round((val - lo) / span * plot_h)
            return (px_x, px_y)

        points = [_px(v, i) for i, v in enumerate(self.samples)]
        for i in range(len(points) - 1):
            draw.line([points[i], points[i + 1]], fill=self.color, width=1)
