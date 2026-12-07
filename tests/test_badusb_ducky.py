"""DuckyScript -> rendered lines ready for ctx.hal.hid_inject(), one call per
resolved line. Delay/repeat/default-delay are resolved here, not in the HAL."""
import pytest


def test_parse_passes_through_simple_lines():
    from tools.badusb._ducky import parse

    lines = parse("STRING hello\nENTER\n")
    assert lines == ["STRING hello", "ENTER"]


def test_parse_expands_default_delay_between_lines():
    from tools.badusb._ducky import parse

    lines = parse("DEFAULT_DELAY 100\nSTRING a\nSTRING b\n")
    assert lines == ["STRING a", "DELAY 100", "STRING b", "DELAY 100"]


def test_parse_expands_repeat_of_previous_line():
    from tools.badusb._ducky import parse

    lines = parse("STRING x\nREPEAT 2\n")
    assert lines == ["STRING x", "STRING x", "STRING x"]


def test_parse_rejects_repeat_with_no_previous_line():
    from tools.badusb._ducky import DuckyParseError, parse

    with pytest.raises(DuckyParseError):
        parse("REPEAT 2\n")


def test_parse_ignores_comments_and_blank_lines():
    from tools.badusb._ducky import parse

    lines = parse("REM a comment\n\nSTRING a\n")
    assert lines == ["STRING a"]


def test_parse_combines_default_delay_with_explicit_delay():
    from tools.badusb._ducky import parse

    lines = parse("DEFAULT_DELAY 50\nDELAY 200\nSTRING a\n")
    assert lines == ["DELAY 200", "DELAY 50", "STRING a", "DELAY 50"]


def test_parse_string_delay_splits_string_into_per_character_lines():
    from tools.badusb._ducky import parse

    lines = parse("STRING_DELAY 50\nSTRING ab\n")
    assert lines == ["STRING a", "DELAY 50", "STRING b", "DELAY 50"]


def test_parse_string_delay_does_not_affect_non_string_lines():
    from tools.badusb._ducky import parse

    lines = parse("STRING_DELAY 50\nENTER\n")
    assert lines == ["ENTER"]
