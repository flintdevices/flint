import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image, ImageDraw
from flint.hal.factory import get_hal
from flint.core.context import FlintContext


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


def _tool():
    from tools.companion.claudegotchi import ClaudegotchiTool
    return ClaudegotchiTool()


def test_init_completes_under_16ms(ctx):
    tool = _tool()
    t0 = time.perf_counter()
    tool.init(ctx)
    elapsed = (time.perf_counter() - t0) * 1000
    tool.deinit(ctx)
    assert elapsed < 16, f"init took {elapsed:.1f}ms"


def test_deinit_is_idempotent(ctx):
    tool = _tool()
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_back_returns_back(ctx):
    tool = _tool()
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    tool.deinit(ctx)
    assert result == "BACK"


def test_right_cycles_screens(ctx):
    tool = _tool()
    tool.init(ctx)
    assert tool._screen == 0
    tool.on_key(ctx, "RIGHT")
    assert tool._screen == 1
    tool.on_key(ctx, "RIGHT")
    assert tool._screen == 2
    tool.on_key(ctx, "RIGHT")
    assert tool._screen == 0
    tool.deinit(ctx)


def test_left_cycles_screens_backwards(ctx):
    tool = _tool()
    tool.init(ctx)
    tool.on_key(ctx, "LEFT")
    assert tool._screen == 2
    tool.deinit(ctx)


def test_render_screen_a_does_not_crash(ctx):
    tool = _tool()
    tool.init(ctx)
    tool._screen = 0
    img = Image.new("RGB", (320, 170))
    draw = ImageDraw.Draw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_screen_b_does_not_crash(ctx):
    tool = _tool()
    tool.init(ctx)
    tool._screen = 1
    img = Image.new("RGB", (320, 170))
    draw = ImageDraw.Draw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
