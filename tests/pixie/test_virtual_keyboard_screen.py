import os
os.environ["FLINT_MOCK_HAL"] = "1"

from PIL import Image
from pixie.render_target import MockRenderTarget
from pixie.screens.virtual_keyboard_screen import VirtualKeyboardScreen
from pixie.theme_provider import MockThemeProvider


def _make(initial="", on_submit=None):
    return VirtualKeyboardScreen(
        title="Enter text",
        initial=initial,
        on_submit=on_submit or (lambda _: None),
        module_name="Keyboard",
    )


def _render(screen):
    img = Image.new("RGB", (320, 170))
    draw = MockRenderTarget(320, 170)
    screen.render(draw, img, MockThemeProvider())


def test_module_name():
    assert _make().module_name == "Keyboard"


def test_initial_text():
    assert _make(initial="hello").text == "hello"


def test_render_does_not_crash():
    _render(_make())


def test_render_with_text_does_not_crash():
    _render(_make(initial="abc123"))


def test_back_returns_back():
    assert _make().on_key("BACK") == "BACK"


def test_ok_on_letter_appends_char():
    screen = _make()
    # default position: row 0, col 0 = "1"
    screen.on_key("OK")
    assert screen.text == "1"


def test_navigate_down_right_ok():
    screen = _make()
    screen.on_key("DOWN")   # row 1 = qwerty...
    screen.on_key("OK")     # 'q'
    assert screen.text == "q"


def test_shift_uppercases_next_char():
    screen = _make()
    screen.on_key("DOWN")   # row 1 q...
    screen.on_key("TAB")    # enable shift
    assert screen._shift is True
    screen.on_key("OK")     # should type 'Q'
    assert screen.text == "Q"
    assert screen._shift is False


def test_backspace_removes_last_char():
    screen = _make(initial="ab")
    # navigate to ⌫ key (row 4, col 1)
    for _ in range(4):
        screen.on_key("DOWN")
    screen.on_key("RIGHT")  # col 1 = ⌫
    screen.on_key("OK")
    assert screen.text == "a"


def test_submit_calls_on_submit_and_returns_back():
    results = []
    screen = VirtualKeyboardScreen(
        title="T", initial="test", on_submit=results.append, module_name="K"
    )
    # navigate to OK key (row 4, col 2)
    for _ in range(4):
        screen.on_key("DOWN")
    screen.on_key("RIGHT")
    screen.on_key("RIGHT")
    result = screen.on_key("OK")
    assert results == ["test"]
    assert result == "BACK"


def test_space_appends_space():
    screen = _make()
    for _ in range(4):
        screen.on_key("DOWN")
    # col 0 = SPC
    screen.on_key("OK")
    assert screen.text == " "
