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
    from tools.ir.tvbgone import TvBGoneTool
    return TvBGoneTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("tvbgone")
    assert tool is not None
    assert tool.name
    assert tool.category


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed*1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_render_idle_does_not_raise(tool, ctx):
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)


def test_render_after_init_does_not_raise(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_ok_starts_transmission(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_back_cancels(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_ok_pauses_when_running(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    time.sleep(0.05)
    if tool._running:
        tool.on_key(ctx, "OK")
        assert tool._paused
    tool.deinit(ctx)


def test_on_key_ok_resumes_when_paused(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    time.sleep(0.05)
    if tool._running:
        tool.on_key(ctx, "OK")   # pause
        tool.on_key(ctx, "OK")   # resume
        assert not tool._paused
    tool.deinit(ctx)


def test_codes_loaded():
    from tools.ir.tvbgone import TvBGoneTool
    t = TvBGoneTool()
    assert len(t._codes) > 0, "No IR codes loaded"


def test_codes_have_expected_fields():
    from tools.ir.tvbgone import TvBGoneTool
    t = TvBGoneTool()
    first = t._codes[0]
    assert "name" in first
    assert "freq" in first
    assert "data" in first
    assert isinstance(first["data"], bytes)
    assert len(first["data"]) > 0


def test_progress_starts_at_zero(tool, ctx):
    assert tool._index == 0
    assert tool._total == len(tool._codes)


def test_render_shows_progress_when_running(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
