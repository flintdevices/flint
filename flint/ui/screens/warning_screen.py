from __future__ import annotations

from typing import Any

from PIL import Image

from flint.display.config import ScaledDraw
from flint.ui.key_hints import HINT_H, render_key_hints
from flint.ui.primitives import HEADER_H, draw_alert, draw_tool_header
from flint.ui.theme import Theme

_DEFAULT_TITLE = "WARNING"
_DEFAULT_MESSAGE = "AUTHORIZED USE ONLY\nUse only on devices you own\nor have explicit permission to test."


class WarningScreen:
    """Full-screen authorization warning gate.

    Blocks the tool until the user acknowledges with OK.
    BACK exits without acknowledging (returns "BACK" to the shell).

    Usage in a tool::

        def init(self, ctx):
            self._warning = WarningScreen()

        def on_key(self, ctx, key):
            result = self._warning.on_key(key)
            if result is not None:
                return result          # "BACK" or None (acknowledged)
            if self._warning.acknowledged:
                # normal key handling
                ...

        def render(self, draw, img, theme=None):
            if not self._warning.acknowledged:
                self._warning.render(draw, img, theme)
                return
            # normal render
    """

    def __init__(
        self,
        title: str = _DEFAULT_TITLE,
        message: str = _DEFAULT_MESSAGE,
    ) -> None:
        self._title = title
        self._message = message
        self.acknowledged: bool = False

    def on_key(self, key: str) -> str | None:
        """Handle key input for the warning gate.

        Returns:
            "BACK" if user pressed BACK (tool should exit),
            None after OK (acknowledged — caller checks self.acknowledged),
            None for unhandled keys.
        """
        if key == "BACK":
            return "BACK"
        if key == "OK":
            self.acknowledged = True
        return None

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Any = None) -> None:
        _t = theme or Theme()

        draw_tool_header(draw, img, self._title)

        content_y = HEADER_H + 4
        content_h = img.height - HEADER_H - 4 - HINT_H
        draw_alert(
            img,
            (0, content_y, img.width, content_y + content_h),
            self._message,
            variant="warning",
        )

        render_key_hints(draw, img, [
            ("OK", "Accept"),
            ("BACK", "Exit"),
        ], text_color=_t.muted)
