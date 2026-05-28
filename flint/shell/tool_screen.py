from PIL import Image
from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.core.context import FlintContext


class ToolScreen:
    def __init__(self, tool, ctx: FlintContext):
        self._tool = tool
        self._ctx = ctx
        ctx.tool_id = tool.id
        tool.init(ctx)

    def on_key(self, key: str) -> None:
        on_key = getattr(self._tool, "on_key", None)
        if callable(on_key):
            on_key(self._ctx, key)

    def render(self, draw: ScaledDraw, img: Image.Image) -> None:
        self._tool.render(draw, img)

    def destroy(self) -> None:
        self._tool.deinit(self._ctx)
        self._ctx.tool_id = ""
