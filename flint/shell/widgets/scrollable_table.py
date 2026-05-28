from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from flint.display.config import _default_font
from flint.display.theme import (
    BG_ELEVATED, BG_SECONDARY, CYAN_500, STONE_500, STONE_800,
    TEXT_MUTED, TEXT_PRIMARY, TEXT_SIZE,
)

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw

_ROW_H = 14


@dataclass
class ScrollableTable:
    columns: list[str]
    col_widths: list[int]
    rows: list[list[str]] = field(default_factory=list)
    scroll_offset: int = 0
    highlight_last: bool = False

    def on_key(self, key: str) -> None:
        if key == "DOWN":
            self.scroll_offset = min(self.scroll_offset + 1, max(0, len(self.rows) - 1))
        elif key == "UP":
            self.scroll_offset = max(self.scroll_offset - 1, 0)

    def render(
        self,
        draw: "ScaledDraw",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        font = _default_font(TEXT_SIZE["xs"])

        # Header
        draw.rectangle([x, y, x + w - 1, y + _ROW_H - 1], fill=STONE_800)
        cx = x
        for col, cw in zip(self.columns, self.col_widths):
            draw.text((cx + 2, y + 2), col, fill=TEXT_MUTED, font=font)
            cx += cw

        # Data rows
        visible_h = h - _ROW_H
        max_rows = visible_h // _ROW_H
        visible = self.rows[self.scroll_offset: self.scroll_offset + max_rows]

        for i, row in enumerate(visible):
            ry = y + _ROW_H + i * _ROW_H
            bg = BG_ELEVATED if i % 2 == 0 else BG_SECONDARY
            draw.rectangle([x, ry, x + w - 3, ry + _ROW_H - 1], fill=bg)

            is_last = (
                self.highlight_last
                and (self.scroll_offset + i) == len(self.rows) - 1
            )
            text_color = CYAN_500 if is_last else TEXT_PRIMARY

            cx = x
            for cell, cw in zip(row, self.col_widths):
                draw.text((cx + 2, ry + 2), str(cell), fill=text_color, font=font)
                cx += cw

        # Scroll indicator
        if len(self.rows) > max_rows and max_rows > 0:
            bar_h = max(4, h * max_rows // len(self.rows))
            bar_y = y + _ROW_H + (h - _ROW_H - bar_h) * self.scroll_offset // max(1, len(self.rows) - max_rows)
            draw.rectangle([x + w - 2, bar_y, x + w - 1, bar_y + bar_h], fill=STONE_500)
