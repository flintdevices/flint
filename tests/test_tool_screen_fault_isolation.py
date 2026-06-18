import os
os.environ["FLINT_MOCK_HAL"] = "1"

import logging
from unittest.mock import MagicMock
from PIL import Image
from flint.display.config import ScaledDraw
from flint.ui.tool_screen import ToolScreen
from flint.ui.theme import Theme
from flint.core.context import FlintContext
from flint.hal.factory import get_hal


def _make_ctx():
    hal = get_hal()
    return FlintContext(hal=hal)


def _make_tool(name="BadTool", tool_id="bad_tool"):
    tool = MagicMock()
    tool.id = tool_id
    tool.name = name
    return tool


def _make_img():
    img = Image.new("RGB", (320, 170))
    return img, ScaledDraw(img)


# ---------------------------------------------------------------------------
# init() isolation
# ---------------------------------------------------------------------------

def test_init_exception_does_not_propagate():
    tool = _make_tool()
    tool.init.side_effect = RuntimeError("boom in init")
    ctx = _make_ctx()
    screen = ToolScreen(tool, ctx)  # must not raise
    assert screen._error is not None


def test_init_exception_stored_as_error():
    tool = _make_tool()
    exc = ValueError("bad hardware state")
    tool.init.side_effect = exc
    ctx = _make_ctx()
    screen = ToolScreen(tool, ctx)
    assert isinstance(screen._error, ValueError)


def test_init_exception_logged(caplog):
    tool = _make_tool()
    tool.init.side_effect = RuntimeError("init failed")
    ctx = _make_ctx()
    with caplog.at_level(logging.ERROR, logger="flint.ui.tool_screen"):
        ToolScreen(tool, ctx)
    assert any("init" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# render() isolation
# ---------------------------------------------------------------------------

def test_render_exception_does_not_propagate():
    tool = _make_tool()
    tool.render.side_effect = ZeroDivisionError("divide by zero")
    ctx = _make_ctx()
    screen = ToolScreen(tool, ctx)
    img, draw = _make_img()
    screen.render(draw, img, Theme())  # must not raise


def test_render_exception_draws_error_overlay():
    tool = _make_tool()
    tool.render.side_effect = RuntimeError("render boom")
    ctx = _make_ctx()
    screen = ToolScreen(tool, ctx)
    img, draw = _make_img()
    screen.render(draw, img, Theme())
    # The overlay must produce a non-blank image (some pixels changed)
    pixels = list(img.get_flattened_data())
    assert any(p != (0, 0, 0) for p in pixels)


def test_render_with_init_error_draws_overlay():
    tool = _make_tool()
    tool.init.side_effect = RuntimeError("init failed")
    ctx = _make_ctx()
    screen = ToolScreen(tool, ctx)
    img, draw = _make_img()
    screen.render(draw, img, Theme())  # must not raise
    pixels = list(img.get_flattened_data())
    assert any(p != (0, 0, 0) for p in pixels)


def test_render_exception_logged(caplog):
    tool = _make_tool()
    tool.render.side_effect = RuntimeError("crash")
    ctx = _make_ctx()
    screen = ToolScreen(tool, ctx)
    img, draw = _make_img()
    with caplog.at_level(logging.ERROR, logger="flint.ui.tool_screen"):
        screen.render(draw, img, Theme())
    assert any("render" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# on_key() isolation
# ---------------------------------------------------------------------------

def test_on_key_exception_does_not_propagate():
    tool = _make_tool()
    tool.on_key.side_effect = AttributeError("key crash")
    ctx = _make_ctx()
    screen = ToolScreen(tool, ctx)
    result = screen.on_key("OK")  # must not raise
    assert result == "BACK"


def test_on_key_exception_logged(caplog):
    tool = _make_tool()
    tool.on_key.side_effect = RuntimeError("key boom")
    ctx = _make_ctx()
    screen = ToolScreen(tool, ctx)
    with caplog.at_level(logging.ERROR, logger="flint.ui.tool_screen"):
        screen.on_key("UP")
    assert any("on_key" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# Happy-path regression: working tools still function normally
# ---------------------------------------------------------------------------

def test_healthy_tool_render_called():
    tool = _make_tool()
    ctx = _make_ctx()
    screen = ToolScreen(tool, ctx)
    img, draw = _make_img()
    screen.render(draw, img, Theme())
    tool.render.assert_called_once()


def test_healthy_tool_on_key_return_value():
    tool = _make_tool()
    tool.on_key.return_value = "BACK"
    ctx = _make_ctx()
    screen = ToolScreen(tool, ctx)
    assert screen.on_key("BACK") == "BACK"
