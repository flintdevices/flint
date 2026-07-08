from pixie.screens.param_screen import build_argv
from pixie.screens.form_screen_base import FormRow


def test_build_argv_pure_function_flags_style():
    params = [
        FormRow(key="host", label="Host", type="string", default="", flags=["-H"]),
        FormRow(key="verbose", label="Verbose", type="bool", default=True, flags=["-v"]),
    ]
    values = {"host": "example.com", "verbose": True}
    argv = build_argv(params, values, args_order=["-H", "-v"], binary="curl")
    assert argv == ["curl", "-H", "example.com", "-v"]


def test_build_argv_pure_function_positional_style():
    params = [FormRow(key="message", label="Message", type="string", default="hi")]
    values = {"message": "hello"}
    argv = build_argv(params, values, args_order=["message"], binary="echo")
    assert argv == ["echo", "hello"]
