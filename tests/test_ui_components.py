"""Smoke tests for new UI components — verify rendering doesn't raise."""
import pytest
from PIL import Image

from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT


def _make_canvas() -> tuple[ScaledDraw, Image.Image]:
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT), (0, 0, 0))
    return ScaledDraw(img), img


# ---------------------------------------------------------------------------
# FocusRing
# ---------------------------------------------------------------------------

def test_focus_ring_navigation():
    from flint.ui.focus import FocusRing
    ring = FocusRing(3)
    assert ring.index == 0
    ring.move_next()
    assert ring.index == 1
    ring.move_next()
    ring.move_next()
    assert ring.index == 0  # wraps around

def test_focus_ring_wrap_keys():
    from flint.ui.focus import FocusRing
    ring = FocusRing(3)
    consumed = ring.wrap("DOWN")
    assert consumed is True
    assert ring.index == 1
    consumed = ring.wrap("OK")
    assert consumed is False  # OK not consumed by focus ring

def test_focus_ring_is_focused():
    from flint.ui.focus import FocusRing
    ring = FocusRing(3)
    ring.select(2)
    assert ring.is_focused(2) is True
    assert ring.is_focused(0) is False

def test_focus_ring_requires_positive_count():
    from flint.ui.focus import FocusRing
    with pytest.raises(ValueError):
        FocusRing(0)


# ---------------------------------------------------------------------------
# Button
# ---------------------------------------------------------------------------

def test_button_renders():
    from pixie.widgets.button import Button
    draw, img = _make_canvas()
    btn = Button(label="RUN")
    btn.render(draw, img, (10, 10, 80, 20), focused=False)
    btn.render(draw, img, (10, 10, 80, 20), focused=True)


def test_button_on_key():
    from pixie.widgets.button import Button
    btn = Button(label="GO")
    assert btn.on_key("OK") is True
    assert btn.on_key("UP") is False
    assert btn.on_key("BACK") is False


# ---------------------------------------------------------------------------
# TextInput
# ---------------------------------------------------------------------------

def test_text_input_renders():
    from pixie.widgets.text_input import TextInput
    draw, img = _make_canvas()
    field = TextInput(label="Host", value="192.168.1.1")
    field.render(draw, img, (4, 30, 200, 16), focused=False)
    field.render(draw, img, (4, 30, 200, 16), focused=True, has_keyboard=True)
    field.render(draw, img, (4, 30, 200, 16), focused=True, has_keyboard=False)


def test_text_input_keyboard_mode():
    from pixie.widgets.text_input import TextInput
    field = TextInput(label="SSID", value="test")
    # In keyboard mode, typing a char opens edit and inserts
    consumed = field.on_key("a", has_keyboard=True)
    assert consumed is True
    assert field.is_editing()
    # Commit
    field.on_key("OK")
    assert not field.is_editing()
    assert "a" in field.value


def test_text_input_no_keyboard_mode():
    from pixie.widgets.text_input import TextInput
    from pixie.screens.virtual_keyboard_screen import VirtualKeyboardScreen
    field = TextInput(label="SSID", value="")
    # Without keyboard, char keys are not consumed
    consumed = field.on_key("a", has_keyboard=False)
    assert consumed is False
    # Without keyboard, OK returns PUSH tuple for VirtualKeyboardScreen
    result = field.on_key("OK", has_keyboard=False)
    assert isinstance(result, tuple)
    assert result[0] == "PUSH"
    assert isinstance(result[1], VirtualKeyboardScreen)
    assert not field.is_editing()


# ---------------------------------------------------------------------------
# SelectField
# ---------------------------------------------------------------------------

def test_select_field_renders():
    from pixie.widgets.select_field import SelectField
    draw, img = _make_canvas()
    sel = SelectField(label="Chan", choices=["1", "6", "11"], value="1")
    sel.render(draw, img, (4, 50, 200, 16), focused=False)
    sel.render(draw, img, (4, 50, 200, 16), focused=True)


def test_select_field_cycles():
    from pixie.widgets.select_field import SelectField
    sel = SelectField(label="Chan", choices=["1", "6", "11"], value="1")
    assert sel.value == "1"
    sel.on_key("RIGHT")
    assert sel.value == "6"
    sel.on_key("RIGHT")
    assert sel.value == "11"
    sel.on_key("RIGHT")
    assert sel.value == "1"  # wraps
    sel.on_key("LEFT")
    assert sel.value == "11"


def test_select_field_letter_jump_first_match():
    from pixie.widgets.select_field import SelectField
    sel = SelectField(label="Region", choices=["Asia", "Europe", "America"], value="Asia")
    consumed = sel.on_key("e")
    assert consumed is True
    assert sel.value == "Europe"


def test_select_field_letter_jump_case_insensitive():
    from pixie.widgets.select_field import SelectField
    sel = SelectField(label="Region", choices=["Asia", "Europe", "America"], value="Asia")
    sel.on_key("E")
    assert sel.value == "Europe"


