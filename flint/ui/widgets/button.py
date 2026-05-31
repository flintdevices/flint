from __future__ import annotations
from dataclasses import dataclass
from typing import TYPE_CHECKING

from flint.display.config import _default_font
from flint.display.theme import CYAN_500, TEXT_MUTED, TEXT_INVERSE, TEXT_SIZE, STONE_700

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw


@dataclass
class Button:
    """Activatable element. Press OK when focused to activate.

    Usage in a tool's on_key:
        if self._focus.is_focused(MY_BTN_IDX):
            if self._btn.on_key(key):
                self._do_action()
    """
    label: str

    def on_key(self, key: str) -> bool:
        """Returns True when the button is activated (OK pressed)."""
        return key == "OK"

    def render(
        self,
        draw: "ScaledDraw",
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

        font = _default_font(TEXT_SIZE["sm"])
        try:
            tw = draw._draw.textlength(self.label, font=font)
        except Exception:
            tw = len(self.label) * 6
        th = TEXT_SIZE["sm"]
        tx = x + (w - tw) // 2
        ty = y + (h - th) // 2
        draw.text((tx, ty), self.label, fill=text_color, font=font)
