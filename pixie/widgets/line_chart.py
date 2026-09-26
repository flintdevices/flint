from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pixie.font import load_font
from pixie.layout import text_row_height
from pixie.tokens import CYAN_500, STONE_600, TEXT_MUTED, TEXT_SIZE

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget


@dataclass
class LineChart:
    samples: list[float] = field(default_factory=list)
    label: str = ""
    color: tuple[int, int, int] = CYAN_500  # type: ignore[assignment]

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        font = load_font(TEXT_SIZE["xs"])

        axis_label_w = 24
        pad_bottom = 12
        # When a units label is set, it and the y-axis "hi" value used to
        # both draw at ~y+4 — a 4px gap never separated them at any font
        # size, it just went unnoticed until TEXT_SIZE["xs"] grew (ADR-0020).
        # Reserve a full text row for the label so the hi value naturally
        # lands below it instead of on top of it.
        pad_top = 4 + (text_row_height(TEXT_SIZE["xs"]) if self.label else 0)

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
