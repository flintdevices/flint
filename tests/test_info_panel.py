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


def test_scroll_offset_starts_at_zero():
    p = _panel()
    assert p._scroll_offset == 0


def test_down_increments_offset_when_content_overflows():
    draw, img = _make()
    def tall_painter(d, i, rect):
        return 200
    p = InfoPanel(title="T", painter=tall_painter)
    p.render(draw, img)   # sets _content_height
    p.on_key("DOWN")
    assert p._scroll_offset > 0


def test_up_does_not_go_below_zero():
    draw, img = _make()
    def tall_painter(d, i, rect):
        return 200
    p = InfoPanel(title="T", painter=tall_painter)
    p.render(draw, img)
    p.on_key("UP")
    assert p._scroll_offset == 0


def test_scroll_clamped_to_content():
    draw, img = _make()
    def tall_painter(d, i, rect):
        return 200
    p = InfoPanel(title="T", painter=tall_painter)
    p.render(draw, img)
    for _ in range(50):
        p.on_key("DOWN")
    # offset must not exceed content_height - rect_height
    rect_h = img.height - 28 * 2 - 22 - 4  # approx body rect height
    assert p._scroll_offset <= 200 - rect_h


def test_noop_painter_returns_none_no_scroll():
    draw, img = _make()
    p = _panel()  # uses _noop_painter which returns None
    p.render(draw, img)
    p.on_key("DOWN")
    assert p._scroll_offset == 0


def test_render_with_scroll_does_not_crash():
    draw, img = _make()
    def tall_painter(d, i, rect):
        return 200
    p = InfoPanel(title="T", painter=tall_painter)
    p.render(draw, img)
    p.on_key("DOWN")
    p.render(draw, img)  # second render at offset > 0
