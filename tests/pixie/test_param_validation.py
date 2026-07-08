from pixie.param_validation import validate_params
from pixie.screens.form_screen_base import FormRow


def test_missing_required_string_is_invalid():
    params = [FormRow(key="host", label="Host", type="string", default="", required=True)]
    assert validate_params(params, {"host": ""}) == "host"


def test_present_required_string_is_valid():
    params = [FormRow(key="host", label="Host", type="string", default="", required=True)]
    assert validate_params(params, {"host": "example.com"}) is None


def test_value_outside_choices_is_invalid():
    params = [FormRow(key="mode", label="Mode", type="enum", default="a", choices=["a", "b"])]
    assert validate_params(params, {"mode": "c"}) == "mode"


def test_value_inside_choices_is_valid():
    params = [FormRow(key="mode", label="Mode", type="enum", default="a", choices=["a", "b"])]
    assert validate_params(params, {"mode": "b"}) is None


def test_unknown_extra_keys_are_ignored():
    params = [FormRow(key="host", label="Host", type="string", default="x")]
    assert validate_params(params, {"host": "x", "bogus": 1}) is None
