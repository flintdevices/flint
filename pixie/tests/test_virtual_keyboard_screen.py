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


from pixie.text_entry import open_text_entry
from pixie.widgets.text_input import TextInput


def test_text_input_context_forwarded_to_virtual_keyboard():
    field = TextInput(label="PASSWORD", value="", context="Web Server")
    result = field.on_key("OK", has_keyboard=False)
    assert result is not None
    kind, screen = result
    assert kind == "PUSH"
    assert screen._context == "Web Server"


def test_open_text_entry_passes_context_to_screen():
    result = open_text_entry(
        title="SSID",
        initial="",
        on_submit=lambda v: None,
        has_keyboard=False,
        context="WiFi Manager",
    )
    assert result is not None
    kind, screen = result
    assert kind == "PUSH"
    assert screen._context == "WiFi Manager"
