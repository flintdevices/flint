from __future__ import annotations

from typing import Callable, TYPE_CHECKING

from pixie.font import load_font
from pixie.tokens import BG_ELEVATED, STONE_600, VOID, TEXT_SIZE, CYAN_500

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider

Rect = tuple[int, int, int, int]
Painter = Callable[["RenderTarget", "Image.Image", Rect], None]


class InfoPanel:
    """Generic content overlay closed by BACK. Body drawn by a painter callback."""

    def __init__(self, title: str, painter: Painter) -> None:
        self._title = title
        self._painter = painter
        self._active = True

    @property
    def active(self) -> bool:
        return self._active

    def on_key(self, key: str) -> bool:
        if key == "BACK":
            self._active = False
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

        body_rect = (x0 + 4, y0 + 22, x1 - 4, y1 - 4)
        self._painter(draw, img, body_rect)
