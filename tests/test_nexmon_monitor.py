import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image

from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from pixie.keys import KEY1, KEY2


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.wifi.nexmon_monitor import NexmonMonitorTool
    return NexmonMonitorTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("nexmon_monitor")
    assert tool is not None
    assert tool.name
    assert tool.category == "WiFi"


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


def _wait_for_view(tool, view, timeout=1.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if tool._view == view:
            return
        time.sleep(0.005)
    raise AssertionError(f"tool never reached view {view!r} (stuck at {tool._view!r})")


def test_gates_to_activate_warn_when_firmware_not_active(tool, ctx):
    ctx.hal.wifi_nexmon_restore_firmware()
    tool.init(ctx)
    _wait_for_view(tool, "activate_warn")
    tool.deinit(ctx)


def test_gates_to_ready_when_firmware_active(tool, ctx):
    ctx.hal.wifi_nexmon_activate_firmware()
    tool.init(ctx)
    _wait_for_view(tool, "ready")
    tool.deinit(ctx)


def test_render_every_view_does_not_raise(tool, ctx):
    ctx.hal.wifi_nexmon_restore_firmware()
    tool.init(ctx)
    _wait_for_view(tool, "activate_warn")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    for view in [
        "gate", "activate_warn", "activating", "activate_done",
        "ready", "live", "restore_warn", "restoring", "restore_done", "error",
    ]:
        tool._view = view
        tool._error = "boom"
        tool.render(draw, img)
    tool.deinit(ctx)


def test_full_activate_to_monitor_to_restore_flow(tool, ctx):
    ctx.hal.wifi_nexmon_restore_firmware()
    tool.init(ctx)
    _wait_for_view(tool, "activate_warn")

    tool.on_key(ctx, "OK")
    _wait_for_view(tool, "activate_done")
    assert ctx.hal.wifi_nexmon_fw_active() is True

    # Re-gate as if the tool were reopened after the (simulated) reboot.
    tool2 = type(tool)()
    tool2.init(ctx)
    _wait_for_view(tool2, "ready")

    tool2.on_key(ctx, KEY1)  # turn monitor on
    _wait_for_view(tool2, "live")
    assert ctx.hal.wifi_nexmon_active() is True

    tool2.on_key(ctx, KEY1)  # turn monitor off
    assert tool2._view == "ready"
    assert ctx.hal.wifi_nexmon_active() is False

    tool2.on_key(ctx, KEY2)  # go to restore warning
    assert tool2._view == "restore_warn"
    tool2.on_key(ctx, "OK")
    _wait_for_view(tool2, "restore_done")
    assert ctx.hal.wifi_nexmon_fw_active() is False

    tool2.deinit(ctx)
    tool.deinit(ctx)


def test_back_from_live_stops_monitor_mode(tool, ctx):
    ctx.hal.wifi_nexmon_activate_firmware()
    tool.init(ctx)
    _wait_for_view(tool, "ready")

    tool.on_key(ctx, KEY1)
    _wait_for_view(tool, "live")

    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    assert ctx.hal.wifi_nexmon_active() is False
    tool.deinit(ctx)


def test_deinit_while_live_stops_monitor_mode(tool, ctx):
    ctx.hal.wifi_nexmon_activate_firmware()
    tool.init(ctx)
    _wait_for_view(tool, "ready")

    tool.on_key(ctx, KEY1)
    _wait_for_view(tool, "live")

    tool.deinit(ctx)
    assert ctx.hal.wifi_nexmon_active() is False
