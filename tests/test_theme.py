import os
os.environ.setdefault("FLINT_MOCK_HAL", "1")

from PIL import Image
from flint.display.config import ScaledDraw
from flint.ui.theme import Theme
from flint.ui.screen import Screen
from flint.ui.status_bar import StatusBar
from flint.display.theme import BG_PRIMARY, TEXT_PRIMARY, CYAN_500, TEXT_MUTED, STONE_900, load_icon_font


def test_default_theme_has_expected_fields():
    t = Theme()
    assert t.bg == BG_PRIMARY
    assert t.fg == TEXT_PRIMARY
    assert t.accent == CYAN_500
    assert t.muted == TEXT_MUTED
    assert t.status_bg == STONE_900
    # ADR-0020: xs/sm raised to the 12px readability floor (was 9/10).
    assert t.font_size_sm == 12
    assert t.font_size_md == 12
    assert t.font_size_lg == 16
    assert t.status_bar_h == 18
    assert t.module_label_h == 18
    assert t.padding_x == 8
    assert t.padding_y == 4
    assert t.carousel_arrow_w == 12

def test_theme_can_be_overridden():
    t = Theme(bg=(10, 10, 10), font_size_md=14)
    assert t.bg == (10, 10, 10)
    assert t.font_size_md == 14
    assert t.fg == TEXT_PRIMARY  # unchanged

def test_theme_from_dict():
    d = {"bg": (5, 5, 5), "accent": (0, 255, 0)}
    t = Theme(**d)
    assert t.bg == (5, 5, 5)
    assert t.accent == (0, 255, 0)
    assert t.fg == TEXT_PRIMARY  # unchanged default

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


def test_load_icon_font_returns_font_object():
    from PIL import ImageFont
    font = load_icon_font(32)
    assert font is not None
    assert isinstance(font, (ImageFont.ImageFont, ImageFont.FreeTypeFont))


def test_load_icon_font_different_sizes_return_distinct_fonts():
    f1 = load_icon_font(16)
    f2 = load_icon_font(80)
    assert f1 is not f2


def test_load_icon_font_uses_fa_solid_when_present(tmp_path, monkeypatch):
    """load_icon_font picks up fa-solid-900.ttf from assets/fonts/ dir."""
    import os
    import shutil
    import flint.display.theme as theme_mod

    real_ttf = os.path.join(
        os.path.dirname(theme_mod.__file__), "..", "assets", "fonts", "fa-solid-900.ttf"
    )
    real_ttf = os.path.normpath(real_ttf)
    dest = tmp_path / "fa-solid-900.ttf"
    shutil.copy(real_ttf, dest)

    monkeypatch.setattr(theme_mod, "_ICON_TTF_PATH", str(dest))
    from PIL import ImageFont
    font = theme_mod.load_icon_font(32)
    assert isinstance(font, ImageFont.FreeTypeFont)


def test_theme_font_icon_ttf_defaults_to_none():
    t = Theme()
    assert t.font_icon_ttf is None


def test_theme_font_icon_ttf_can_be_set():
    t = Theme(font_icon_ttf="/some/path/font.ttf")
    assert t.font_icon_ttf == "/some/path/font.ttf"


def test_scaled_draw_polygon_scales_coords():
    """polygon() must scale coordinates — check pixel at physical 2× location."""
    img = Image.new("RGB", (60, 60), (0, 0, 0))
    draw = ScaledDraw(img, scale=2)
    draw.polygon([(5, 5), (25, 5), (15, 25)], fill=(255, 255, 255))
    assert img.getpixel((10, 10)) == (255, 255, 255), "polygon not scaled: (10,10) should be white"
    assert img.getpixel((5, 5)) == (0, 0, 0), "polygon not scaled: (5,5) should be black (outside scaled area)"


def test_flipper_tokens_exist():
    from flint.display.theme import (
        FLIPPER_BG, FLIPPER_FG, FLIPPER_ACCENT, FLIPPER_MUTED, FLIPPER_STATUS
    )
    assert FLIPPER_BG == (18, 12, 8)
    assert FLIPPER_FG == (255, 165, 0)
    assert FLIPPER_ACCENT == (255, 200, 50)
    assert FLIPPER_MUTED == (120, 75, 10)
    assert FLIPPER_STATUS == (10, 7, 4)
