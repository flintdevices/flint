from __future__ import annotations

from PIL import Image

from flint.display.config import ScaledDraw
from flint.ui.screens.warning_screen import WarningScreen


def _make() -> WarningScreen:
    return WarningScreen()


def _render(screen: WarningScreen) -> None:
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    screen.render(draw, img)


# ------------------------------------------------------------------
# Initial state
# ------------------------------------------------------------------

def test_initial_not_acknowledged():
    s = _make()
    assert not s.acknowledged


def test_custom_title_and_message():
    s = WarningScreen(title="CAUTION", message="Do not proceed.")
    assert s._title == "CAUTION"
    assert s._message == "Do not proceed."


# ------------------------------------------------------------------
# on_key transitions
# ------------------------------------------------------------------

def test_ok_acknowledges():
    s = _make()
    result = s.on_key("OK")
    assert s.acknowledged
    assert result is None


def test_back_returns_back_string():
    s = _make()
    result = s.on_key("BACK")
    assert result == "BACK"
    assert not s.acknowledged


def test_other_keys_ignored():
    s = _make()
    result = s.on_key("UP")
    assert result is None
    assert not s.acknowledged


def test_already_acknowledged_back_still_returns_back():
    s = _make()
    s.on_key("OK")
    assert s.acknowledged
    result = s.on_key("BACK")
    assert result == "BACK"


# ------------------------------------------------------------------
# Render smoke tests
# ------------------------------------------------------------------

def test_render_unacknowledged_no_crash():
    s = _make()
    _render(s)


def test_render_with_custom_params_no_crash():
    s = WarningScreen(title="ALERT", message="Test message\nLine two.")
    _render(s)


def test_render_with_none_theme_no_crash():
    s = _make()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    s.render(draw, img, theme=None)
