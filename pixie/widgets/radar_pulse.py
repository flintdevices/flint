from __future__ import annotations
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pixie.tokens import BG_PRIMARY, CYAN_500

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget

_RINGS = 3


def _fade(color: tuple[int, int, int], bg: tuple[int, int, int], alpha: float) -> tuple[int, int, int]:
    a = max(0.0, min(1.0, alpha))
    return (
        round(bg[0] + (color[0] - bg[0]) * a),
        round(bg[1] + (color[1] - bg[1]) * a),
        round(bg[2] + (color[2] - bg[2]) * a),
    )


@dataclass
class RadarPulse:
    """Expanding concentric rings — "the radio is active" feedback.

    ``phase`` (0..1, wraps) comes from the caller's clock so the animation is
    deterministic in tests; ``outward=False`` collapses the rings inward, used
    to tell *receiving* apart from *transmitting*.
    """

    phase: float = 0.0
    color: tuple[int, int, int] = CYAN_500  # type: ignore[assignment]
    bg: tuple[int, int, int] = BG_PRIMARY  # type: ignore[assignment]
    outward: bool = True

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        r_max = min(w, h) // 2
        if r_max < 3:
            return
        cx, cy = x + w // 2, y + h // 2
        for k in range(_RINGS):
            t = (self.phase + k / _RINGS) % 1.0
            if not self.outward:
                t = 1.0 - t
            r = max(1, round(t * r_max))
            alpha = (1.0 - t) if self.outward else t
            draw.ellipse(
                [(cx - r, cy - r), (cx + r, cy + r)],
                outline=_fade(self.color, self.bg, alpha),
                width=1,
            )
        dot = max(1, r_max // 5)
        draw.ellipse([(cx - dot, cy - dot), (cx + dot, cy + dot)], fill=self.color)
