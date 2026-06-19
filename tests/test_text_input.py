"""Tests for pixie.widgets.text_input.TextInput."""
from pixie.widgets.text_input import TextInput


def test_ok_with_keyboard_opens_editor():
    inp = TextInput(label="Host", value="")
    result = inp.on_key("OK", has_keyboard=True)
    assert result is True
    assert inp.is_editing()


def test_ok_without_keyboard_returns_push_tuple():
    inp = TextInput(label="Host", value="hello")
    result = inp.on_key("OK", has_keyboard=False)
    assert isinstance(result, tuple)
    assert result[0] == "PUSH"
    assert not inp.is_editing()


def test_push_screen_carries_initial_value():
    inp = TextInput(label="Host", value="initial")
    result = inp.on_key("OK", has_keyboard=False)
    assert result is not None
    assert result[1].text == "initial"


def test_push_screen_submit_updates_value():
    inp = TextInput(label="Host", value="old")
    result = inp.on_key("OK", has_keyboard=False)
    assert result is not None
    result[1]._on_submit("new")
    assert inp.value == "new"


def test_printable_key_without_keyboard_does_not_open_editor():
    inp = TextInput(label="Host", value="")
    inp.on_key("a", has_keyboard=False)
    assert not inp.is_editing()


def test_printable_key_with_keyboard_opens_editor():
    inp = TextInput(label="Host", value="")
    inp.on_key("a", has_keyboard=True)
    assert inp.is_editing()
