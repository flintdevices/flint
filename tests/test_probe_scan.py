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
    from tools.wifi.probe_scan import ProbeScan
    return ProbeScan()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("probe_scan")
    assert t is not None
    assert t.name
    assert t.category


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


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.3)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_idle_does_not_raise(tool, ctx):
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)


def test_on_key_ok_starts_capture(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "KEY1")
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_up_down_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.3)
    tool.on_key(ctx, "UP")
    tool.on_key(ctx, "DOWN")
    tool.deinit(ctx)


def test_on_key_right_enters_detail(tool, ctx):
    tool.init(ctx)
    time.sleep(0.3)
    tool.on_key(ctx, "RIGHT")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_left_returns_from_detail(tool, ctx):
    tool.init(ctx)
    time.sleep(0.3)
    tool.on_key(ctx, "RIGHT")
    tool.on_key(ctx, "LEFT")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_captures_probes_from_mock(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "KEY1")  # start capture
    time.sleep(0.3)
    assert len(tool._probes) > 0


def test_export_creates_file(tool, ctx, tmp_path, monkeypatch):
    monkeypatch.setattr("tools.wifi.probe_scan._LOOT_DIR", str(tmp_path))
    tool.init(ctx)
    tool.on_key(ctx, "KEY1")  # start capture
    time.sleep(0.3)
    fname = tool._export_loot()
    assert (tmp_path / fname).exists()
