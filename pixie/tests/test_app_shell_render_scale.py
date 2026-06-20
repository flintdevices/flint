"""Tests for AppShell render_scale: image must be created at physical size."""

from pixie.app_shell import AppShell
from pixie.nav_stack import NavStack
from pixie.render_target import MockRenderTarget
from pixie.capabilities import MockCapabilities
from pixie.theme_provider import MockThemeProvider
from pixie.status_provider import MockStatusProvider


class _FakeScreen:
    module_name = "test"

    def render(self, draw, img, theme):
        pass

    def on_key(self, key):
        return None


def _make_shell(render_scale: int = 1) -> AppShell:
    stack = NavStack()
    stack.push(_FakeScreen())
    return AppShell(
        stack=stack,
        theme=MockThemeProvider(),
        status=MockStatusProvider(),
        caps=MockCapabilities(),
        draw_factory=lambda img: MockRenderTarget(img.width, img.height),
        render_scale=render_scale,
    )


def test_render_scale_1_produces_320x170():
    shell = _make_shell(render_scale=1)
    img = shell.render()
    assert img.size == (320, 170)


def test_render_scale_2_produces_640x340():
    shell = _make_shell(render_scale=2)
    img = shell.render()
    assert img.size == (640, 340)


def test_render_scale_3_produces_960x510():
    shell = _make_shell(render_scale=3)
    img = shell.render()
    assert img.size == (960, 510)


def test_render_scale_default_is_1():
    """Existing callers without render_scale must not break."""
    stack = NavStack()
    stack.push(_FakeScreen())
    shell = AppShell(
        stack=stack,
        theme=MockThemeProvider(),
        status=MockStatusProvider(),
        caps=MockCapabilities(),
    )
    img = shell.render()
    assert img.size == (320, 170)
