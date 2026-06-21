from __future__ import annotations

import pytest
from PIL import Image

from pixie.render_target import MockRenderTarget
from pixie.widgets.toggle_switch import ToggleSwitch


@pytest.fixture
def draw():
    return MockRenderTarget(320, 170)


@pytest.fixture
def img():
    return Image.new("RGB", (320, 170))


def test_render_on_does_not_raise(draw, img):
    sw = ToggleSwitch(value=True)
    sw.render(draw, img, rect=(86, 24, 228, 14))


def test_render_off_does_not_raise(draw, img):
    sw = ToggleSwitch(value=False)
    sw.render(draw, img, rect=(86, 24, 228, 14))


def test_ok_toggles_from_false(draw, img):
    sw = ToggleSwitch(value=False)
    consumed = sw.on_key("OK")
    assert consumed is True
    assert sw.value is True


def test_ok_toggles_from_true(draw, img):
    sw = ToggleSwitch(value=True)
    consumed = sw.on_key("OK")
    assert consumed is True
    assert sw.value is False


def test_right_toggles(draw, img):
    sw = ToggleSwitch(value=False)
    consumed = sw.on_key("RIGHT")
    assert consumed is True
    assert sw.value is True


def test_left_toggles(draw, img):
    sw = ToggleSwitch(value=True)
    consumed = sw.on_key("LEFT")
    assert consumed is True
    assert sw.value is False


def test_up_not_consumed(draw, img):
    sw = ToggleSwitch(value=True)
    consumed = sw.on_key("UP")
    assert consumed is False
    assert sw.value is True  # unchanged


def test_down_not_consumed(draw, img):
    sw = ToggleSwitch(value=False)
    consumed = sw.on_key("DOWN")
    assert consumed is False
    assert sw.value is False  # unchanged
