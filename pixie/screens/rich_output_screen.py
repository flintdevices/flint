from __future__ import annotations
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from pixie.font import load_font
from pixie.key_hints import render_key_hints
from pixie.layout import text_row_height
from pixie.tokens import (
    TEXT_PRIMARY, TEXT_MUTED, TEXT_ACCENT, STONE_700,
    SUCCESS, ERROR, TEXT_SIZE,
)
from pixie.widgets.widget import Widget
from pixie.i18n import tr

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget

# This header is a lighter custom bar (no gradient chrome like
# pixie.primitives.HEADER_H): a TEXT_SIZE["xs"] text row starting at y=4.
# Height derived from that font's metrics (ADR-0020).
_HEADER_H = 4 + text_row_height(TEXT_SIZE["xs"])
HEADER_H = _HEADER_H  # public alias — callers laying out WidgetLayout pages
                      # against this header import this instead of
                      # re-declaring their own _HEADER_H literal.


@dataclass
class WidgetLayout:
    widget: Widget
    rect: tuple[int, int, int, int]


class RichOutputScreen:
    def __init__(
        self,
        title: str,
        pages: list[list[WidgetLayout]],
        extra_hints: "list[tuple[str, str]] | None" = None,
    ) -> None:
        self._title = title
        self._pages = pages
        self.page_idx: int = 0
        self.status: str = "RUNNING"
        self.kill_requested: bool = False
        # Lets a ShellTool subclass that layers an extra key (e.g. a Clear
        # slot not handled by ShellTool.on_key, ADR-0011) advertise it in
        # this screen's own footer instead of adding a second
        # render_key_hints call on top (forbidden — RichOutputScreen owns
        # its footer). Capped so ◄► / extras / ESC never exceed the
        # text-hint footer's 4-hint budget (ADR-0022).
        self._extra_hints = list(extra_hints or [])[:2]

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
        hints = [("◄ ►", tr("Screens")), *self._extra_hints, ("ESC", tr("Back"))]
        render_key_hints(draw, img, hints)
