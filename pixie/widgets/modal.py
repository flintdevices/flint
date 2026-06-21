from __future__ import annotations
from typing import Callable, TYPE_CHECKING

from pixie.font import load_font, load_icon_font
from pixie.tokens import BG_ELEVATED, STONE_600, TEXT_INVERSE, TEXT_PRIMARY, VOID, TEXT_SIZE, CYAN_500, TEXT_MUTED

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider


class Modal:
    """Confirmation overlay drawn on top of the current screen."""

    def __init__(
        self,
        title: str,
        message: str,
        confirm: str = "YES",
        cancel: str = "NO",
        on_result: Callable[[bool], None] = lambda _: None,
        sprite: str | None = None,
    ) -> None:
        self._title = title
        self._message = message
        self._confirm = confirm
        self._cancel = cancel
        self._on_result = on_result
        self._sprite = sprite
        self._focus = 0
        self._active = True

    @property
    def active(self) -> bool:
        return self._active

    def dismiss(self) -> None:
        self._active = False

    def on_key(self, key: str) -> None:
        if key in ("LEFT", "RIGHT"):
            self._focus = 1 - self._focus
        elif key == "OK":
            self._active = False
            self._on_result(self._focus == 0)
        elif key == "BACK":
            self._active = False
            self._on_result(False)

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        theme: "ThemeProvider | None" = None,
    ) -> None:
        w, h = img.width, img.height
        pad_x = 24
        pad_y = 40
        box_x0 = pad_x
        box_y0 = pad_y
        box_x1 = w - pad_x
        box_y1 = h - pad_y

        draw.rectangle([0, 0, w, h], fill=VOID)
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], fill=BG_ELEVATED)
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], outline=STONE_600, width=1)

        font_sm = load_font(TEXT_SIZE["sm"])
        font_xs = load_font(TEXT_SIZE["xs"])
        icon_font = load_icon_font(TEXT_SIZE["sm"])

        accent = theme.accent if theme else CYAN_500
        muted  = theme.muted  if theme else TEXT_MUTED

        title_x = box_x0 + 8
        if self._sprite:
            draw.text((title_x, box_y0 + 6), self._sprite, fill=accent, font=icon_font)
            try:
                sw = int(draw.textlength(self._sprite, font=icon_font))
            except Exception:
                sw = TEXT_SIZE["sm"]
            title_x += sw + 4

        draw.text((title_x, box_y0 + 6), self._title, fill=accent, font=font_sm)
        draw.line([(box_x0, box_y0 + 18), (box_x1, box_y0 + 18)], fill=STONE_600, width=1)

        msg_y = box_y0 + 22
        for line in self._message.split("\n"):
            draw.text((box_x0 + 8, msg_y), line, fill=TEXT_PRIMARY, font=font_xs)
            msg_y += 12

        btn_y = box_y1 - 20
        mid_x = (box_x0 + box_x1) // 2

        confirm_fill = accent if self._focus == 0 else None
        confirm_text = TEXT_INVERSE if self._focus == 0 else muted
        cancel_fill  = accent if self._focus == 1 else None
        cancel_text  = TEXT_INVERSE if self._focus == 1 else muted

        draw.rectangle([box_x0 + 8, btn_y, mid_x - 4, btn_y + 14], fill=confirm_fill, outline=accent, width=1)
        draw.text((box_x0 + 14, btn_y + 2), self._confirm, fill=confirm_text, font=font_xs)

        draw.rectangle([mid_x + 4, btn_y, box_x1 - 8, btn_y + 14], fill=cancel_fill, outline=muted, width=1)
        draw.text((mid_x + 10, btn_y + 2), self._cancel, fill=cancel_text, font=font_xs)
