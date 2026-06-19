import os
os.environ["FLINT_MOCK_HAL"] = "1"

from PIL import Image
from pixie.render_target import MockRenderTarget
from pixie.primitives import draw_tool_header, HEADER_H
from pixie.nav_stack import NavStack


def _draw_and_img():
    img = Image.new("RGB", (320, 170))
    draw = MockRenderTarget(320, 170)
    return draw, img


def test_draw_tool_header_no_new_params():
    draw, img = _draw_and_img()
    h = draw_tool_header(draw, img, "PING")
    assert h == HEADER_H


def test_draw_tool_header_with_breadcrumb():
    draw, img = _draw_and_img()
    h = draw_tool_header(draw, img, "PING", breadcrumb=["Network", "Ping"])
    assert h == HEADER_H


def test_draw_tool_header_with_status_text():
    draw, img = _draw_and_img()
    h = draw_tool_header(draw, img, "NMAP", status_text="4 hosts up")
    assert h == HEADER_H


def test_draw_tool_header_with_breadcrumb_and_status_text():
    draw, img = _draw_and_img()
    h = draw_tool_header(draw, img, "WIFI", breadcrumb=["Network", "Wi-Fi"], status_text="Scanning")
    assert h == HEADER_H


def test_nav_stack_breadcrumb_empty():
    stack = NavStack()
    assert stack.breadcrumb() == []


def test_nav_stack_breadcrumb_uses_module_name():
    class FakeScreen:
        module_name = "Network"
        def render(self, *a): pass
        def on_key(self, k): pass

    class FakeScreen2:
        module_name = "Wi-Fi"
        def render(self, *a): pass
        def on_key(self, k): pass

    stack = NavStack()
    stack.push(FakeScreen())
    stack.push(FakeScreen2())
    assert stack.breadcrumb() == ["Network", "Wi-Fi"]
