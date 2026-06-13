from __future__ import annotations
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT, _default_font
from flint.display.theme import (
    TEXT_PRIMARY, TEXT_MUTED, TEXT_ACCENT, STONE_700,
    SUCCESS, ERROR, TEXT_SIZE,
)
from flint.ui.widgets.widget import Widget

if TYPE_CHECKING:
    from PIL import Image


_HEADER_H = 18
_FOOTER_H = 14


@dataclass
class WidgetLayout:
    widget: Widget
    rect: tuple[int, int, int, int]  # x, y, w, h


class RichOutputScreen:
    def __init__(self, title: str, pages: list[list[WidgetLayout]]) -> None:
        self._title = title
        self._pages = pages
        self.page_idx: int = 0
        self.status: str = "RUNNING"
        self.kill_requested: bool = False

    def finish(self, returncode: int) -> None:
        self.status = "DONE" if returncode == 0 else f"ERR:{returncode}"

    def on_key(self, key: str) -> str | None:
        n = len(self._pages)
        if key == "RIGHT":
            self.page_idx = (self.page_idx + 1) % n
        elif key == "LEFT":
            self.page_idx = (self.page_idx - 1) % n
        elif key == "BACK":
            self.kill_requested = True
            return "BACK"
        return None

    def render(self, draw: ScaledDraw, img: "Image.Image", theme: Any | None = None) -> None:
        self._render_header(draw, img)
        self._render_widgets(draw, img)
        self._render_footer(draw, img)

    def _render_header(self, draw: ScaledDraw, img: "Image.Image") -> None:
        font = _default_font(TEXT_SIZE["xs"])
        draw.text((8, 4), self._title.upper(), fill=TEXT_ACCENT, font=font)
        n = len(self._pages)
        dot_total = n * 8
        dot_x = (DISPLAY_WIDTH - dot_total) // 2
        for i in range(n):
            dot = "●" if i == self.page_idx else "○"
            fill = TEXT_PRIMARY if i == self.page_idx else TEXT_MUTED
            draw.text((dot_x + i * 8, 4), dot, fill=fill, font=font)
        status_color = TEXT_ACCENT if self.status == "RUNNING" else (
            SUCCESS if self.status == "DONE" else ERROR
        )
        status_text = f"[{self.status}]"
        tw = draw._draw.textlength(status_text, font=font)
        draw.text((DISPLAY_WIDTH - tw - 8, 4), status_text, fill=status_color, font=font)
        draw.line([(0, _HEADER_H), (DISPLAY_WIDTH, _HEADER_H)], fill=STONE_700, width=1)

    def _render_widgets(self, draw: ScaledDraw, img: "Image.Image") -> None:
        if not self._pages:
            return
        for layout in self._pages[self.page_idx]:
            layout.widget.render(draw, img, layout.rect)

    def _render_footer(self, draw: ScaledDraw, img: "Image.Image") -> None:
        font = _default_font(TEXT_SIZE["xs"])
        y = DISPLAY_HEIGHT - _FOOTER_H + 2
        draw.line(
            [(0, DISPLAY_HEIGHT - _FOOTER_H), (DISPLAY_WIDTH, DISPLAY_HEIGHT - _FOOTER_H)],
            fill=STONE_700, width=1,
        )
        draw.text((8, y), "[◄ ►] SCREENS", fill=TEXT_MUTED, font=font)
        back_text = "[BACK]"
        tw = draw._draw.textlength(back_text, font=font)
        draw.text((DISPLAY_WIDTH - tw - 8, y), back_text, fill=TEXT_MUTED, font=font)
