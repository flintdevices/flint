import os
os.environ["FLINT_MOCK_HAL"] = "1"

from PIL import Image
from pixie.render_target import MockRenderTarget
from pixie.status_bar import StatusBar
from pixie.theme_provider import MockThemeProvider


def _render(battery=69, **kwargs):
    img = Image.new("RGB", (320, 170))
    draw = MockRenderTarget(320, 170)
    bar = StatusBar()
    theme = MockThemeProvider()
    bar.render(
        draw, img, theme,
        time_str="13:37",
        battery=battery,
        module_name="TEST",
        **kwargs,
    )


def test_render_without_new_params_does_not_raise():
    _render()


def test_render_with_connectivity_glyphs_does_not_raise():
    _render(connectivity=["", ""])  # FA wifi + signal glyphs


def test_render_with_battery_style_icon_does_not_raise():
    _render(battery_style="icon")


def test_render_with_battery_style_text_does_not_raise():
    _render(battery_style="text")


def test_render_with_none_battery_and_connectivity_does_not_raise():
    _render(battery=None, connectivity=[""])
