import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from tools.net.shell_tools.ping import PingTool


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    return PingTool()


def test_ping_tool_has_three_output_screens_after_run(tool, ctx):
    tool.init(ctx)
    # navigate past "host" param and "count" and "timeout" to RUN button
    tool.on_key(ctx, "DOWN")  # count
    tool.on_key(ctx, "DOWN")  # timeout
    tool.on_key(ctx, "DOWN")  # RUN button
    tool.on_key(ctx, "OK")    # trigger RUN
    time.sleep(0.1)
    assert len(tool._output_screens) == 3
    tool.deinit(ctx)


def test_ping_tool_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    time.sleep(0.1)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_ping_tool_left_right_cycles_screens(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    time.sleep(0.1)
    assert tool._screen_idx == 0
    tool.on_key(ctx, "RIGHT")
    assert tool._screen_idx == 1
    tool.on_key(ctx, "RIGHT")
    assert tool._screen_idx == 2
    tool.on_key(ctx, "RIGHT")
    assert tool._screen_idx == 0
    tool.deinit(ctx)
