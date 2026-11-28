from __future__ import annotations
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pixie.font import load_font
from pixie.tokens import (
    ERROR, STONE_600, STONE_700, SUCCESS, TEXT_MUTED, TEXT_SIZE, WARNING,
)

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget

_SEG_W = 5
_SEG_GAP = 1
_BAR_H = 8


def signal_quality(dbm: float | None, lo: float = -110.0, hi: float = -40.0) -> tuple[str, float]:
    """Map an RSSI reading to a (plain-word label, 0..1 fill) pair.

    The words are what a beginner reads; the number stays secondary detail.
    """
    if dbm is None:
        return "NO DATA", 0.0
    frac = max(0.0, min(1.0, (dbm - lo) / (hi - lo)))
    if frac < 0.25:
        return "NONE", frac
    if frac < 0.5:
        return "WEAK", frac
    if frac < 0.75:
        return "FAIR", frac
    return "STRONG", frac


def _quality_color(label: str) -> tuple[int, int, int]:
    return {"STRONG": SUCCESS, "FAIR": WARNING, "WEAK": ERROR}.get(label, TEXT_MUTED)  # type: ignore[return-value]


@dataclass
class SignalMeter:
    """Segmented signal-strength bar with a plain-word verdict and the dBm value."""

    dbm: float | None = None
    lo: float = -110.0
    hi: float = -40.0

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        label, frac = signal_quality(self.dbm, self.lo, self.hi)
        color = _quality_color(label)
        font = load_font(TEXT_SIZE["xs"])

        n = max(1, (w + _SEG_GAP) // (_SEG_W + _SEG_GAP))
        filled = round(frac * n)
        for i in range(n):
            sx = x + i * (_SEG_W + _SEG_GAP)
            on = i < filled
            draw.rectangle(
                [(sx, y), (sx + _SEG_W - 1, y + _BAR_H - 1)],
                fill=color if on else STONE_700,
                outline=None if on else STONE_600,
            )

        text_y = y + _BAR_H + 2
        if text_y + TEXT_SIZE["xs"] > y + h:
            return
        reading = "-- dBm" if self.dbm is None else f"{self.dbm:.0f} dBm"
        draw.text((x, text_y), reading, font=font, fill=TEXT_MUTED)
        tw = int(draw.textlength(label, font=font))
        draw.text((x + w - tw, text_y), label, font=font, fill=color)
