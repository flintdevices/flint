from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pixie.font import load_font
from pixie.tokens import (
    CYAN_500, CYAN_700, STONE_600, STONE_700, TEXT_MUTED, TEXT_SIZE, WARNING,
)

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget

_AXIS_W = 28
_AXIS_H = 14


@dataclass
class SpectrumBars:
    """Bar spectrum: one bar per sweep point, peak highlighted, with grid + axis.

    ``values`` are dBm (``None`` = not measured yet, drawn as a faint stub);
    ``x_labels`` are ``(index, text)`` pairs placed under the matching bar.
    """

    values: list[float | None] = field(default_factory=list)
    peak_idx: int | None = None
    cursor_idx: int | None = None  # point being measured right now
    lo: float = -110.0
    hi: float = -40.0
    x_labels: list[tuple[int, str]] = field(default_factory=list)

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        n = len(self.values)
        px, py = x + _AXIS_W, y + 2
        pw, ph = w - _AXIS_W - 2, h - _AXIS_H - 2
        if n == 0 or pw < n or ph < 10:
            return
        font = load_font(TEXT_SIZE["xs"])
        span = self.hi - self.lo

        # grid + dBm scale: faint lines every third of the range
        for frac, text in ((0.0, f"{self.hi:.0f}"), (0.5, f"{(self.hi + self.lo) / 2:.0f}")):
            gy = py + round(frac * (ph - 1))
            draw.line([(px, gy), (px + pw - 1, gy)], fill=STONE_700)
            draw.text((x, gy - 6), text, font=font, fill=TEXT_MUTED)
        base_y = py + ph - 1
        draw.line([(px, base_y), (px + pw - 1, base_y)], fill=STONE_600)
        draw.text((x, base_y - 12), f"{self.lo:.0f}", font=font, fill=TEXT_MUTED)

        slot = pw / n
        bar_w = max(1, int(slot) - 1)
        if self.cursor_idx is not None and 0 <= self.cursor_idx < n:
            # faint full-height column: "the sweep is measuring here right now"
            cx = px + round(self.cursor_idx * slot)
            draw.rectangle([(cx, py), (cx + bar_w - 1, base_y)], fill=STONE_700, outline=STONE_600)
        for i, v in enumerate(self.values):
            bx = px + round(i * slot)
            if v is None:
                draw.line([(bx, base_y), (bx + bar_w - 1, base_y)], fill=STONE_600)
                continue
            frac = max(0.0, min(1.0, (v - self.lo) / span))
            bar_h = max(1, round(frac * (ph - 2)))
            color = WARNING if i == self.peak_idx else (CYAN_500 if frac > 0.45 else CYAN_700)
            draw.rectangle([(bx, base_y - bar_h), (bx + bar_w - 1, base_y - 1)], fill=color)

        for idx, text in self.x_labels:
            if 0 <= idx < n:
                lw = int(draw.textlength(text, font=font))
                lx = px + round(idx * slot) + bar_w // 2 - lw // 2
                lx = max(x, min(x + w - lw, lx))
                draw.text((lx, base_y + 2), text, font=font, fill=TEXT_MUTED)
