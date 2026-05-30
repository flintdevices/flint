from __future__ import annotations
from flint.ui.screens.list_menu_screen import ListMenuItem, ListMenuScreen


def _make_screen(n_items: int = 5) -> tuple[ListMenuScreen, list[int]]:
    selected: list[int] = []
    items = [ListMenuItem(label=f"Tool {i}", icon=None) for i in range(n_items)]
    screen = ListMenuScreen(items=items, on_select=lambda i: selected.append(i), module_name="TestCat")
    return screen, selected


def test_initial_state():
    screen, _ = _make_screen()
    assert screen.module_name == "TestCat"
    assert screen._index == 0


def test_down_moves_selection():
    screen, _ = _make_screen()
    screen.on_key("DOWN")
    assert screen._index == 1


def test_up_wraps():
    screen, _ = _make_screen()
    screen.on_key("UP")
    assert screen._index == 4  # wraps from 0 to last


def test_down_wraps():
    screen, _ = _make_screen()
    for _ in range(5):
        screen.on_key("DOWN")
    assert screen._index == 0


def test_ok_calls_on_select():
    screen, selected = _make_screen()
    screen.on_key("DOWN")
    screen.on_key("DOWN")
    screen.on_key("OK")
    assert selected == [2]


def test_back_returns_back():
    screen, _ = _make_screen()
    result = screen.on_key("BACK")
    assert result == "BACK"


def test_other_keys_return_none():
    screen, _ = _make_screen()
    assert screen.on_key("LEFT") is None


def test_render_does_not_crash():
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    from flint.ui.theme import Theme
    screen, _ = _make_screen()
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())  # must not raise
