from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw
    from flint.core.context import FlintContext
    from flint.core.tool import FlintTool
    from flint.ui.theme import Theme

_log = logging.getLogger(__name__)


def _render_error(
    draw: "ScaledDraw",
    img: "Image.Image",
    tool_name: str,
    exc: Exception,
) -> None:
    from flint.display.theme import BG_PRIMARY, ERROR, TEXT_SECONDARY, TEXT_MUTED, load_font
    w, h = img.size
    draw.rectangle([(0, 0), (w, h)], fill=BG_PRIMARY)
    font_lg = load_font("lg")
    font_sm = load_font("sm")
    draw.text((w // 2, h // 2 - 20), "! Tool Error", fill=ERROR, font=font_lg, anchor="mm")
    draw.text((w // 2, h // 2), tool_name, fill=TEXT_SECONDARY, font=font_sm, anchor="mm")
    msg = str(exc)[:48]
    draw.text((w // 2, h // 2 + 16), msg, fill=TEXT_MUTED, font=font_sm, anchor="mm")


class ToolScreen:
    def __init__(self, tool: "FlintTool", ctx: "FlintContext") -> None:
        self._tool = tool
        self._ctx = ctx
        self._error: Exception | None = None
        ctx.tool_id = tool.id
        try:
            tool.init(ctx)
        except Exception as exc:
            _log.exception("tool %s init raised", tool.id)
            self._error = exc

    @property
    def module_name(self) -> str:
        return self._tool.name

    def render(self, draw: "ScaledDraw", img: "Image.Image", theme: "Theme") -> None:
        if self._error is not None:
            _render_error(draw, img, self._tool.name, self._error)
            return
        try:
            self._tool.render(draw, img, theme)
        except Exception as exc:
            _log.exception("tool %s render raised", self._tool.id)
            self._error = exc
            _render_error(draw, img, self._tool.name, exc)

    def is_text_editing(self) -> bool:
        fn = getattr(self._tool, "is_text_editing", None)
        if callable(fn):
            return bool(fn(self._ctx))
        return False

    def on_key(self, key: str) -> str | None:
        on_key = getattr(self._tool, "on_key", None)
        if callable(on_key):
            try:
                return on_key(self._ctx, key)
            except Exception:
                _log.exception("tool %s on_key raised", self._tool.id)
                return "BACK"
        return None

    def destroy(self) -> None:
        self._tool.deinit(self._ctx)
        self._ctx.tool_id = ""
