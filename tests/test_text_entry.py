"""Tests for pixie.text_entry.open_text_entry helper."""
from pixie.text_entry import open_text_entry
from pixie.screens.virtual_keyboard_screen import VirtualKeyboardScreen


def test_returns_none_when_has_keyboard():
    result = open_text_entry("Label", "initial", lambda v: None, has_keyboard=True)
    assert result is None


def test_returns_push_tuple_when_no_keyboard():
    result = open_text_entry("Label", "initial", lambda v: None, has_keyboard=False)
    assert isinstance(result, tuple)
    assert result[0] == "PUSH"
    assert isinstance(result[1], VirtualKeyboardScreen)


def test_push_screen_has_correct_initial_value():
    result = open_text_entry("Label", "hello", lambda v: None, has_keyboard=False)
    assert result is not None
    screen = result[1]
    assert screen.text == "hello"


def test_on_submit_callback_is_wired():
    received = []
    result = open_text_entry("Label", "", lambda v: received.append(v), has_keyboard=False)
    assert result is not None
    screen = result[1]
    # Simulate typing "a" and confirming
    screen.on_key("DOWN")  # navigate to bottom row
    screen.on_key("DOWN")
    screen.on_key("DOWN")
    screen.on_key("DOWN")
    # Navigate right to OK
    for _ in range(10):
        screen.on_key("RIGHT")
    screen.on_key("OK")
    # on_submit should have been called
    assert len(received) == 1
