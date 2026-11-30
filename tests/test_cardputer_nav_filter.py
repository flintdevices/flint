"""Tests for CardputerNavFilter — hardware-specific input layer."""
from flint.input.cardputer_nav_filter import CardputerNavFilter


class _FakeInput:
    def __init__(self, keys):
        self._keys = list(keys)

    def get_key(self):
        return self._keys.pop(0) if self._keys else None


def _make_filter(keys, editing: bool = False):
    return CardputerNavFilter(_FakeInput(keys), lambda: editing)


def test_nav_keys_remapped_when_not_editing():
    f = _make_filter(["f", "x", "z", "c"])
    assert f.get_key() == "UP"
    assert f.get_key() == "DOWN"
    assert f.get_key() == "LEFT"
    assert f.get_key() == "RIGHT"


def test_nav_keys_pass_through_when_editing():
    f = _make_filter(["f", "x", "z", "c"], editing=True)
    assert f.get_key() == "f"
    assert f.get_key() == "x"
    assert f.get_key() == "z"
    assert f.get_key() == "c"


def test_non_nav_keys_always_pass_through():
    f = _make_filter(["a", "OK", "BACK", "1"])
    assert f.get_key() == "a"
    assert f.get_key() == "OK"
    assert f.get_key() == "BACK"
    assert f.get_key() == "1"


def test_returns_none_when_source_empty():
    f = _make_filter([])
    assert f.get_key() is None


def test_editing_callback_checked_per_key():
    """Each key press re-evaluates the editing state."""
    state = {"editing": False}
    source = _FakeInput(["f", "f"])
    f = CardputerNavFilter(source, lambda: state["editing"])

    assert f.get_key() == "UP"     # not editing → remapped

    state["editing"] = True
    assert f.get_key() == "f"      # now editing → literal char


# --- ADR-0022: number-row action slots and the help key ---------------------

def test_number_row_4_to_8_maps_to_action_slots_when_not_editing():
    f = _make_filter(["4", "5", "6", "7", "8"])
    assert [f.get_key() for _ in range(5)] == ["KEY1", "KEY2", "KEY3", "KEY4", "KEY5"]


def test_number_row_passes_through_when_editing():
    f = _make_filter(["4", "8"], editing=True)
    assert f.get_key() == "4"
    assert f.get_key() == "8"


def test_digits_outside_4_to_8_are_not_slots():
    f = _make_filter(["1", "2", "3", "9", "0"])
    assert [f.get_key() for _ in range(5)] == ["1", "2", "3", "9", "0"]


def test_h_maps_to_help_when_not_editing():
    f = _make_filter(["h"])
    assert f.get_key() == "HELP"


def test_h_passes_through_when_editing():
    f = _make_filter(["h"], editing=True)
    assert f.get_key() == "h"
