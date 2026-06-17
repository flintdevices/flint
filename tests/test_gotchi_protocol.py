def test_parse_tool_message():
    from flint.gotchi.protocol import parse_message
    result = parse_message("TOOL:Bash")
    assert result == ("tool", "Bash")


def test_parse_tool_message_with_underscores():
    from flint.gotchi.protocol import parse_message
    result = parse_message("TOOL:computer_use")
    assert result == ("tool", "computer_use")


def test_parse_session_end():
    from flint.gotchi.protocol import parse_message
    result = parse_message("SESSION:END")
    assert result == ("session_end", "")


def test_parse_unknown_returns_none():
    from flint.gotchi.protocol import parse_message
    assert parse_message("UNKNOWN:foo") is None
    assert parse_message("") is None
    assert parse_message("no colon") is None
