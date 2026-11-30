import os
os.environ["FLINT_MOCK_HAL"] = "1"

from PIL import Image
from flint.display.config import ScaledDraw
from pixie.screens.form_screen_base import FormScreenBase, FormRow

ROWS = [
    FormRow(key="host",  label="Host",  type="string", default="8.8.8.8"),
    FormRow(key="count", label="Count", type="int",    default=4, min=1, max=99),
    FormRow(key="proto", label="Proto", type="enum",   default="tcp", choices=["tcp", "udp", "icmp"]),
    FormRow(key="ipv6",  label="IPv6",  type="bool",   default=False),
    FormRow(key="info",  label="Info",  type="readonly", default="n/a"),
]


def _screen(**kw):
    return FormScreenBase("Test", ROWS, **kw)


# --- values ------------------------------------------------------------------

def test_values_returns_defaults():
    s = _screen()
    assert s.values["host"] == "8.8.8.8"
    assert s.values["count"] == 4
    assert s.values["proto"] == "tcp"
    assert s.values["ipv6"] is False


def test_set_value_updates_dict():
    s = _screen()
    s.set_value("host", "1.1.1.1")
    assert s.values["host"] == "1.1.1.1"


# --- navigation --------------------------------------------------------------

def test_initial_index_is_zero():
    assert _screen().selected_index == 0


def test_down_increments():
    s = _screen()
    s.on_key("DOWN")
    assert s.selected_index == 1


def test_up_clamps_at_zero():
    s = _screen()
    s.on_key("UP")
    assert s.selected_index == 0


def test_down_reaches_button():
    s = _screen(has_keyboard=False)   # on-screen button only without a keyboard
    for _ in range(len(ROWS)):
        s.on_key("DOWN")
    assert s.at_button


def test_down_does_not_pass_button():
    s = _screen(has_keyboard=False)   # on-screen button only without a keyboard
    for _ in range(len(ROWS) + 10):
        s.on_key("DOWN")
    assert s.at_button


def test_up_from_button_reaches_last_row():
    s = _screen(has_keyboard=False)   # on-screen button only without a keyboard
    for _ in range(len(ROWS)):
        s.on_key("DOWN")
    s.on_key("UP")
    assert not s.at_button
    assert s.selected_index == len(ROWS) - 1


def test_tab_jumps_to_button():
    s = _screen(has_keyboard=False)   # on-screen button only without a keyboard
    s.on_key("TAB")
    assert s.at_button


def test_tab_from_button_jumps_to_first():
    s = _screen(has_keyboard=False)   # on-screen button only without a keyboard
    for _ in range(len(ROWS)):
        s.on_key("DOWN")
    s.on_key("TAB")
    assert s.selected_index == 0


# --- button_label=None -------------------------------------------------------

def test_no_button_down_clamps_at_last_row():
    s = FormScreenBase("T", ROWS, button_label=None)
    for _ in range(len(ROWS) + 5):
        s.on_key("DOWN")
    assert s.selected_index == len(ROWS) - 1
    assert not s.at_button


# --- on_key signals ----------------------------------------------------------

def test_submit_returned_on_ok_at_button():
    s = _screen(has_keyboard=False)   # on-screen button only without a keyboard
    for _ in range(len(ROWS)):
        s.on_key("DOWN")
    assert s.on_key("OK") == "SUBMIT"


def test_back_returned_on_back_key():
    assert _screen().on_key("BACK") == "BACK"


def test_ok_on_row_does_not_submit():
    s = _screen()
    # index 0 is a string row — OK opens editor, not submit
    result = s.on_key("OK")
    assert result != "SUBMIT"


# --- int row -----------------------------------------------------------------

def test_int_right_increments():
    s = _screen()
    s.on_key("DOWN")  # count row (index 1)
    s.on_key("RIGHT")
    assert s.values["count"] == 5


def test_int_left_decrements():
    s = _screen()
    s.on_key("DOWN")
    s.on_key("LEFT")
    assert s.values["count"] == 3


def test_int_clamps_min():
    s = _screen()
    s.on_key("DOWN")
    for _ in range(20):
        s.on_key("LEFT")
    assert s.values["count"] == 1


def test_int_clamps_max():
    s = _screen()
    s.on_key("DOWN")
    for _ in range(200):
        s.on_key("RIGHT")
    assert s.values["count"] == 99


# --- enum row ----------------------------------------------------------------

def test_enum_right_cycles():
    s = _screen()
    s.on_key("DOWN")  # count
    s.on_key("DOWN")  # proto
    s.on_key("RIGHT")
    assert s.values["proto"] == "udp"


def test_enum_wraps():
    s = _screen()
    s.on_key("DOWN")
    s.on_key("DOWN")
    s.on_key("LEFT")  # wrap from tcp → icmp
    assert s.values["proto"] == "icmp"


# --- bool row ----------------------------------------------------------------

def test_bool_right_toggles():
    s = _screen()
    for _ in range(3):
        s.on_key("DOWN")  # ipv6 row (index 3)
    s.on_key("RIGHT")
    assert s.values["ipv6"] is True
    s.on_key("RIGHT")
    assert s.values["ipv6"] is False


# --- readonly row ------------------------------------------------------------

def test_readonly_left_right_does_nothing():
    s = _screen()
    for _ in range(4):
        s.on_key("DOWN")  # info row (index 4)
    original = s.values["info"]
    s.on_key("LEFT")
    s.on_key("RIGHT")
    assert s.values["info"] == original


# --- at_row ------------------------------------------------------------------

def test_at_row_true_when_focused():
    s = _screen()
    assert s.at_row("host")


