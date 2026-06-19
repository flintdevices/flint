from __future__ import annotations
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from pixie.font import load_font
from pixie.tokens import (
    TEXT_PRIMARY, TEXT_MUTED, TEXT_ACCENT, STONE_700,
    SUCCESS, ERROR, TEXT_SIZE,
)
from pixie.widgets.widget import Widget

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget

_HEADER_H = 18
_FOOTER_H = 14


@dataclass
class WidgetLayout:
    widget: Widget
    rect: tuple[int, int, int, int]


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

    def render(self, draw: "RenderTarget", img: "Image.Image", theme: Any = None) -> None:
        self._render_header(draw, img)
        self._render_widgets(draw, img)
        self._render_footer(draw, img)

    def _render_header(self, draw: "RenderTarget", img: "Image.Image") -> None:
        w = img.width
        font = load_font(TEXT_SIZE["xs"])
        draw.text((8, 4), self._title.upper(), fill=TEXT_ACCENT, font=font)
        n = len(self._pages)
        dot_total = n * 8
        dot_x = (w - dot_total) // 2
        for i in range(n):
            dot = "●" if i == self.page_idx else "○"
            fill = TEXT_PRIMARY if i == self.page_idx else TEXT_MUTED
            draw.text((dot_x + i * 8, 4), dot, fill=fill, font=font)
        status_color = TEXT_ACCENT if self.status == "RUNNING" else (
            SUCCESS if self.status == "DONE" else ERROR
        )
        status_text = f"[{self.status}]"
        try:
            tw = draw.textlength(status_text, font=font)
        except Exception:
            tw = len(status_text) * 6
        draw.text((w - tw - 8, 4), status_text, fill=status_color, font=font)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700, width=1)

    def _render_widgets(self, draw: "RenderTarget", img: "Image.Image") -> None:
        if not self._pages:
            return
        for layout in self._pages[self.page_idx]:
            layout.widget.render(draw, img, layout.rect)

    def _render_footer(self, draw: "RenderTarget", img: "Image.Image") -> None:
        w, h = img.width, img.height
        font = load_font(TEXT_SIZE["xs"])
        y = h - _FOOTER_H + 2
        draw.line([(0, h - _FOOTER_H), (w, h - _FOOTER_H)], fill=STONE_700, width=1)
        draw.text((8, y), "[◄ ►] SCREENS", fill=TEXT_MUTED, font=font)
        back_text = "[BACK]"
        try:
            tw = draw.textlength(back_text, font=font)
        except Exception:
            tw = len(back_text) * 6
        draw.text((w - tw - 8, y), back_text, fill=TEXT_MUTED, font=font)
