from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw
    from flint.core.context import FlintContext
    from flint.core.tool import FlintTool
    from flint.ui.theme import Theme


class ToolScreen:
    def __init__(self, tool: "FlintTool", ctx: "FlintContext") -> None:
        self._tool = tool
        self._ctx = ctx
        ctx.tool_id = tool.id
        tool.init(ctx)

    @property
    def module_name(self) -> str:
        return self._tool.name

    def render(self, draw: "ScaledDraw", img: "Image.Image", theme: "Theme") -> None:
        self._tool.render(draw, img, theme)

    def on_key(self, key: str) -> str | None:
        on_key = getattr(self._tool, "on_key", None)
        if callable(on_key):
            return on_key(self._ctx, key)
        return None

    def destroy(self) -> None:
        self._tool.deinit(self._ctx)
        self._ctx.tool_id = ""
