import os
os.environ["FLINT_TARGET"] = "emulator"
os.environ["FLINT_MOCK_HAL"] = "1"

from PIL import Image, ImageDraw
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
