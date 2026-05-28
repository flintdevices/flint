import os
os.environ.setdefault("FLINT_MOCK_HAL", "1")

from flint.ui.theme import Theme

def test_default_theme_has_expected_fields():
    t = Theme()
    assert t.bg == (0, 0, 0)
    assert t.fg == (220, 220, 220)
    assert t.accent == (255, 255, 100)
    assert t.muted == (120, 120, 120)
    assert t.status_bg == (20, 20, 20)
    assert t.font_size_sm == 10
    assert t.font_size_md == 12
    assert t.font_size_lg == 16
    assert t.status_bar_h == 14
    assert t.module_label_h == 18
    assert t.padding_x == 8
    assert t.padding_y == 4
    assert t.carousel_arrow_w == 12

def test_theme_can_be_overridden():
    t = Theme(bg=(10, 10, 10), font_size_md=14)
    assert t.bg == (10, 10, 10)
    assert t.font_size_md == 14
    assert t.fg == (220, 220, 220)  # unchanged

def test_theme_from_dict():
    d = {"bg": (5, 5, 5), "accent": (0, 255, 0)}
    t = Theme(**d)
    assert t.bg == (5, 5, 5)
    assert t.accent == (0, 255, 0)
    assert t.fg == (220, 220, 220)  # unchanged default


from PIL import Image
from flint.display.config import ScaledDraw
from flint.ui.status_bar import StatusBar
from flint.ui.screen import Screen

def test_screen_protocol_is_satisfied_by_compatible_class():
    class MyScreen:
        module_name = "test"
        def render(self, draw, img, theme): pass
        def on_key(self, key): pass

    assert isinstance(MyScreen(), Screen)

def test_screen_protocol_not_satisfied_without_module_name():
    class Bad:
        def render(self, draw, img, theme): pass
        def on_key(self, key): pass

    assert not isinstance(Bad(), Screen)


def test_status_bar_renders_without_error():
    bar = StatusBar()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    theme = Theme()
    bar.render(draw, img, theme, time_str="12:00", battery=None, module_name="Home")

def test_status_bar_renders_with_battery():
    bar = StatusBar()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    theme = Theme()
    bar.render(draw, img, theme, time_str="23:59", battery=75, module_name="WiFi")