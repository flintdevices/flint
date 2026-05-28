import pytest
from flint.shell.output_screen import OutputScreen


def test_initial_state_is_running():
    screen = OutputScreen("Ping")
    assert screen.status == "running"


def test_push_line_appends_to_lines():
    screen = OutputScreen("Ping")
    screen.push_line("hello")
    assert "hello" in screen.lines


def test_push_line_none_is_suppressed():
    screen = OutputScreen("Ping", display_parser=lambda l: None)
    screen.push_line("hello")
    assert screen.lines == []


def test_push_line_through_display_parser():
    screen = OutputScreen("Ping", display_parser=lambda l: l.upper())
    screen.push_line("hello")
    assert screen.lines[-1] == "HELLO"


def test_finish_sets_status_done():
    screen = OutputScreen("Ping")
    screen.finish(0)
    assert screen.status == "done"


def test_finish_nonzero_sets_error_status():
    screen = OutputScreen("Ping")
    screen.finish(1)
    assert screen.status == "err:1"


def test_scroll_down():
    screen = OutputScreen("Ping")
    for i in range(30):
        screen.push_line(f"line {i}")
    initial = screen.scroll_offset
    screen.on_key("DOWN")
    assert screen.scroll_offset == initial + 1


def test_scroll_up():
    screen = OutputScreen("Ping")
    for i in range(30):
        screen.push_line(f"line {i}")
    screen.on_key("DOWN")
    screen.on_key("DOWN")
    screen.on_key("UP")
    assert screen.scroll_offset == 1


def test_scroll_does_not_go_below_zero():
    screen = OutputScreen("Ping")
    screen.on_key("UP")
    assert screen.scroll_offset == 0


def test_back_returns_back_signal():
    screen = OutputScreen("Ping")
    result = screen.on_key("BACK")
    assert result == "BACK"


def test_back_during_run_sets_kill_flag():
    screen = OutputScreen("Ping")
    screen.on_key("BACK")
    assert screen.kill_requested


def test_auto_scroll_when_at_bottom():
    screen = OutputScreen("Ping")
    assert screen.auto_scroll is True
    screen.on_key("UP")
    assert screen.auto_scroll is False
    screen.on_key("DOWN")
    # scroll_offset now at 1, not at bottom yet — auto_scroll stays False
    assert screen.auto_scroll is False
