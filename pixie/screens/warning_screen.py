from __future__ import annotations
from typing import Any

from PIL import Image

from pixie.key_hints import HINT_H, render_key_hints
from pixie.primitives import HEADER_H, draw_alert, draw_tool_header
from pixie.i18n import tr

_DEFAULT_TITLE = "WARNING"
_DEFAULT_MESSAGE = "AUTHORIZED USE ONLY\nUse only on devices you own\nor have explicit permission to test."


class WarningScreen:
    """Full-screen authorization warning gate."""

    def __init__(
        self,
        title: str = _DEFAULT_TITLE,
        message: str = _DEFAULT_MESSAGE,
    ) -> None:
        self._title = title
        self._message = message
        self.acknowledged: bool = False

    def on_key(self, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        if key == "OK":
            self.acknowledged = True
        return None

    def render(self, draw: Any, img: Image.Image, theme: Any = None) -> None:
        from pixie.theme_provider import MockThemeProvider
        _t = theme if theme is not None else MockThemeProvider()

        draw_tool_header(draw, img, self._title)

        content_y = HEADER_H + 4
        content_h = img.height - HEADER_H - 4 - HINT_H
        draw_alert(
            img,
            (0, content_y, img.width, content_y + content_h),
            self._message,
            draw=draw,
            variant="warning",
        )

        render_key_hints(draw, img, [
            ("OK", tr("Accept")),
            ("ESC", tr("Exit")),
        ], text_color=_t.muted)
