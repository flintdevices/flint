from PIL import ImageDraw, Image, ImageFont
from flint.display.theme import _load_font_px
from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
from pixie.font import BASIC_LAYOUT, render_text_with_fallback, resolve_fallback

__all__ = ["DISPLAY_WIDTH", "DISPLAY_HEIGHT", "ScaledDraw"]


def _default_font(size: int = 12):
    return _load_font_px(size)


def _scale_xy(xy, s: int):
    """Multiply all coordinates in xy by s."""
    if not isinstance(xy, (list, tuple)) or not xy:
        return xy
    first = xy[0]
    if isinstance(first, (int, float)):
        coords = list(xy)
        for i in range(0, len(coords) - 1, 2):
            coords[i] = int(coords[i] * s)
            coords[i + 1] = int(coords[i + 1] * s)
        return type(xy)(coords)
    return [(int(x * s), int(y * s)) for x, y in xy]


class ScaledDraw:
    """PIL ImageDraw wrapper that scales all coordinates and fonts by *scale*.

    Logical coordinates are always in 320×170 space. When scale > 1 (emulator
    HiDPI mode), every draw call is multiplied so the render fills the larger
    physical canvas without NEAREST-resampling artefacts.
    """

    def __init__(self, image: Image.Image, scale: int = 1):
        self._draw = ImageDraw.Draw(image)
        self._img = image
        self._scale = scale
        self._font_cache: dict = {}

    def _s(self, xy):
        if self._scale == 1:
            return xy
        return _scale_xy(xy, self._scale)

    def _scale_font(self, font):
        if self._scale == 1 or font is None:
            return font
        if hasattr(font, 'path') and hasattr(font, 'size'):
            key = (font.path, font.size)
            if key not in self._font_cache:
                try:
                    # BASIC layout: no raqm ligature substitution (same reason
                    # as pixie.font) — this reload must not re-introduce it.
                    self._font_cache[key] = ImageFont.truetype(
                        font.path, int(font.size * self._scale), layout_engine=BASIC_LAYOUT
                    )
                except Exception:
                    self._font_cache[key] = font
            return self._font_cache[key]
        return font

    def text(self, xy, text, fill=None, font=None, **kw):
        if font is None:
            font = _default_font()
        # Resolve the fallback at the font's own (unscaled) size, then scale
        # it the same way as the primary font, so both land at the same
        # physical pixel size on a HiDPI emulator canvas.
        fallback = resolve_fallback(font)
        render_text_with_fallback(
            self._draw,
            self._s(xy),
            text,
            fill=fill,
            font=self._scale_font(font),
            fallback_font=self._scale_font(fallback) if fallback is not None else None,
            **kw,
        )

    def rectangle(self, xy, fill=None, outline=None, width=1, **kw):
        self._draw.rectangle(
            self._s(xy), fill=fill, outline=outline,
            width=max(1, int(width * self._scale)), **kw
        )

    def line(self, xy, fill=None, width=1, **kw):
        self._draw.line(
            self._s(xy), fill=fill,
            width=max(1, int(width * self._scale)), **kw
        )

    def ellipse(self, xy, fill=None, outline=None, width=1, **kw):
        self._draw.ellipse(
            self._s(xy), fill=fill, outline=outline,
            width=max(1, int(width * self._scale)), **kw
        )

    def arc(self, xy, start, end, fill=None, width=1, **kw):
        self._draw.arc(
            self._s(xy), start, end, fill=fill,
            width=max(1, int(width * self._scale)), **kw
        )

    def pieslice(self, xy, start, end, fill=None, outline=None, width=1, **kw):
        self._draw.pieslice(
            self._s(xy), start=start, end=end, fill=fill, outline=outline,
            width=max(1, int(width * self._scale)), **kw
        )

    def rounded_rectangle(self, xy, radius=0, fill=None, outline=None, width=1, **kw):
        self._draw.rounded_rectangle(
            self._s(xy),
            radius=max(1, int(radius * self._scale)) if radius else 0,
            fill=fill,
            outline=outline,
            width=max(1, int(width * self._scale)),
            **kw,
        )

    def polygon(self, xy, fill=None, outline=None, **kw):
        self._draw.polygon(self._s(xy), fill=fill, outline=outline, **kw)

    def __getattr__(self, name):
        return getattr(self._draw, name)
