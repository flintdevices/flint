from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pixie.tokens import CYAN_500, STONE_600, STONE_700

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget

_MIN_PULSE_PX = 2.0   # narrowest pulse we still want visible
_GAP_CAP_UNITS = 6.0  # long silences are squeezed so the data stays readable


def pulse_points(durations: list[int], width: int) -> tuple[list[tuple[int, bool]], bool]:
    """Lay signed-microsecond pulses (+high / -low) out over ``width`` pixels.

    Returns ([(x_end, is_high), ...], truncated). Silences longer than a few base
    pulses are capped so one inter-frame gap cannot flatten the whole picture;
    if even the shortest pulse would fall under ``_MIN_PULSE_PX`` the tail is
    cut instead of squashed (``truncated`` tells the caller).
    """
    mags = sorted(abs(d) for d in durations if d)
    if not mags or width <= 0:
        return [], False
    te = mags[len(mags) // 10]
    cap = te * _GAP_CAP_UNITS
    spans = [min(abs(d), cap) for d in durations if d]
    total = sum(spans)
    scale = width / total
    if te * scale < _MIN_PULSE_PX:
        scale = _MIN_PULSE_PX / te
    points: list[tuple[int, bool]] = []
    acc = 0.0
    truncated = False
    for d, span in zip((d for d in durations if d), spans):
        acc += span * scale
        if acc > width:
            truncated = True
            points.append((width, d > 0))
            break
        points.append((round(acc), d > 0))
    return points, truncated


@dataclass
class PulseTrain:
    """Square-wave picture of a captured signal (signed µs durations)."""

    durations: list[int] = field(default_factory=list)
    color: tuple[int, int, int] = CYAN_500  # type: ignore[assignment]

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        if w < 8 or h < 6:
            return
        hi_y, lo_y = y + 2, y + h - 3
        draw.rectangle([(x, y), (x + w - 1, y + h - 1)], fill=STONE_700, outline=STONE_600)
        points, _ = pulse_points(self.durations, w - 2)
        if not points:
            draw.line([(x + 1, lo_y), (x + w - 2, lo_y)], fill=STONE_600)
            return
        prev_x, prev_level = 0, None
        for x_end, high in points:
            level_y = hi_y if high else lo_y
            if prev_level is not None and prev_level != level_y:
                draw.line([(x + 1 + prev_x, prev_level), (x + 1 + prev_x, level_y)], fill=self.color)
            draw.line([(x + 1 + prev_x, level_y), (x + 1 + x_end, level_y)], fill=self.color)
            prev_x, prev_level = x_end, level_y
