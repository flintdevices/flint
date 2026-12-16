from __future__ import annotations
from typing import Any, Protocol
from PIL import Image, ImageDraw

from pixie.font import render_text_with_fallback, resolve_fallback

__all__ = ["RenderTarget", "MockRenderTarget", "ClippedDraw"]


class RenderTarget(Protocol):
    def text(self, xy: Any, text: str, fill: Any = None, font: Any = None, **kw: Any) -> None: ...
    def rectangle(self, xy: Any, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None: ...
    def line(self, xy: Any, fill: Any = None, width: int = 1, **kw: Any) -> None: ...
    def ellipse(self, xy: Any, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None: ...
    def pieslice(self, xy: Any, start: float, end: float, fill: Any = None, outline: Any = None, **kw: Any) -> None: ...
    def rounded_rectangle(self, xy: Any, radius: int = 0, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None: ...
    def textlength(self, text: str, font: Any = None, **kw: Any) -> float: ...


class MockRenderTarget:
    def __init__(self, width: int = 320, height: int = 170) -> None:
        self.image = Image.new("RGB", (width, height))
        self._draw = ImageDraw.Draw(self.image)

    def text(self, xy: Any, text: str, fill: Any = None, font: Any = None, **kw: Any) -> None:
        render_text_with_fallback(
            self._draw, xy, text, fill=fill, font=font, fallback_font=resolve_fallback(font), **kw
        )

    def rectangle(self, xy: Any, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None:
        self._draw.rectangle(xy, fill=fill, outline=outline, width=width, **kw)

    def line(self, xy: Any, fill: Any = None, width: int = 1, **kw: Any) -> None:
        self._draw.line(xy, fill=fill, width=width, **kw)

    def ellipse(self, xy: Any, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None:
        self._draw.ellipse(xy, fill=fill, outline=outline, width=width, **kw)

    def pieslice(self, xy: Any, start: float, end: float, fill: Any = None, outline: Any = None, **kw: Any) -> None:
        self._draw.pieslice(xy, start=start, end=end, fill=fill, outline=outline, **kw)

    def rounded_rectangle(self, xy: Any, radius: int = 0, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None:
        self._draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width, **kw)

    def textlength(self, text: str, font: Any = None, **kw: Any) -> float:
        return self._draw.textlength(text, font=font, **kw)


class ClippedDraw:
    """RenderTarget wrapper that offsets all coordinates by (ox, oy).

    Painters receive local (0, 0)-based coordinates; ClippedDraw translates
    them to the absolute screen position owned by the Canvas.
    """

    def __init__(self, target: "RenderTarget", ox: int, oy: int) -> None:
        self._t = target
        self._ox = ox
        self._oy = oy

    def _shift(self, xy: Any) -> Any:
        ox, oy = self._ox, self._oy
        if isinstance(xy, (list, tuple)) and xy:
            first = xy[0]
            if isinstance(first, (int, float)):
                # flat sequence: (x, y) or (x0, y0, x1, y1) or more
                coords = list(xy)
                for i in range(0, len(coords) - 1, 2):
                    coords[i] += ox
                    coords[i + 1] += oy
                return type(xy)(coords)
            # sequence of (x, y) pairs
            return [(x + ox, y + oy) for x, y in xy]
        return xy

    def text(self, xy: Any, text: str, fill: Any = None, font: Any = None, **kw: Any) -> None:
        self._t.text(self._shift(xy), text, fill=fill, font=font, **kw)

    def rectangle(self, xy: Any, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None:
        self._t.rectangle(self._shift(xy), fill=fill, outline=outline, width=width, **kw)

    def line(self, xy: Any, fill: Any = None, width: int = 1, **kw: Any) -> None:
        self._t.line(self._shift(xy), fill=fill, width=width, **kw)

    def ellipse(self, xy: Any, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None:
        self._t.ellipse(self._shift(xy), fill=fill, outline=outline, width=width, **kw)

    def pieslice(self, xy: Any, start: float, end: float, fill: Any = None, outline: Any = None, **kw: Any) -> None:
        self._t.pieslice(self._shift(xy), start=start, end=end, fill=fill, outline=outline, **kw)

    def rounded_rectangle(self, xy: Any, radius: int = 0, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None:
        self._t.rounded_rectangle(self._shift(xy), radius=radius, fill=fill, outline=outline, width=width, **kw)

    def textlength(self, text: str, font: Any = None, **kw: Any) -> float:
        return self._t.textlength(text, font=font, **kw)
