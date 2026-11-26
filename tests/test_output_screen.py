from pixie.screens.output_screen import OutputScreen, _MAX_LINES
from pixie.render_target import MockRenderTarget


def test_initial_state_is_running():
    screen = OutputScreen("Ping")
    assert screen.status == "RUNNING"


def test_push_line_appends_to_lines():
    screen = OutputScreen("Ping")
    screen.push_line("hello")
    assert "hello" in screen.lines


def test_push_line_none_is_suppressed():
    screen = OutputScreen("Ping", display_parser=lambda line: None)
    screen.push_line("hello")
    assert screen.lines == []


def test_push_line_through_display_parser():
    screen = OutputScreen("Ping", display_parser=lambda line: line.upper())
    screen.push_line("hello")
    assert screen.lines[-1] == "HELLO"


def test_finish_sets_status_done():
    screen = OutputScreen("Ping")
    screen.finish(0)
    assert screen.status == "DONE"


def test_finish_nonzero_sets_error_status():
    screen = OutputScreen("Ping")
    screen.finish(1)
    assert screen.status == "ERR:1"


def test_scroll_down():
    screen = OutputScreen("Ping")
    for i in range(30):
        screen.push_line(f"line {i}")
    # After pushing lines, auto_scroll pins to bottom (offset 20)
    # To test scroll DOWN, we must first scroll UP
    screen.on_key("UP")
    initial = screen.scroll_offset
    screen.on_key("DOWN")
    assert screen.scroll_offset == initial + 1


def test_scroll_up():
    screen = OutputScreen("Ping")
    for i in range(30):
        screen.push_line(f"line {i}")
    # auto_scroll pins to 20
    screen.on_key("UP")
    assert screen.scroll_offset == 19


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


# ---------------------------------------------------------------------------
# Unbounded growth regression (#152)
# ---------------------------------------------------------------------------

def test_lines_are_bounded_by_max_lines():
    """A long-running tool (tshark, ping without -c, airodump-ng verbose)
    must not grow .lines without bound -- that is the OOM in #152."""
    screen = OutputScreen("Ping")
    for i in range(_MAX_LINES + 500):
        screen.push_line(f"line {i}")
    assert len(screen.lines) == _MAX_LINES


def test_oldest_lines_are_evicted_first():
    screen = OutputScreen("Ping")
    total = _MAX_LINES + 500
    for i in range(total):
        screen.push_line(f"line {i}")
    # The oldest surviving line is the one pushed exactly `total - _MAX_LINES`
    # lines ago; everything before it must have been evicted.
    assert screen.lines[0] == f"line {total - _MAX_LINES}"
    assert screen.lines[-1] == f"line {total - 1}"


def test_lines_property_returns_a_plain_list():
    """Consumers (render, tests, other tools) index/slice/compare .lines like
    a list; the internal bounded storage must not leak a deque."""
    screen = OutputScreen("Ping")
    screen.push_line("hello")
    assert isinstance(screen.lines, list)


def test_scroll_offset_clamped_after_eviction_starts():
    """Once the buffer is full, max_offset must be computed against the
    bounded length, not against the total number of lines ever pushed."""
    screen = OutputScreen("Ping")
    for i in range(_MAX_LINES + 500):
        screen.push_line(f"line {i}")
    # auto_scroll pins us at the bottom; scrolling further DOWN must not
    # move past len(lines) - visible_lines for the *bounded* length.
    offset_before = screen.scroll_offset
    screen.on_key("DOWN")
    assert screen.scroll_offset == offset_before


def test_render_with_full_buffer_does_not_raise():
    """render() windows into .lines; a deque does not support slicing, so
    this must use an index-safe approach (e.g. itertools.islice)."""
    screen = OutputScreen("Ping")
    for i in range(_MAX_LINES + 500):
        screen.push_line(f"line {i}")
    target = MockRenderTarget()
    screen.render(target, target.image)
