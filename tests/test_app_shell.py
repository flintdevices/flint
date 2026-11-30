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
    def __init__(self, name="fake", propagate_back=False):
        self.module_name = name
        self.keys_received = []
        self.destroyed = False
        self.propagate_back = propagate_back

    def render(self, draw, img, theme):
        pass

    def on_key(self, key):
        self.keys_received.append(key)
        if key == "BACK" and self.propagate_back:
            return "BACK"
        return None

    def destroy(self):
        self.destroyed = True


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def theme():
    return Theme()


def test_flint_capabilities_exposes_action_slot_fields(ctx):
    from flint.ui.app_shell import _FlintCapabilities
    caps = _FlintCapabilities(ctx)
    assert caps.action_slot_centers == ctx.capabilities.action_slot_centers
    assert caps.action_slot_key_labels == ctx.capabilities.action_slot_key_labels


def test_render_returns_image(ctx, theme):
    from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT, EMULATOR_SCALE, FLINT_TARGET, TARGET_EMULATOR
    stack = NavStack()
    stack.push(FakeScreen())
    shell = AppShell(stack, theme, ctx)
    img = shell.render()
    assert isinstance(img, Image.Image)
    scale = EMULATOR_SCALE if FLINT_TARGET == TARGET_EMULATOR else 1
    assert img.size == (DISPLAY_WIDTH * scale, DISPLAY_HEIGHT * scale)


def test_back_at_depth_1_does_not_pop(ctx, theme):
    stack = NavStack()
    screen = FakeScreen(propagate_back=True)
    stack.push(screen)
    shell = AppShell(stack, theme, ctx)
    shell.on_key("BACK")
    assert stack.depth() == 1


def test_back_at_depth_2_pops_when_screen_propagates(ctx, theme):
    stack = NavStack()
    stack.push(FakeScreen("home"))
    top = FakeScreen("second", propagate_back=True)
    stack.push(top)
    shell = AppShell(stack, theme, ctx)
    shell.on_key("BACK")
    assert stack.depth() == 1
    assert stack.top().module_name == "home"


def test_back_absorbed_by_screen_does_not_pop(ctx, theme):
    """A tool that handles BACK internally (e.g. cancel rename) must not pop the stack."""
    stack = NavStack()
    stack.push(FakeScreen("home"))
    top = FakeScreen("second", propagate_back=False)
    stack.push(top)
    shell = AppShell(stack, theme, ctx)
    shell.on_key("BACK")
    assert stack.depth() == 2


def test_back_calls_destroy_if_available(ctx, theme):
    stack = NavStack()
    stack.push(FakeScreen("home"))
    top = FakeScreen("second", propagate_back=True)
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


def test_quit_propagates_from_screen(ctx, theme):
    class _QuitScreen:
        module_name = "home"
        def render(self, draw, img, theme): pass
        def on_key(self, key):
            if key == "LONG_BACK":
                return "QUIT"
            return None

    stack = NavStack()
    stack.push(_QuitScreen())
    shell = AppShell(stack, theme, ctx)
    result = shell.on_key("LONG_BACK")
    assert result == "QUIT"


def test_push_tuple_from_screen_pushes_to_stack(ctx, theme):
    class _PushScreen:
        module_name = "pusher"
        def render(self, draw, img, theme): pass
        def on_key(self, key):
            if key == "OK":
                return ("PUSH", FakeScreen("pushed"))
            return None

    stack = NavStack()
    stack.push(_PushScreen())
    shell = AppShell(stack, theme, ctx)
    assert stack.depth() == 1
    shell.on_key("OK")
    assert stack.depth() == 2
    assert stack.top().module_name == "pushed"


def test_push_tuple_unknown_verb_is_ignored(ctx, theme):
    class _WeirdScreen:
        module_name = "weird"
        def render(self, draw, img, theme): pass
        def on_key(self, key):
            return ("UNKNOWN", object())

    stack = NavStack()
    stack.push(_WeirdScreen())
    shell = AppShell(stack, theme, ctx)
    shell.on_key("OK")
    assert stack.depth() == 1


def test_app_shell_sets_ctx_theme_on_init(ctx, theme):
    stack = NavStack()
    stack.push(FakeScreen())
    AppShell(stack, theme, ctx)
    assert ctx.theme is theme


def test_tool_screen_passes_theme_to_tool_render(ctx, theme):
    from flint.ui.tool_screen import ToolScreen
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    from PIL import Image
    from flint.core.tool import flint_tool

    received = {}

    @flint_tool
    class _ThemeSpy:
        id = "theme_spy"
        name = "Theme Spy"
        category = "Test"
        icon = None
        def init(self, ctx): pass
        def deinit(self, ctx): pass
        def render(self, draw, img, theme=None):
            received["theme"] = theme
        def on_key(self, ctx, key): return None

    ctx.theme = theme
    ts = ToolScreen(_ThemeSpy(), ctx)
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    ts.render(draw, img, theme)
    assert received.get("theme") is theme
