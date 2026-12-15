from __future__ import annotations
from typing import Callable, TYPE_CHECKING

from pixie.font import load_font, load_icon_font
from pixie.layout import text_row_height
from pixie.tokens import BG_ELEVATED, STONE_600, TEXT_INVERSE, TEXT_PRIMARY, VOID, TEXT_SIZE, CYAN_500, TEXT_MUTED
from pixie.i18n import N_, tr

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider


_BTN_PAD = 4      # vertical padding inside a YES/NO button
_BTN_MARGIN = 6   # gap between the buttons and the box bottom edge

class Modal:
    """Confirmation overlay drawn on top of the current screen."""

    def __init__(
        self,
        title: str,
        message: str,
        confirm: str = N_("YES"),
        cancel: str = N_("NO"),
        on_result: Callable[[bool], None] = lambda _: None,
        sprite: str | None = None,
    ) -> None:
        self._title = title
        self._message = message
        self._confirm = tr(confirm)
        self._cancel = tr(cancel)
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
            draw.text((title_x, box_y0 + text_row_height(TEXT_SIZE["sm"], pad=_BTN_PAD) // 2),
                      self._sprite, fill=accent, font=icon_font, anchor="lm")
            try:
                sw = int(draw.textlength(self._sprite, font=icon_font))
            except Exception:
                sw = TEXT_SIZE["sm"]
            title_x += sw + 4

        # Row heights from font metrics (ADR-0020) so descenders never touch
        # the separator line.
        title_h = text_row_height(TEXT_SIZE["sm"], pad=_BTN_PAD)
        draw.text((title_x, box_y0 + title_h // 2), self._title, fill=accent, font=font_sm, anchor="lm")
        draw.line([(box_x0, box_y0 + title_h), (box_x1, box_y0 + title_h)], fill=STONE_600, width=1)

        msg_y = box_y0 + title_h + 4
        msg_step = text_row_height(TEXT_SIZE["xs"], pad=0)
        for line in self._message.split("\n"):
            draw.text((box_x0 + 8, msg_y), line, fill=TEXT_PRIMARY, font=font_xs)
            msg_y += msg_step

        # Button height comes from the font metrics (ADR-0020); a hand-tuned
        # 14 px box clipped the 12 px labels at the bottom edge.
        btn_h = text_row_height(TEXT_SIZE["xs"], pad=_BTN_PAD)
        btn_y = box_y1 - _BTN_MARGIN - btn_h
        btn_y1 = btn_y + btn_h - 1
        btn_cy = (btn_y + btn_y1) // 2
        mid_x = (box_x0 + box_x1) // 2

        confirm_fill = accent if self._focus == 0 else None
        confirm_text = TEXT_INVERSE if self._focus == 0 else muted
        cancel_fill  = accent if self._focus == 1 else None
        cancel_text  = TEXT_INVERSE if self._focus == 1 else muted

        cx0, cx1 = box_x0 + 8, mid_x - 4
        draw.rectangle([cx0, btn_y, cx1, btn_y1], fill=confirm_fill, outline=accent, width=1)
        draw.text(((cx0 + cx1) // 2, btn_cy), self._confirm, fill=confirm_text, font=font_xs, anchor="mm")

        nx0, nx1 = mid_x + 4, box_x1 - 8
        draw.rectangle([nx0, btn_y, nx1, btn_y1], fill=cancel_fill, outline=muted, width=1)
        draw.text(((nx0 + nx1) // 2, btn_cy), self._cancel, fill=cancel_text, font=font_xs, anchor="mm")
