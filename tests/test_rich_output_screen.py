from PIL import Image
from flint.display.config import ScaledDraw
from pixie.screens.rich_output_screen import RichOutputScreen, WidgetLayout
from pixie.widgets.stat_card import StatCard
from flint.display.theme import TEXT_PRIMARY


def _make_screen(n_pages: int = 1) -> RichOutputScreen:
    card = StatCard(label="AVG", value="12ms", color=TEXT_PRIMARY)
    pages = [
        [WidgetLayout(widget=card, rect=(0, 18, 200, 138))]
        for _ in range(n_pages)
    ]
    return RichOutputScreen(title="Ping", pages=pages)


def test_initial_status_is_running():
    screen = _make_screen()
    assert screen.status == "RUNNING"


def test_render_does_not_raise():
    screen = _make_screen()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    screen.render(draw, img)


def test_right_advances_page():
    screen = _make_screen(n_pages=2)
    assert screen.page_idx == 0
    screen.on_key("RIGHT")
    assert screen.page_idx == 1


def test_right_wraps_around():
    screen = _make_screen(n_pages=2)
    screen.on_key("RIGHT")
    screen.on_key("RIGHT")
    assert screen.page_idx == 0


def test_left_wraps_backward():
    screen = _make_screen(n_pages=2)
    screen.on_key("LEFT")
    assert screen.page_idx == 1


def test_back_returns_back_signal():
    screen = _make_screen()
    result = screen.on_key("BACK")
    assert result == "BACK"


def test_finish_sets_done_status():
    screen = _make_screen()
    screen.finish(0)
    assert screen.status == "DONE"


def test_finish_nonzero_sets_error_status():
    screen = _make_screen()
    screen.finish(2)
    assert screen.status == "ERR:2"


def test_extra_hints_render_without_raising():
    card = StatCard(label="AVG", value="12ms", color=TEXT_PRIMARY)
    pages = [[WidgetLayout(widget=card, rect=(0, 18, 200, 138))]]
    screen = RichOutputScreen(title="Ping", pages=pages, extra_hints=[("4", "Clear")])
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    screen.render(draw, img)  # must not crash with a footer hint added


def test_extra_hints_are_capped_at_two_to_respect_the_four_hint_budget():
    pages = [[]]
    screen = RichOutputScreen(
        title="Ping", pages=pages,
        extra_hints=[("4", "A"), ("5", "B"), ("6", "C"), ("7", "D")],
    )
    assert screen._extra_hints == [("4", "A"), ("5", "B")]


def test_no_extra_hints_keeps_the_original_two_hint_footer():
    screen = _make_screen()
    assert screen._extra_hints == []
