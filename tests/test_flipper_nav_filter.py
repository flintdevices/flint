"""Tests for FlipperNavFilter — Flipper One's input layer.

Unlike the Cardputer's keyboard matrix, Flipper One's 4 slot buttons and menu
button are dedicated hardware (has_keyboard=False), so there is no
is_text_editing() gate here: these raw tokens never double as literal
characters.
"""
from flint.input.flipper_nav_filter import FlipperNavFilter


class _FakeInput:
    def __init__(self, keys):
        self._keys = list(keys)

    def get_key(self):
        return self._keys.pop(0) if self._keys else None


def _make_filter(keys):
    return FlipperNavFilter(_FakeInput(keys))


def test_four_buttons_map_to_action_slots():
    f = _make_filter(["BTN1", "BTN2", "BTN3", "BTN4"])
    assert [f.get_key() for _ in range(4)] == ["KEY1", "KEY2", "KEY3", "KEY4"]


def test_menu_button_maps_to_help():
    f = _make_filter(["MENU"])
    assert f.get_key() == "HELP"


def test_dpad_ok_back_pass_through_unchanged():
    f = _make_filter(["UP", "DOWN", "LEFT", "RIGHT", "OK", "BACK"])
    assert [f.get_key() for _ in range(6)] == ["UP", "DOWN", "LEFT", "RIGHT", "OK", "BACK"]


def test_never_emits_tab():
    """Flipper One has no TAB-equivalent physical key."""
    f = _make_filter(["BTN1", "MENU", "UP", "DOWN", "OK", "BACK"])
    seen = [f.get_key() for _ in range(6)]
    assert "TAB" not in seen


def test_returns_none_when_source_empty():
    f = _make_filter([])
    assert f.get_key() is None


def test_unrecognised_raw_token_passes_through():
    f = _make_filter(["BTN5"])
    assert f.get_key() == "BTN5"