def test_select_field_letter_jump_no_match_unchanged():
    from pixie.widgets.select_field import SelectField
    sel = SelectField(label="Region", choices=["Asia", "Europe", "America"], value="Europe")
    consumed = sel.on_key("z")
    assert consumed is False
    assert sel.value == "Europe"


def test_select_field_letter_jump_multiple_matches_wraps():
    from pixie.widgets.select_field import SelectField
    # Two choices start with 'a': Asia, America
    sel = SelectField(label="Region", choices=["Asia", "Europe", "America"], value="Asia")
    sel.on_key("a")
    assert sel.value == "America"
    sel.on_key("a")
    assert sel.value == "Asia"  # wraps back


# ---------------------------------------------------------------------------
# Modal
# ---------------------------------------------------------------------------

def test_modal_renders():
    from pixie.widgets.modal import Modal
    draw, img = _make_canvas()
    modal = Modal("Delete", "Are you sure?")
    assert modal.active is True
    modal.render(draw, img)


def test_modal_confirm():
    from pixie.widgets.modal import Modal
    results = []
    modal = Modal("Confirm", "Proceed?", on_result=results.append)
    modal.on_key("OK")  # focus starts on confirm (index=0)
    assert not modal.active
    assert results == [True]


def test_modal_cancel_via_back():
    from pixie.widgets.modal import Modal
    results = []
    modal = Modal("Confirm", "Proceed?", on_result=results.append)
    modal.on_key("BACK")
    assert not modal.active
    assert results == [False]


def test_modal_switch_focus_and_cancel():
    from pixie.widgets.modal import Modal
    results = []
    modal = Modal("Confirm", "Proceed?", on_result=results.append)
    modal.on_key("RIGHT")  # switch to cancel
    modal.on_key("OK")
    assert not modal.active
    assert results == [False]


def test_modal_renders_with_theme():
    from pixie.widgets.modal import Modal
    from flint.ui.theme import Theme
    draw, img = _make_canvas()
    modal = Modal("Permission", "Allow action?")
    modal.render(draw, img, theme=Theme())


def test_modal_renders_with_none_theme_uses_default():
    from pixie.widgets.modal import Modal
    draw, img = _make_canvas()
    modal = Modal("Permission", "Allow action?")
    modal.render(draw, img, theme=None)


def test_modal_uses_theme_accent_for_focused_button():
    """Modal focused button must use theme.accent, not raw CYAN_500."""
    from pixie.widgets.modal import Modal
    from flint.ui.theme import Theme
    draw, img = _make_canvas()
    # Use a distinctive accent so we can detect it in pixels
    theme = Theme(accent=(255, 0, 128))
    modal = Modal("Permission", "Allow?")
    modal.render(draw, img, theme=theme)
    pixels = list(img.getdata())
    assert any(p[0] == 255 and p[1] == 0 and p[2] == 128 for p in pixels), (
        "Modal focused button did not use theme.accent color"
    )


# ---------------------------------------------------------------------------
# UI primitives (smoke renders)
# ---------------------------------------------------------------------------

def test_primitives_draw_button():
    from flint.ui.primitives import draw_button
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT), (0, 0, 0))
    for variant in ("primary", "outline", "ghost", "danger"):
        draw_button(img, (10, 10, 90, 26), "TEST", variant=variant)
        draw_button(img, (10, 10, 90, 26), "TEST", variant=variant, focused=True)


def test_primitives_draw_badge():
    from flint.ui.primitives import draw_badge
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT), (0, 0, 0))
    for variant in ("cyan", "success", "warning", "error", "muted"):
        draw_badge(img, (10, 10, 60, 20), "OK", variant=variant)


def test_primitives_draw_card():
    from flint.ui.primitives import draw_card
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT), (0, 0, 0))
    for variant in ("default", "error", "warning"):
        draw_card(img, (10, 10, 100, 60), variant=variant)


def test_primitives_draw_alert():
    from flint.ui.primitives import draw_alert
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT), (0, 0, 0))
    for variant in ("info", "success", "warning", "error"):
        draw_alert(img, (4, 4, 316, 20), "Test alert", variant=variant)


# ---------------------------------------------------------------------------
# Key hints
# ---------------------------------------------------------------------------

def test_key_hints_renders():
    from flint.ui.key_hints import render_key_hints
    draw, img = _make_canvas()
    hints = [("OK", "Run"), ("BACK", "Cancel"), ("TAB", "Next")]
    render_key_hints(draw, img, hints, has_keyboard=False)
    render_key_hints(draw, img, hints, has_keyboard=True)


# ---------------------------------------------------------------------------
# New canonical import paths work
# ---------------------------------------------------------------------------

def test_canonical_widget_imports():
    from pixie.widgets import (  # noqa: F401
        Widget, StatCard, StatsGrid, Sparkline, LineChart,
        ScrollableTable, draw_scrollbar, StringEditor,
        Button, TextInput, SelectField, Modal,
    )


def test_canonical_screen_imports():
    from pixie.screens import ParamScreen, ParamDef, OutputScreen, RichOutputScreen, WidgetLayout  # noqa: F401
