from pixie.screens.param_screen import ParamScreen, ParamDef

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
    screen = ParamScreen("Ping", PARAMS, has_keyboard=False)
    for _ in range(len(PARAMS)):
        screen.on_key("DOWN")
    assert screen.at_run_button


def test_up_from_run_button_goes_to_last_field():
    screen = ParamScreen("Ping", PARAMS, has_keyboard=False)
    for _ in range(len(PARAMS)):
        screen.on_key("DOWN")
    screen.on_key("UP")
    assert not screen.at_run_button
    assert screen.selected_index == len(PARAMS) - 1


def test_down_does_not_go_past_run_button():
    screen = ParamScreen("Ping", PARAMS, has_keyboard=False)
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
    screen = ParamScreen("Ping", PARAMS, has_keyboard=False)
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


# ---------------------------------------------------------------------------
# build_argv — flags-based convention (generated YAMLs)
# Each param carries a `flags` list; args_order contains the flags themselves.
# ---------------------------------------------------------------------------

DIG_PARAMS = [
    ParamDef(key="4",        label="IPv4",    type="bool",   default=False, required=False),
    ParamDef(key="6",        label="IPv6",    type="bool",   default=False, required=False),
    ParamDef(key="address",  label="Address", type="string", default="",    required=False),
    ParamDef(key="port",     label="Port",    type="int",    default=0,     required=False),
    ParamDef(key="name",     label="Name",    type="string", default="",    required=True),
]

# Attach flags metadata as the new build_argv will use it
DIG_PARAMS[0].flags = ["-4"]
DIG_PARAMS[1].flags = ["-6"]
DIG_PARAMS[2].flags = ["-b"]
DIG_PARAMS[3].flags = ["-p"]
DIG_PARAMS[4].flags = ["-q"]

DIG_ARGS_ORDER = ["-4", "-6", "-b", "address", "-p", "port", "-q", "name"]


def _make_dig_screen(**overrides):
    screen = ParamScreen("Dig", DIG_PARAMS, args_order=DIG_ARGS_ORDER, binary="dig")
    for k, v in overrides.items():
        screen.values[k] = v
    return screen


def test_bool_false_is_omitted():
    """Bool flag with value False must not appear in argv."""
    screen = _make_dig_screen()
    argv = screen.build_argv()
    assert "-4" not in argv
    assert "-6" not in argv


def test_bool_true_emits_flag_only():
    """Bool flag with value True emits the flag but no value after it."""
    screen = _make_dig_screen(**{"4": True})
    argv = screen.build_argv()
    assert "-4" in argv
    # The token after -4 must not be 'True' or 'False'
    idx = argv.index("-4")
    if idx + 1 < len(argv):
        assert argv[idx + 1] not in ("True", "False")


def test_empty_string_value_is_omitted():
    """A value param with empty string default must not emit flag or value."""
    screen = _make_dig_screen()  # address="" by default
    argv = screen.build_argv()
    assert "-b" not in argv
    assert "" not in argv


def test_zero_int_value_is_omitted():
    """A value param with int default 0 must not emit flag or value."""
    screen = _make_dig_screen()  # port=0 by default
    argv = screen.build_argv()
    assert "-p" not in argv
    assert "0" not in argv


def test_nonzero_int_emits_flag_and_value():
    """A value param with non-zero int emits flag then value."""
    screen = _make_dig_screen(port=53)
    argv = screen.build_argv()
    assert "-p" in argv
    idx = argv.index("-p")
    assert argv[idx + 1] == "53"


def test_nonempty_string_emits_flag_and_value():
    """A value param with non-empty string emits flag then value."""
    screen = _make_dig_screen(address="192.168.1.1")
    argv = screen.build_argv()
    assert "-b" in argv
    idx = argv.index("-b")
    assert argv[idx + 1] == "192.168.1.1"


def test_required_filled_emits_always():
    """A required param with a value always appears in argv."""
    screen = _make_dig_screen(name="example.com")
    argv = screen.build_argv()
    assert "-q" in argv
    idx = argv.index("-q")
    assert argv[idx + 1] == "example.com"


def test_legacy_key_in_args_order_still_works():
    """Existing ping-style args_order (['-c', 'count', 'host']) keeps working."""
    screen = ParamScreen("Ping", PARAMS, args_order=["-c", "count", "host"], binary="ping")
    assert screen.build_argv() == ["ping", "-c", "4", "8.8.8.8"]


def test_legacy_optional_int_zero_not_skipped():
    """In legacy mode, zero-value int is still emitted (backward compat)."""
    screen = ParamScreen("Ping", PARAMS, args_order=["-c", "count", "host"], binary="ping")
    screen.values["count"] = 0
    argv = screen.build_argv()
    assert "-c" in argv
    assert "0" in argv


def test_param_screen_without_keyboard_returns_push_on_string_ok():
    from pixie.screens.param_screen import ParamScreen
    from pixie.screens.form_screen_base import FormRow
    rows = [FormRow(key="host", label="Host", type="string", default="")]
    screen = ParamScreen("Test", rows, has_keyboard=False)
    result = screen.on_key("OK")
    assert isinstance(result, tuple)
    assert result[0] == "PUSH"


def test_param_screen_with_keyboard_opens_editor_on_string_ok():
    from pixie.screens.param_screen import ParamScreen
    from pixie.screens.form_screen_base import FormRow
    rows = [FormRow(key="host", label="Host", type="string", default="")]
    screen = ParamScreen("Test", rows, has_keyboard=True)
    result = screen.on_key("OK")
    assert result is None
    assert screen.is_text_editing()
