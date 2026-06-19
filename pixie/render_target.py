from __future__ import annotations
from typing import Any, Protocol
from PIL import Image, ImageDraw


class RenderTarget(Protocol):
    def text(self, xy: Any, text: str, fill: Any = None, font: Any = None, **kw: Any) -> None: ...
    def rectangle(self, xy: Any, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None: ...
    def line(self, xy: Any, fill: Any = None, width: int = 1, **kw: Any) -> None: ...
    def ellipse(self, xy: Any, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None: ...


class MockRenderTarget:
    def __init__(self, width: int = 320, height: int = 170) -> None:
        self.image = Image.new("RGB", (width, height))
        self._draw = ImageDraw.Draw(self.image)

    def text(self, xy: Any, text: str, fill: Any = None, font: Any = None, **kw: Any) -> None:
        self._draw.text(xy, text, fill=fill, font=font, **kw)

    def rectangle(self, xy: Any, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None:
        self._draw.rectangle(xy, fill=fill, outline=outline, width=width, **kw)

    def line(self, xy: Any, fill: Any = None, width: int = 1, **kw: Any) -> None:
        self._draw.line(xy, fill=fill, width=width, **kw)

    def ellipse(self, xy: Any, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None:
        self._draw.ellipse(xy, fill=fill, outline=outline, width=width, **kw)
