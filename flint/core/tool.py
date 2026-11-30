from __future__ import annotations
from typing import TYPE_CHECKING, Protocol, runtime_checkable
from PIL import Image

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from flint.display.config import ScaledDraw
    from flint.ui.theme import Theme


@runtime_checkable
class FlintTool(Protocol):
    id: str
    name: str
    category: str
    icon: str | None
    # Optional help attributes — accessed via getattr(); not required by protocol
    # help_text: str | None
    # help_painter: Callable[[RenderTarget, Image.Image, Rect], int | None] | None

    def init(self, ctx: FlintContext) -> None:
        """Must return in < 16ms. No blocking I/O."""
        ...

    def deinit(self, ctx: FlintContext) -> None:
        """Idempotent. Release all resources."""
        ...

    def render(self, draw: "ScaledDraw", img: Image.Image, theme: "Theme | None" = None) -> None:
        """Called in the display loop. Draw current tool state."""
        ...

    def on_key(self, ctx: FlintContext, key: str) -> str | tuple | None:
        """Optional. Keys: UP, DOWN, LEFT, RIGHT, OK, TAB, BACK, KEY1..KEY5
        (action slots — the number keys 4–8, ADR-0022). HELP is handled by
        ToolScreen and never reaches the tool."""
        ...


def flint_tool(cls):
    """Marks a class as a registered Flint tool."""
    cls._flint_registered = True
    return cls
