from __future__ import annotations

from typing import Callable, TYPE_CHECKING

from pixie.font import load_font
from pixie.tokens import (
    BG_ELEVATED, STONE_600, TEXT_INVERSE, TEXT_PRIMARY,
    VOID, TEXT_SIZE, CYAN_500, TEXT_MUTED,
)

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider


class ContextMenu:
    """Focusable action-list overlay. Closed by OK (calls on_select) or BACK."""

    def __init__(
        self,
        title: str,
        items: list[str],
        on_select: Callable[[str], None],
    ) -> None:
        self._title = title
        self._items = list(items)
        self._on_select = on_select
        self._focus = 0
        self._active = True

    @property
    def active(self) -> bool:
        return self._active

    def dismiss(self) -> None:
        self._active = False

    def on_key(self, key: str) -> None:
        if not self._items:
            if key == "BACK":
                self._active = False
            return
        if key == "DOWN":
            self._focus = (self._focus + 1) % len(self._items)
        elif key == "UP":
            self._focus = (self._focus - 1) % len(self._items)
        elif key == "OK":
            item = self._items[self._focus]
            self._active = False
            self._on_select(item)
        elif key == "BACK":
            self._active = False

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        theme: "ThemeProvider | None" = None,
    ) -> None:
        w, h = img.width, img.height
        pad_x, pad_y = 24, 40
        box_x0, box_y0 = pad_x, pad_y
        box_x1, box_y1 = w - pad_x, h - pad_y

        accent = theme.accent if theme else CYAN_500
        _ = theme.muted if theme else TEXT_MUTED  # available for future use

        draw.rectangle([0, 0, w, h], fill=VOID)
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], fill=BG_ELEVATED)
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], outline=STONE_600, width=1)

        font_sm = load_font(TEXT_SIZE["sm"])
        font_xs = load_font(TEXT_SIZE["xs"])

        draw.text((box_x0 + 8, box_y0 + 5), self._title, fill=accent, font=font_sm)
        draw.line([(box_x0, box_y0 + 18), (box_x1, box_y0 + 18)], fill=STONE_600, width=1)

        row_h = TEXT_SIZE["sm"] + 4
        y = box_y0 + 22
        for i, item in enumerate(self._items):
            focused = i == self._focus
            if focused:
                draw.rectangle(
                    [box_x0 + 2, y - 1, box_x1 - 2, y + row_h - 1],
                    fill=accent,
                )
            draw.text(
                (box_x0 + 8, y),
                item,
                font=font_xs,
                fill=TEXT_INVERSE if focused else TEXT_PRIMARY,
            )
            y += row_h
