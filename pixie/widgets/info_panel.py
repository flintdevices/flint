from __future__ import annotations

from typing import Callable, TYPE_CHECKING

from pixie.font import load_font
from pixie.tokens import BG_ELEVATED, STONE_600, VOID, TEXT_SIZE, CYAN_500

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider

Rect = tuple[int, int, int, int]
# Painter returns total content height (int) to enable scroll, or None for no scroll.
Painter = Callable[["RenderTarget", "Image.Image", Rect], "int | None"]

_LINE_STEP = TEXT_SIZE["sm"] + 2


class InfoPanel:
    """Generic content overlay closed by BACK. Body drawn by a painter callback.

    If the painter returns an int, it is treated as the total content height in
    pixels and UP/DOWN scroll the body. Painters returning None disable scroll.
    Scroll is implemented by shifting the body rect upward; content above the
    visible area is naturally clipped by the panel border drawn on top.
    """

    def __init__(self, title: str, painter: Painter) -> None:
        self._title = title
        self._painter = painter
        self._active = True
        self._scroll_offset: int = 0
        self._content_height: int | None = None
        self._body_rect: Rect | None = None

    @property
    def active(self) -> bool:
        return self._active

    def on_key(self, key: str) -> bool:
        if key == "BACK":
            self._active = False
            return True
        if key in ("DOWN", "UP") and self._content_height is not None and self._body_rect is not None:
            rect_h = self._body_rect[3] - self._body_rect[1]
            max_offset = max(0, self._content_height - rect_h)
            if key == "DOWN":
                self._scroll_offset = min(self._scroll_offset + _LINE_STEP, max_offset)
            else:
                self._scroll_offset = max(self._scroll_offset - _LINE_STEP, 0)
        return True  # always consume

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        theme: "ThemeProvider | None" = None,
    ) -> None:
        w, h = img.width, img.height
        pad_x, pad_y = 20, 28
        x0, y0 = pad_x, pad_y
        x1, y1 = w - pad_x, h - pad_y

        accent = theme.accent if theme else CYAN_500

        draw.rectangle([0, 0, w, h], fill=VOID)
        draw.rectangle([x0, y0, x1, y1], fill=BG_ELEVATED)
        draw.rectangle([x0, y0, x1, y1], outline=STONE_600, width=1)

        font_sm = load_font(TEXT_SIZE["sm"])
        draw.text((x0 + 8, y0 + 5), self._title, fill=accent, font=font_sm)
        draw.line([(x0, y0 + 18), (x1, y0 + 18)], fill=STONE_600, width=1)

        body_rect: Rect = (x0 + 4, y0 + 22, x1 - 4, y1 - 4)
        self._body_rect = body_rect

        # Shift the rect upward by scroll_offset so the painter draws starting
        # at the right logical position; content above y0+22 is drawn but then
        # covered when we redraw the panel border.
        scrolled_rect: Rect = (
            body_rect[0],
            body_rect[1] - self._scroll_offset,
            body_rect[2],
            body_rect[3] - self._scroll_offset + (self._content_height or 0),
        )
        content_h = self._painter(draw, img, scrolled_rect)
        if isinstance(content_h, int):
            self._content_height = content_h

        # Redraw border to clip overflowed content at the top
        draw.rectangle([x0, y0, x1, y0 + 22], fill=BG_ELEVATED)
        draw.rectangle([x0, y0, x1, y1], outline=STONE_600, width=1)
        draw.text((x0 + 8, y0 + 5), self._title, fill=accent, font=font_sm)
        draw.line([(x0, y0 + 18), (x1, y0 + 18)], fill=STONE_600, width=1)

        # Scroll indicators
        if self._content_height is not None:
            rect_h = body_rect[3] - body_rect[1]
            if self._scroll_offset > 0:
                draw.text((x1 - 10, y0 + 20), "▲", fill=accent, font=font_sm)
            if self._scroll_offset < self._content_height - rect_h:
                draw.text((x1 - 10, y1 - 12), "▼", fill=accent, font=font_sm)