def test_at_row_false_when_not_focused():
    s = _screen()
    assert not s.at_row("count")


def test_at_row_false_when_at_button():
    s = _screen()
    for _ in range(len(ROWS)):
        s.on_key("DOWN")
    assert not s.at_row("host")


# --- _set_rows ---------------------------------------------------------------

def test_set_rows_resets_state():
    s = _screen()
    s.on_key("DOWN")
    s.on_key("DOWN")
    new_rows = [FormRow("x", "X", "int", 7)]
    s._set_rows(new_rows)
    assert s.selected_index == 0
    assert s.values == {"x": 7}


# --- render ------------------------------------------------------------------

def test_render_does_not_crash():
    s = _screen()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    s.render(draw, img)


def test_render_no_button_does_not_crash():
    s = FormScreenBase("T", ROWS, button_label=None)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    s.render(draw, img)


# --- range type ---

def test_range_row_left_right_adjusts_value_by_step():
    rows = [FormRow(key="vol", label="Vol", type="range", default=50, min=0, max=100, step=5)]
    s = FormScreenBase("T", rows)
    s.on_key("RIGHT")
    assert s.values["vol"] == 55
    s.on_key("LEFT")
    assert s.values["vol"] == 50


def test_range_row_clamps_at_min_max():
    rows = [FormRow(key="v", label="V", type="range", default=0, min=0, max=10, step=5)]
    s = FormScreenBase("T", rows)
    s.on_key("LEFT")
    assert s.values["v"] == 0
    s.on_key("RIGHT")
    s.on_key("RIGHT")
    s.on_key("RIGHT")
    assert s.values["v"] == 10


def test_range_row_render_does_not_crash():
    rows = [FormRow(key="vol", label="Vol", type="range", default=60, min=0, max=100, step=10)]
    s = FormScreenBase("T", rows)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    s.render(draw, img)


# --- loading state ---

def test_loading_row_render_does_not_crash():
    rows = [FormRow(key="status", label="Status", type="loading", default="Scanning...")]
    s = FormScreenBase("T", rows, button_label=None)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    s.render(draw, img)


def test_loading_row_ignores_left_right():
    rows = [FormRow(key="status", label="Status", type="loading", default="Scanning...")]
    s = FormScreenBase("T", rows, button_label=None)
    s.on_key("LEFT")
    s.on_key("RIGHT")
    assert s.values["status"] == "Scanning..."


# --- virtual keyboard (has_keyboard=False) ------------------------------------

def test_ok_on_string_row_with_keyboard_opens_editor():
    s = FormScreenBase("T", ROWS, has_keyboard=True)
    result = s.on_key("OK")
    assert result is None
    assert s.is_text_editing()


def test_ok_on_string_row_without_keyboard_returns_push():
    s = FormScreenBase("T", ROWS, has_keyboard=False)
    result = s.on_key("OK")
    assert isinstance(result, tuple)
    assert result[0] == "PUSH"
    assert not s.is_text_editing()


def test_push_screen_submit_updates_value():
    s = FormScreenBase("T", ROWS, has_keyboard=False)
    result = s.on_key("OK")
    assert result is not None
    vks = result[1]
    # Simulate VirtualKeyboardScreen submitting a value
    vks._on_submit("newvalue")
    assert s.values["host"] == "newvalue"


def test_has_keyboard_defaults_to_true():
    s = FormScreenBase("T", ROWS)
    s.on_key("OK")
    assert s.is_text_editing()


# --- ADR-0022: the form's submit action sits on key 4 ------------------------

def test_key1_submits_from_any_row():
    """Slot 1 (key 4) runs the form from any field — no need to reach the button."""
    s = _screen()
    assert s.on_key("KEY1") == "SUBMIT"
    s.on_key("DOWN")
    assert s.on_key("KEY1") == "SUBMIT"


def test_key1_does_nothing_without_a_button():
    s = _screen(button_label=None)
    assert s.on_key("KEY1") is None


def test_key1_goes_to_the_open_editor():
    """While a text field is being edited, digits are typed, not slots."""
    from pixie.widgets.string_editor import StringEditor
    s = _screen()
    s._editor = StringEditor("abc")
    assert s.on_key("KEY1") != "SUBMIT"


def test_action_labels_title_case_the_button():
    assert _screen()._action_labels() == ["Run"]
    assert _screen(button_label="SAVE")._action_labels() == ["Save"]
    assert _screen(button_label=None)._action_labels() is None


def test_render_draws_the_action_bar_when_there_is_a_button():
    from unittest.mock import patch
    s = _screen()
    img = Image.new("RGB", (320, 170))
    with patch("pixie.screens.form_screen_base.render_action_bar") as bar, \
         patch("pixie.screens.form_screen_base.render_key_hints") as hints:
        s.render(ScaledDraw(img), img)
    bar.assert_called_once()
    assert bar.call_args.args[2] == ["Run"]
    hints.assert_not_called()


def test_with_keyboard_there_is_no_on_screen_button():
    """ADR-0022: Run lives on key 4, so the RUN row would only repeat it."""
    s = _screen()
    for _ in range(len(ROWS) + 3):
        s.on_key("DOWN")
    assert not s.at_button
    assert s.selected_index == len(ROWS) - 1


def test_with_keyboard_tab_moves_to_the_next_field():
    s = _screen()
    s.on_key("TAB")
    assert s.selected_index == 1


def test_without_keyboard_footer_is_text_with_ok_run():
    s = _screen(has_keyboard=False)
    assert s._action_labels() is None
    assert ("OK", "Run") in s._key_hints()
