from __future__ import annotations
from dataclasses import dataclass
from typing import TYPE_CHECKING

from flint.display.config import _default_font
from flint.display.theme import TEXT_MUTED, TEXT_PRIMARY, TEXT_SIZE, STONE_700

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw


@dataclass
class StatCard:
    label: str
    value: str | None
    color: tuple[int, int, int] = TEXT_PRIMARY  # type: ignore[assignment]

    def render(
        self,
        draw: "ScaledDraw",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        draw.rectangle([x, y, x + w - 1, y + h - 1], fill=None, outline=STONE_700, width=1)
        label_font = _default_font(TEXT_SIZE["xs"])
        draw.text((x + 4, y + 3), self.label, fill=TEXT_MUTED, font=label_font)
        value_font = _default_font(TEXT_SIZE["lg"])
        val = self.value if self.value is not None else "--"
        draw.text((x + 4, y + 14), val, fill=self.color, font=value_font)
