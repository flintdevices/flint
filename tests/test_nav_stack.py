import os
os.environ["FLINT_MOCK_HAL"] = "1"

from unittest.mock import MagicMock
from PIL import Image
from flint.display.config import ScaledDraw
from flint.ui.nav_stack import NavStack
from flint.ui.tool_screen import ToolScreen
from flint.ui.theme import Theme
from flint.core.context import FlintContext
from flint.hal.factory import get_hal


def _make_tool(name="DummyTool"):
    tool = MagicMock()
    tool.id = "dummy"
    tool.name = name
    return tool


class FakeScreen:
    def __init__(self, name="fake"):
        self.module_name = name
    def render(self, draw, img, theme): pass
    def on_key(self, key): pass


def test_empty_stack_top_is_none():
    s = NavStack()
    assert s.top() is None

def test_empty_stack_depth_is_zero():
    s = NavStack()
    assert s.depth() == 0

def test_push_increases_depth():
    s = NavStack()
    s.push(FakeScreen())
    assert s.depth() == 1

def test_top_returns_last_pushed():
    s = NavStack()
    a = FakeScreen("a")
    b = FakeScreen("b")
    s.push(a)
    s.push(b)
    assert s.top() is b

def test_pop_returns_top_and_decreases_depth():
    s = NavStack()
    a = FakeScreen("a")
    b = FakeScreen("b")
    s.push(a)
    s.push(b)
    result = s.pop()
    assert result is b
    assert s.depth() == 1
    assert s.top() is a

def test_pop_on_empty_returns_none():
    s = NavStack()
    assert s.pop() is None

def test_pop_single_item_leaves_empty():
    s = NavStack()
    s.push(FakeScreen())
    s.pop()
    assert s.depth() == 0
    assert s.top() is None


def test_tool_screen_module_name():
    tool = _make_tool("WiFi Scan")
    ctx = FlintContext(hal=get_hal())
    ts = ToolScreen(tool, ctx)
    assert ts.module_name == "WiFi Scan"


def test_tool_screen_render_calls_tool_render():
    tool = _make_tool()
    ctx = FlintContext(hal=get_hal())
    ts = ToolScreen(tool, ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    ts.render(draw, img, Theme())
    theme = Theme()
    tool.render.assert_called_once_with(draw, img, theme)


def test_tool_screen_on_key_delegates():
    tool = _make_tool()
    ctx = FlintContext(hal=get_hal())
    ts = ToolScreen(tool, ctx)
    ts.on_key("UP")
    tool.on_key.assert_called_once_with(ctx, "UP")


def test_tool_screen_destroy_calls_deinit():
    tool = _make_tool()
    ctx = FlintContext(hal=get_hal())
    ts = ToolScreen(tool, ctx)
    ts.destroy()
    tool.deinit.assert_called_once_with(ctx)
    assert ctx.tool_id == ""
