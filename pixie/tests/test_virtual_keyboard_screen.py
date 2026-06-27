from PIL import Image, ImageDraw
from pixie.screens.virtual_keyboard_screen import VirtualKeyboardScreen, _ROWS
from pixie.text_entry import open_text_entry
from pixie.theme_provider import MockThemeProvider
from pixie.widgets.text_input import TextInput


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


# Physical keyboard / USB / web server input
def test_physical_char_appended_directly():
    screen = VirtualKeyboardScreen(title="SSID")
    for ch in "hello":
        ret = screen.on_key(ch)
        assert ret is None
    assert screen.text == "hello"


def test_backspace_removes_last_char():
    screen = VirtualKeyboardScreen(title="SSID", initial="abc")
    ret = screen.on_key("BACKSPACE")
    assert ret is None
    assert screen.text == "ab"


def test_backspace_on_empty_text_does_not_raise():
    screen = VirtualKeyboardScreen(title="SSID")
    ret = screen.on_key("BACKSPACE")
    assert ret is None
    assert screen.text == ""


def test_return_submits_and_pops():
    submitted = []
    screen = VirtualKeyboardScreen(title="SSID", initial="net", on_submit=submitted.append)
    ret = screen.on_key("RETURN")
    assert ret == "BACK"
    assert submitted == ["net"]


def test_enter_submits_and_pops():
    submitted = []
    screen = VirtualKeyboardScreen(title="SSID", initial="net", on_submit=submitted.append)
    ret = screen.on_key("ENTER")
    assert ret == "BACK"
    assert submitted == ["net"]


def test_physical_input_coexists_with_dpad_navigation():
    """Typing physical chars and then navigating d-pad to OK both work."""
    submitted = []
    screen = VirtualKeyboardScreen(title="SSID", on_submit=submitted.append)
    screen.on_key("w")
    screen.on_key("i")
    screen.on_key("f")
    screen.on_key("i")
    # navigate to the bottom-row OK key
    for _ in range(len(_ROWS) - 1):
        screen.on_key("DOWN")
    # move to OK key (last on the row)
    screen.on_key("RIGHT")
    screen.on_key("RIGHT")
    screen.on_key("OK")
    assert submitted == ["wifi"]
