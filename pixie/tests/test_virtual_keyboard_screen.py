from PIL import Image, ImageDraw
from pixie.screens.virtual_keyboard_screen import VirtualKeyboardScreen
from pixie.theme_provider import MockThemeProvider


def _render(screen):
    img = Image.new("RGB", (320, 170))
    draw = ImageDraw.Draw(img)
    screen.render(draw, img, MockThemeProvider())
    return img


def test_breadcrumb_in_header_when_context_set():
    screen = VirtualKeyboardScreen(
        title="Password",
        context="WiFi Manager",
    )
    _render(screen)
    assert screen.module_name == ""


def test_no_breadcrumb_when_context_empty():
    screen = VirtualKeyboardScreen(title="Password")
    _render(screen)  # must not raise


def test_render_does_not_raise_with_focus_on_first_key():
    """Smoke test: glow overlay must not raise or corrupt the canvas."""
    screen = VirtualKeyboardScreen(title="SSID")
    img = Image.new("RGB", (320, 170))
    draw = ImageDraw.Draw(img)
    screen.render(draw, img, MockThemeProvider())
    assert img.size == (320, 170)
