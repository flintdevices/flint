import os
os.environ.setdefault("FLINT_MOCK_HAL", "1")

from pixie.widgets.context_menu import ContextMenu


def _make_menu(items=None):
    calls = []
    menu = ContextMenu(
        title="TEST",
        items=items or ["Alpha", "Beta", "Gamma"],
        on_select=lambda item: calls.append(item),
    )
    return menu, calls


def test_active_on_creation():
    menu, _ = _make_menu()
    assert menu.active is True


def test_ok_calls_on_select_and_closes():
    menu, calls = _make_menu()
    menu.on_key("OK")
    assert calls == ["Alpha"]
    assert menu.active is False


def test_down_moves_focus_then_ok_selects_second():
    menu, calls = _make_menu()
    menu.on_key("DOWN")
    menu.on_key("OK")
    assert calls == ["Beta"]
    assert menu.active is False


def test_up_wraps_to_last():
    menu, calls = _make_menu()
    menu.on_key("UP")
    menu.on_key("OK")
    assert calls == ["Gamma"]
    assert menu.active is False


def test_down_wraps_past_last():
    menu, calls = _make_menu()
    menu.on_key("DOWN")
    menu.on_key("DOWN")
    menu.on_key("DOWN")  # wraps back to index 0
    menu.on_key("OK")
    assert calls == ["Alpha"]


def test_back_closes_without_callback():
    menu, calls = _make_menu()
    menu.on_key("BACK")
    assert calls == []
    assert menu.active is False


def test_dismiss_closes_without_callback():
    menu, calls = _make_menu()
    menu.dismiss()
    assert calls == []
    assert menu.active is False


def test_render_does_not_crash():
    from unittest.mock import MagicMock
    from PIL import Image
    menu, _ = _make_menu()
    img = Image.new("RGB", (320, 170))
    draw = MagicMock()
    draw.textlength = MagicMock(return_value=40.0)
    menu.render(draw, img)
