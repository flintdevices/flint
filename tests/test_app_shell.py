import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from PIL import Image
from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from flint.ui.app_shell import AppShell
from flint.ui.nav_stack import NavStack
from flint.ui.theme import Theme


class FakeScreen:
    def __init__(self, name="fake"):
        self.module_name = name
        self.keys_received = []
        self.destroyed = False

    def render(self, draw, img, theme):
        pass

    def on_key(self, key):
        self.keys_received.append(key)

    def destroy(self):
        self.destroyed = True


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def theme():
    return Theme()


def test_render_returns_320x170_image(ctx, theme):
    stack = NavStack()
    stack.push(FakeScreen())
    shell = AppShell(stack, theme, ctx)
    img = shell.render()
    assert isinstance(img, Image.Image)
    assert img.size == (320, 170)


def test_back_at_depth_1_does_not_pop(ctx, theme):
    stack = NavStack()
    screen = FakeScreen()
    stack.push(screen)
    shell = AppShell(stack, theme, ctx)
    shell.on_key("BACK")
    assert stack.depth() == 1


def test_back_at_depth_2_pops(ctx, theme):
    stack = NavStack()
    stack.push(FakeScreen("home"))
    top = FakeScreen("second")
    stack.push(top)
    shell = AppShell(stack, theme, ctx)
    shell.on_key("BACK")
    assert stack.depth() == 1
    assert stack.top().module_name == "home"


def test_back_calls_destroy_if_available(ctx, theme):
    stack = NavStack()
    stack.push(FakeScreen("home"))
    top = FakeScreen("second")
    stack.push(top)
    shell = AppShell(stack, theme, ctx)
    shell.on_key("BACK")
    assert top.destroyed is True


def test_non_back_key_forwarded_to_top(ctx, theme):
    stack = NavStack()
    screen = FakeScreen()
    stack.push(screen)
    shell = AppShell(stack, theme, ctx)
    shell.on_key("UP")
    assert "UP" in screen.keys_received


def test_render_empty_stack_does_not_raise(ctx, theme):
    stack = NavStack()
    shell = AppShell(stack, theme, ctx)
    img = shell.render()
    assert isinstance(img, Image.Image)


def test_ctx_has_theme_field(ctx):
    from flint.ui.theme import Theme
    assert hasattr(ctx, "theme")
    assert isinstance(ctx.theme, Theme)


def test_app_shell_sets_ctx_theme_on_init(ctx, theme):
    stack = NavStack()
    stack.push(FakeScreen())
    shell = AppShell(stack, theme, ctx)
    assert ctx.theme is theme
