import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.system.about import AboutTool
    return AboutTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("about")
    assert t is not None
    assert t.category == "System"


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed*1000:.1f}ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_render_info_tab_does_not_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    tool._tab = 0
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_render_contrib_tab_does_not_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    tool._tab = 1
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_on_key_left_right_switches_tab(tool, ctx):
    tool.init(ctx)
    tool._tab = 0
    tool.on_key(ctx, "RIGHT")
    assert tool._tab == 1
    tool.on_key(ctx, "LEFT")
    assert tool._tab == 0
    tool.deinit(ctx)


def test_on_key_back_returns_back(tool, ctx):
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    tool.deinit(ctx)
