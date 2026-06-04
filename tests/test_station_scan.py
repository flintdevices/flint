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
    from tools.wifi.station_scan import StationScanTool
    return StationScanTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("station_scan")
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


def test_render_list_view_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_detail_view_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool._nav_push("detail")
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_up_down_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "UP")
    tool.on_key(ctx, "DOWN")
    tool.deinit(ctx)


def test_on_key_ok_toggles_detail(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    # Inject a fake client so OK can select one
    tool._clients = [{"mac": "AA:BB:CC:DD:EE:01", "bssid": "AA:BB:CC:DD:EE:99",
                      "power": -55, "packets": 10, "probes": [], "vendor": "Apple",
                      "essid": "TestNet"}]
    tool._selected = 0
    tool.on_key(ctx, "OK")
    assert tool.current_view == "detail"
    tool.on_key(ctx, "OK")
    assert tool.current_view == "list"
    tool.deinit(ctx)


def test_on_key_key1_cycles_sort(tool, ctx):
    tool.init(ctx)
    initial = tool._sort_mode
    tool.on_key(ctx, "KEY1")
    assert tool._sort_mode != initial
    tool.on_key(ctx, "KEY1")
    assert tool._sort_mode == initial
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)
