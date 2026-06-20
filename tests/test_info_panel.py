from __future__ import annotations
from PIL import Image
from pixie.render_target import MockRenderTarget
from pixie.widgets.info_panel import InfoPanel


def _make():
    img = Image.new("RGB", (320, 170))
    draw = MockRenderTarget(320, 170)
    return draw, img


def _noop_painter(draw, img, rect):
    pass


def _panel(title="HELP", painter=None):
    if painter is None:
        painter = _noop_painter
    return InfoPanel(title=title, painter=painter)


def test_active_initially():
    p = _panel()
    assert p.active is True


def test_back_deactivates():
    p = _panel()
    p.on_key("BACK")
    assert p.active is False


def test_other_keys_keep_active():
    p = _panel()
    p.on_key("OK")
    assert p.active is True


def test_back_returns_true():
    p = _panel()
    assert p.on_key("BACK") is True


def test_other_key_returns_true():
    p = _panel()
    assert p.on_key("UP") is True


def test_render_does_not_crash():
    draw, img = _make()
    p = _panel()
    p.render(draw, img)


def test_painter_called_on_render():
    draw, img = _make()
    calls = []

    def capturing_painter(d, i, rect):
        calls.append(rect)

    p = InfoPanel(title="T", painter=capturing_painter)
    p.render(draw, img)
    assert len(calls) == 1
    x0, y0, x1, y1 = calls[0]
    assert x1 > x0 and y1 > y0
