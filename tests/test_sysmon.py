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
    from tools.system.sysmon import SysmonTool
    return SysmonTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("sysmon")
    assert tool is not None
    assert tool.name
    assert tool.category == "System"


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed * 1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)  # must not raise


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_with_theme_does_not_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_on_key_back_returns_back(tool, ctx):
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    tool.deinit(ctx)
    assert result == "BACK"


def test_on_key_left_right_cycle_views(tool, ctx):
    tool.init(ctx)
    initial_view = tool._view_idx
    tool.on_key(ctx, "RIGHT")
    assert tool._view_idx == (initial_view + 1) % 4
    tool.on_key(ctx, "LEFT")
    assert tool._view_idx == initial_view
    tool.deinit(ctx)


def test_on_key_ok_triggers_refresh(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "OK")  # must not raise
    tool.deinit(ctx)


def test_on_key_up_down_does_not_raise(tool, ctx):
    """UP/DOWN are now handled by ListMenuScreen internally; no crash expected."""
    tool.init(ctx)
    tool._view_idx = 2  # Network view
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "UP")
    tool.deinit(ctx)


def test_all_views_render_without_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    t = Theme()
    for view_idx in range(4):
        tool._view_idx = view_idx
        tool.render(draw, img, theme=t)
    tool.deinit(ctx)


def test_hal_battery_percent(ctx):
    pct = ctx.hal.sys_battery_percent()
    assert isinstance(pct, int)
    assert pct == -1 or 0 <= pct <= 100


def test_hal_battery_voltage_mv(ctx):
    mv = ctx.hal.sys_battery_voltage_mv()
    assert isinstance(mv, int)
    assert mv == -1 or mv > 0


def test_hal_battery_charging(ctx):
    assert isinstance(ctx.hal.sys_battery_charging(), bool)


def test_hal_sd_disk_gb(ctx):
    result = ctx.hal.sys_sd_disk_gb()
    assert result is None or (
        isinstance(result, tuple) and len(result) == 3
        and all(isinstance(v, float) for v in result)
    )


def test_dashboard_renders_with_no_battery(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    time.sleep(0.05)
    tool._bat_pct = -1
    tool._bat_mv = -1
    tool._sd_disk = None
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_mem_total_populated_after_refresh(tool, ctx):
    tool.init(ctx)
    time.sleep(0.1)
    with tool._lock:
        total = tool._mem_total
    tool.deinit(ctx)
    assert total > 0
