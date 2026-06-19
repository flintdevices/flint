import os
os.environ["FLINT_MOCK_HAL"] = "1"

from PIL import Image
from pixie.render_target import MockRenderTarget
from pixie.widgets.modal import Modal
from pixie.theme_provider import MockThemeProvider


def _render(modal):
    img = Image.new("RGB", (320, 170))
    draw = MockRenderTarget(320, 170)
    modal.render(draw, img, MockThemeProvider())


def test_modal_render_without_sprite_does_not_crash():
    m = Modal(title="Confirm", message="Are you sure?")
    _render(m)


def test_modal_render_with_sprite_string_does_not_crash():
    m = Modal(title="Warning", message="Really?", sprite="")
    _render(m)


def test_modal_render_with_sprite_none_does_not_crash():
    m = Modal(title="Info", message="OK?", sprite=None)
    _render(m)


def test_modal_on_key_ok_confirm_calls_result_true():
    results = []
    m = Modal(title="T", message="M", on_result=results.append)
    m.on_key("OK")
    assert results == [True]


def test_modal_on_key_back_calls_result_false():
    results = []
    m = Modal(title="T", message="M", on_result=results.append)
    m.on_key("BACK")
    assert results == [False]


def test_modal_left_right_toggles_focus():
    m = Modal(title="T", message="M")
    assert m._focus == 0
    m.on_key("RIGHT")
    assert m._focus == 1
    m.on_key("LEFT")
    assert m._focus == 0
