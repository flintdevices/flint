from flint.cli.format import format_event


def test_line_event_human_format():
    assert format_event({"type": "line", "text": "hello"}, as_json=False) == "hello"


def test_line_event_json_format():
    assert format_event({"type": "line", "text": "hello"}, as_json=True) == '{"type": "line", "text": "hello"}'


def test_exit_event_prints_nothing_in_human_mode():
    assert format_event({"type": "exit", "code": 0}, as_json=False) is None


def test_result_event_human_format():
    assert format_event({"type": "result", "data": {"a": 1}}, as_json=False) == '{"a": 1}'


def test_error_event_human_format():
    assert format_event({"type": "error", "error": "tool_busy"}, as_json=False) == "error: tool_busy"
