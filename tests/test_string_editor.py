"""Tests for the reusable StringEditor component."""
from flint.ui.widgets.string_editor import StringEditor


def test_initial_value_is_set():
    ed = StringEditor("hello")
    assert ed.value == "hello"


def test_cursor_starts_at_end():
    ed = StringEditor("hello")
    assert ed.cursor == 5


def test_empty_initial_value():
    ed = StringEditor("")
    assert ed.value == ""
    assert ed.cursor == 0


def test_on_key_ok_commits_and_returns_true():
    ed = StringEditor("hi")
    result = ed.on_key("OK")
    assert result is True
    assert ed.value == "hi"


def test_on_key_back_cancels_and_returns_false():
    ed = StringEditor("hi")
    ed.on_key("a")
    result = ed.on_key("BACK")
    assert result is False
    assert ed.value == "hi"  # original preserved


def test_typing_single_char_inserts_at_cursor():
    ed = StringEditor("")
    ed.on_key("a")
    assert ed.value == "a"
    assert ed.cursor == 1


def test_typing_appends_in_order():
    ed = StringEditor("")
    ed.on_key("h")
    ed.on_key("i")
    assert ed.value == "hi"


def test_backspace_removes_char_before_cursor():
    ed = StringEditor("abc")
    ed.on_key("BACKSPACE")
    assert ed.value == "ab"
    assert ed.cursor == 2


def test_backspace_at_start_does_nothing():
    ed = StringEditor("abc")
    # move cursor to start
    ed.on_key("LEFT")
    ed.on_key("LEFT")
    ed.on_key("LEFT")
    ed.on_key("BACKSPACE")
    assert ed.value == "abc"
    assert ed.cursor == 0


def test_left_moves_cursor_back():
    ed = StringEditor("abc")
    ed.on_key("LEFT")
    assert ed.cursor == 2


def test_right_moves_cursor_forward():
    ed = StringEditor("abc")
    ed.on_key("LEFT")
    ed.on_key("LEFT")
    ed.on_key("RIGHT")
    assert ed.cursor == 2


def test_left_does_not_go_below_zero():
    ed = StringEditor("a")
    for _ in range(5):
        ed.on_key("LEFT")
    assert ed.cursor == 0


def test_right_does_not_go_past_end():
    ed = StringEditor("a")
    for _ in range(5):
        ed.on_key("RIGHT")
    assert ed.cursor == 1


def test_up_cycles_char_at_cursor_forward():
    ed = StringEditor("a")
    ed.on_key("LEFT")   # cursor on 'a'
    ed.on_key("UP")
    assert ed.value != "a"
    assert len(ed.value) == 1


def test_down_cycles_char_at_cursor_backward():
    ed = StringEditor("b")
    ed.on_key("LEFT")   # cursor on 'b'
    ed.on_key("DOWN")
    assert ed.value != "b"
    assert len(ed.value) == 1


def test_up_at_end_appends_char():
    ed = StringEditor("")
    assert ed.cursor == 0
    ed.on_key("UP")
    assert len(ed.value) == 1
    assert ed.cursor == 1


def test_display_string_shows_cursor():
    ed = StringEditor("hi")
    ed.on_key("LEFT")  # cursor between 'h' and 'i'
    assert ed.display == "h_i"


def test_display_string_cursor_at_end():
    ed = StringEditor("hi")
    assert ed.display == "hi_"


def test_display_string_empty():
    ed = StringEditor("")
    assert ed.display == "_"


def test_insert_in_middle():
    ed = StringEditor("ac")
    ed.on_key("LEFT")  # cursor before 'c'
    ed.on_key("b")
    assert ed.value == "abc"
    assert ed.cursor == 2


def test_ok_returns_true_and_value_reflects_edits():
    ed = StringEditor("old")
    # clear and type new value
    ed.on_key("BACKSPACE")
    ed.on_key("BACKSPACE")
    ed.on_key("BACKSPACE")
    ed.on_key("n")
    ed.on_key("e")
    ed.on_key("w")
    result = ed.on_key("OK")
    assert result is True
    assert ed.value == "new"


def test_back_after_edits_restores_original():
    ed = StringEditor("original")
    ed.on_key("a")
    ed.on_key("b")
    ed.on_key("BACK")
    assert ed.value == "original"
