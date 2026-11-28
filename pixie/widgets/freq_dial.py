from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pixie.font import load_font
from pixie.tokens import CYAN_500, STONE_300, STONE_600, TEXT_MUTED, TEXT_PRIMARY, TEXT_SIZE, WARNING

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget


@dataclass
class FreqDial:
    """Radio-style tuning ruler centred on ``freq_mhz``.

    The ruler shows ``span_mhz`` of spectrum around the tuned frequency with a
    tick per MHz; ``marks`` are well-known frequencies drawn as dots on the
    ruler so a beginner can see "433.92 is right there" while tuning.
    """

    freq_mhz: float = 433.92
    span_mhz: float = 20.0
    marks: list[float] = field(default_factory=list)

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        if w < 40 or h < 20:
            return
        big = load_font(TEXT_SIZE["lg"])
        small = load_font(TEXT_SIZE["xs"])

        readout = f"{self.freq_mhz:.2f} MHz"
        tw = int(draw.textlength(readout, font=big))
        draw.text((x + (w - tw) // 2, y), readout, font=big, fill=TEXT_PRIMARY)

        ruler_y = y + h - 20  # leave room for tick labels inside the rect
        cx = x + w // 2
        px_per_mhz = w / self.span_mhz
        lo = self.freq_mhz - self.span_mhz / 2
        draw.line([(x, ruler_y), (x + w - 1, ruler_y)], fill=STONE_600)

        first = int(lo) + (0 if lo == int(lo) else 1)
        mhz = first
        while mhz <= lo + self.span_mhz:
            tx = x + round((mhz - lo) * px_per_mhz)
            major = mhz % 5 == 0
            draw.line([(tx, ruler_y), (tx, ruler_y + (6 if major else 3))],
                      fill=STONE_300 if major else STONE_600)
            if major and x + 12 < tx < x + w - 12:
                label = str(mhz)
                lw = int(draw.textlength(label, font=small))
                draw.text((tx - lw // 2, ruler_y + 6), label, font=small, fill=TEXT_MUTED)
            mhz += 1

        for m in self.marks:
            if lo <= m <= lo + self.span_mhz:
                mx = x + round((m - lo) * px_per_mhz)
                draw.ellipse([(mx - 2, ruler_y - 5), (mx + 2, ruler_y - 1)], fill=WARNING)

        draw.line([(cx, ruler_y - 8), (cx, ruler_y + 6)], fill=CYAN_500, width=2)
