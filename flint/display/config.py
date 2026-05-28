from PIL import ImageDraw, ImageFont, Image

DISPLAY_WIDTH  = 320
DISPLAY_HEIGHT = 170


def _default_font(size: int = 12):
    try:
        return ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size
        )
    except Exception:
        return ImageFont.load_default()


class ScaledDraw:
    """Drop-in PIL ImageDraw wrapper. Coordinates are always in 320×170 space."""

    def __init__(self, image: Image.Image):
        self._draw = ImageDraw.Draw(image)
        self._img  = image

    def text(self, xy, text, fill=None, font=None, **kw):
        if font is None:
            font = _default_font()
        self._draw.text(xy, text, fill=fill, font=font, **kw)

    def rectangle(self, xy, fill=None, outline=None, width=1, **kw):
        self._draw.rectangle(xy, fill=fill, outline=outline, width=width, **kw)

    def line(self, xy, fill=None, width=1, **kw):
        self._draw.line(xy, fill=fill, width=width, **kw)

    def ellipse(self, xy, fill=None, outline=None, width=1, **kw):
        self._draw.ellipse(xy, fill=fill, outline=outline, width=width, **kw)

    def __getattr__(self, name):
        return getattr(self._draw, name)
