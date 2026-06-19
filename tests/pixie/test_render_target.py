from pixie.render_target import RenderTarget, MockRenderTarget
from PIL import Image


def test_mock_render_target_constructs():
    rt = MockRenderTarget()
    assert rt.image is not None
    assert rt.image.size == (320, 170)


def test_mock_text_does_not_raise():
    rt = MockRenderTarget()
    rt.text((0, 0), "hello", fill=(255, 255, 255))


def test_mock_rectangle_does_not_raise():
    rt = MockRenderTarget()
    rt.rectangle([0, 0, 10, 10], fill=(0, 0, 0))


def test_mock_line_does_not_raise():
    rt = MockRenderTarget()
    rt.line([0, 0, 10, 10], fill=(255, 0, 0), width=1)


def test_mock_ellipse_does_not_raise():
    rt = MockRenderTarget()
    rt.ellipse([0, 0, 10, 10], fill=(0, 255, 0))


def test_mock_satisfies_protocol():
    rt: RenderTarget = MockRenderTarget()
    assert callable(rt.text)
    assert callable(rt.rectangle)
    assert callable(rt.line)
    assert callable(rt.ellipse)
