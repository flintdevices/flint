import os
os.environ["FLINT_TARGET"] = "emulator"
os.environ["FLINT_MOCK_HAL"] = "1"

from PIL import Image
from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT


def test_scaled_draw_text_no_crash():
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT), "black")
    draw = ScaledDraw(img)
    draw.text((10, 10), "Hello", fill="white")


def test_scaled_draw_rectangle_no_crash():
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT), "black")
    draw = ScaledDraw(img)
    draw.rectangle([0, 0, 100, 50], fill="blue", outline="white")


def test_display_dimensions():
    assert DISPLAY_WIDTH == 320
    assert DISPLAY_HEIGHT == 170


# --- ScaledDraw scale=2 tests ---

class _SpyDraw:
    """Records raw PIL draw calls for assertion."""
    def __init__(self):
        self.text_xys = []
        self.rect_xys = []
        self.line_xys = []
        self.line_widths = []
        self.ellipse_xys = []
        self.rect_widths = []

    def text(self, xy, text, fill=None, font=None, **kw):
        self.text_xys.append(xy)

    def rectangle(self, xy, fill=None, outline=None, width=1, **kw):
        self.rect_xys.append(xy)
        self.rect_widths.append(width)

    def line(self, xy, fill=None, width=1, **kw):
        self.line_xys.append(xy)
        self.line_widths.append(width)

    def ellipse(self, xy, fill=None, outline=None, width=1, **kw):
        self.ellipse_xys.append(xy)

    def textlength(self, text, font=None, **kw):
        return 0.0


def _make_spy_draw(scale: int) -> tuple["ScaledDraw", "_SpyDraw"]:
    """Return a ScaledDraw backed by a spy instead of a real PIL draw."""
    img = Image.new("RGB", (DISPLAY_WIDTH * scale, DISPLAY_HEIGHT * scale))
    sd = ScaledDraw(img, scale=scale)
    spy = _SpyDraw()
    sd._draw = spy  # replace PIL draw with spy
    return sd, spy


def test_scaled_draw_scale1_text_coords_unchanged():
    sd, spy = _make_spy_draw(1)
    sd.text((10, 20), "x")
    assert spy.text_xys[0] == (10, 20)


def test_scaled_draw_scale2_text_coords_doubled():
    sd, spy = _make_spy_draw(2)
    sd.text((10, 20), "x")
    assert spy.text_xys[0] == (20, 40)


def test_scaled_draw_scale2_rectangle_flat_tuple_doubled():
    sd, spy = _make_spy_draw(2)
    sd.rectangle((0, 0, 100, 50))
    assert spy.rect_xys[0] == (0, 0, 200, 100)


def test_scaled_draw_scale2_rectangle_list_of_pairs_doubled():
    sd, spy = _make_spy_draw(2)
    sd.rectangle([(5, 5), (50, 30)])
    assert spy.rect_xys[0] == [(10, 10), (100, 60)]


def test_scaled_draw_scale2_line_flat_doubled():
    sd, spy = _make_spy_draw(2)
    sd.line((0, 0, 10, 20), width=1)
    assert spy.line_xys[0] == (0, 0, 20, 40)


def test_scaled_draw_scale2_line_width_scaled():
    sd, spy = _make_spy_draw(2)
    sd.line((0, 0, 10, 10), width=2)
    assert spy.line_widths[0] == 4


def test_scaled_draw_scale2_ellipse_doubled():
    sd, spy = _make_spy_draw(2)
    sd.ellipse([(5, 5), (15, 15)])
    assert spy.ellipse_xys[0] == [(10, 10), (30, 30)]


def test_scaled_draw_scale2_rectangle_outline_width_scaled():
    sd, spy = _make_spy_draw(2)
    sd.rectangle((0, 0, 10, 10), width=1)
    assert spy.rect_widths[0] == 2


def test_scaled_draw_default_scale_is_1():
    """Existing call signature ScaledDraw(img) must stay backward-compatible."""
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    sd = ScaledDraw(img)
    spy = _SpyDraw()
    sd._draw = spy
    sd.text((7, 8), "z")
    assert spy.text_xys[0] == (7, 8)
