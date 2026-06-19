from __future__ import annotations
from typing import Callable, TYPE_CHECKING

from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT, _default_font
from flint.display.theme import BG_ELEVATED, STONE_600, TEXT_INVERSE, VOID

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw
    from flint.ui.theme import Theme


class Modal:
    """Confirmation overlay drawn on top of the current screen.

    Usage in a tool:
        def init(self, ctx):
            self._modal: Modal | None = None

        def on_key(self, ctx, key):
            if self._modal and self._modal.active:
                self._modal.on_key(key)
                return
            if key == "OK":
                self._modal = Modal("Confirm", "Proceed?", on_result=self._on_confirm)

        def render(self, draw, img):
            # ... draw tool content ...
            if self._modal and self._modal.active:
                self._modal.render(draw, img)

        def _on_confirm(self, confirmed: bool) -> None:
            if confirmed:
                self._do_action()
            self._modal = None
    """

    def __init__(
        self,
        title: str,
        message: str,
        confirm: str = "YES",
        cancel: str = "NO",
        on_result: Callable[[bool], None] = lambda _: None,
    ) -> None:
        self._title = title
        self._message = message
        self._confirm = confirm
        self._cancel = cancel
        self._on_result = on_result
        self._focus = 0  # 0 = confirm, 1 = cancel
        self._active = True

    @property
    def active(self) -> bool:
        return self._active

    def on_key(self, key: str) -> None:
        if key in ("LEFT", "RIGHT"):
            self._focus = 1 - self._focus
        elif key == "OK":
            self._active = False
            self._on_result(self._focus == 0)
        elif key == "BACK":
            self._active = False
            self._on_result(False)

    def render(self, draw: "ScaledDraw", img: "Image.Image", theme: "Theme | None" = None) -> None:
        from flint.ui.theme import Theme
        _t = theme or Theme()

        pad_x = 24
        pad_y = 40
        box_x0 = pad_x
        box_y0 = pad_y
        box_x1 = DISPLAY_WIDTH - pad_x
        box_y1 = DISPLAY_HEIGHT - pad_y

        # Dim background
        draw.rectangle([0, 0, DISPLAY_WIDTH, DISPLAY_HEIGHT], fill=VOID)

        # Card
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], fill=BG_ELEVATED)
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], outline=_t.muted, width=1)

        title_font = _default_font(_t.font_size_sm)
        msg_font = _default_font(_t.font_size_xs)
        btn_font = _default_font(_t.font_size_xs)

        # Title
        draw.text((box_x0 + 8, box_y0 + 6), self._title.upper(), fill=_t.accent, font=title_font)
        draw.line(
            [(box_x0, box_y0 + 18), (box_x1, box_y0 + 18)],
            fill=_t.muted, width=1,
        )

        # Message
        draw.text((box_x0 + 8, box_y0 + 22), self._message, fill=_t.fg, font=msg_font)

        # Buttons
        btn_y0 = box_y1 - 22
        btn_h = 14
        mid_x = (box_x0 + box_x1) // 2

        for i, (label, x0, x1) in enumerate([
            (self._confirm, box_x0 + 8, mid_x - 4),
            (self._cancel,  mid_x + 4,  box_x1 - 8),
        ]):
            focused = i == self._focus
            fill = _t.accent if focused else None
            outline = _t.accent if focused else STONE_600
            text_color = TEXT_INVERSE if focused else _t.muted

            draw.rectangle([x0, btn_y0, x1, btn_y0 + btn_h], fill=fill, outline=outline, width=1)

            try:
                tw = draw._draw.textlength(label, font=btn_font)
            except Exception:
                tw = len(label) * 5
            tx = x0 + (x1 - x0 - tw) // 2
            ty = btn_y0 + (btn_h - _t.font_size_xs) // 2
            draw.text((tx, ty), label, fill=text_color, font=btn_font)
