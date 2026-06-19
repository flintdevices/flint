from __future__ import annotations
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pixie.font import load_font
from pixie.tokens import CYAN_500, TEXT_MUTED, TEXT_INVERSE, TEXT_SIZE, STONE_700

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget


@dataclass
class Button:
    """Activatable element. Press OK when focused to activate."""
    label: str

    def on_key(self, key: str) -> bool:
        return key == "OK"

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
        focused: bool = False,
        accent: tuple[int, int, int] = CYAN_500,
        muted: tuple[int, int, int] = TEXT_MUTED,
    ) -> None:
        x, y, w, h = rect
        x1, y1 = x + w - 1, y + h - 1

        if focused:
            draw.rectangle([x, y, x1, y1], fill=accent)
            text_color = TEXT_INVERSE
        else:
            draw.rectangle([x, y, x1, y1], fill=None, outline=STONE_700, width=1)
            text_color = muted

        font = load_font(TEXT_SIZE["sm"])
        try:
            tw = draw.textlength(self.label, font=font)
        except Exception:
            tw = len(self.label) * 6
        th = TEXT_SIZE["sm"]
        tx = x + (w - tw) // 2
        ty = y + (h - th) // 2
        draw.text((tx, ty), self.label, fill=text_color, font=font)
