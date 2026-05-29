from flint.ui.screens.param_screen import ParamScreen, ParamDef

PARAMS = [
    ParamDef(key="host",    label="Host",    type="string", default="8.8.8.8", required=True),
    ParamDef(key="count",   label="Count",   type="int",    default=4,  min=1, max=99),
    ParamDef(key="timeout", label="Timeout", type="int",    default=2,  min=1, max=30),
]


def test_initial_index_is_zero():
    screen = ParamScreen("Ping", PARAMS)
    assert screen.selected_index == 0


def test_down_moves_to_next_field():
    screen = ParamScreen("Ping", PARAMS)
    screen.on_key("DOWN")
    assert screen.selected_index == 1


def test_down_past_last_field_reaches_run_button():
    screen = ParamScreen("Ping", PARAMS)
    for _ in range(len(PARAMS)):
        screen.on_key("DOWN")
    assert screen.at_run_button


def test_up_from_run_button_goes_to_last_field():
    screen = ParamScreen("Ping", PARAMS)
    for _ in range(len(PARAMS)):
        screen.on_key("DOWN")
    screen.on_key("UP")
    assert not screen.at_run_button
    assert screen.selected_index == len(PARAMS) - 1


def test_down_does_not_go_past_run_button():
    screen = ParamScreen("Ping", PARAMS)
    for _ in range(len(PARAMS) + 5):
        screen.on_key("DOWN")
    assert screen.at_run_button


def test_up_does_not_go_above_zero():
    screen = ParamScreen("Ping", PARAMS)
    screen.on_key("UP")
    assert screen.selected_index == 0


def test_int_right_increments():
    screen = ParamScreen("Ping", PARAMS)
    screen.on_key("DOWN")  # select "Count" (index 1)
    screen.on_key("RIGHT")
    assert screen.values["count"] == 5


def test_int_left_decrements():
    screen = ParamScreen("Ping", PARAMS)
    screen.on_key("DOWN")
    screen.on_key("LEFT")
    assert screen.values["count"] == 3


def test_int_respects_min():
    screen = ParamScreen("Ping", PARAMS)
    screen.on_key("DOWN")
    for _ in range(20):
        screen.on_key("LEFT")
    assert screen.values["count"] == 1


def test_int_respects_max():
    screen = ParamScreen("Ping", PARAMS)
    screen.on_key("DOWN")
    for _ in range(200):
        screen.on_key("RIGHT")
    assert screen.values["count"] == 99


def test_ok_on_run_button_returns_run_signal():
    screen = ParamScreen("Ping", PARAMS)
    for _ in range(len(PARAMS)):
        screen.on_key("DOWN")
    result = screen.on_key("OK")
    assert result == "RUN"


def test_ok_on_run_button_returns_argv():
    screen = ParamScreen("Ping", PARAMS, args_order=["-c", "count", "host"], binary="ping")
    for _ in range(len(PARAMS)):
        screen.on_key("DOWN")
    screen.on_key("OK")
    assert screen.build_argv() == ["ping", "-c", "4", "8.8.8.8"]


def test_build_argv_uses_current_values():
    screen = ParamScreen("Ping", PARAMS, args_order=["-c", "count", "host"], binary="ping")
    screen.on_key("DOWN")   # select count
    screen.on_key("RIGHT")  # count = 5
    assert screen.build_argv() == ["ping", "-c", "5", "8.8.8.8"]


def test_string_typing_works():
    params = [ParamDef(key="host", label="Host", type="string", default="")]
    screen = ParamScreen("Test", params)
    screen.on_key("OK")  # Edit mode
    screen.on_key("a")
    screen.on_key("b")
    assert screen._editor is not None
    assert screen._editor.value == "ab"


def test_string_backspace():
    params = [ParamDef(key="host", label="Host", type="string", default="abc")]
    screen = ParamScreen("Test", params)
    screen.on_key("OK")
    screen.on_key("BACKSPACE")
    assert screen._editor is not None
    assert screen._editor.value == "ab"
    screen.on_key("BACKSPACE")
    assert screen._editor.value == "a"


def test_string_numeric_keys():
    params = [ParamDef(key="host", label="Host", type="string", default="")]
    screen = ParamScreen("Test", params)
    screen.on_key("OK")
    screen.on_key("1")
    screen.on_key("2")
    screen.on_key("3")
    assert screen._editor is not None
    assert screen._editor.value == "123"


def test_iface_type_cycles_like_enum():
    params = [
        ParamDef(key="iface", label="Interface", type="iface", default="eth0",
                 choices=["eth0", "wlan0", "wlan0mon"])
    ]
    screen = ParamScreen("Test", params)
    screen.values["iface"] = "eth0"

    screen.on_key("RIGHT")
    assert screen.values["iface"] == "wlan0"

    screen.on_key("RIGHT")
    assert screen.values["iface"] == "wlan0mon"

    screen.on_key("RIGHT")
    assert screen.values["iface"] == "eth0"  # wraps around

    screen.on_key("LEFT")
    assert screen.values["iface"] == "wlan0mon"
