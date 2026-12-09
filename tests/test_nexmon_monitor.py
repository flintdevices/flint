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


def _wait_until(predicate, timeout=1.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.005)
    raise AssertionError("condition never became true")


def test_gate_blocks_when_firmware_not_active(tool, ctx):
    ctx.hal.wifi_nexmon_restore_firmware()
    tool.init(ctx)
    _wait_until(lambda: not tool._gate._checking)
    assert tool._gate.blocked is True
    tool.deinit(ctx)


def test_gate_unblocks_when_firmware_active(tool, ctx):
    ctx.hal.wifi_nexmon_activate_firmware()
    tool.init(ctx)
    _wait_until(lambda: not tool._gate._checking)
    assert tool._gate.blocked is False
    tool.deinit(ctx)


def test_render_blocked_and_unblocked_does_not_raise(tool, ctx):
    ctx.hal.wifi_nexmon_restore_firmware()
    tool.init(ctx)
    _wait_until(lambda: not tool._gate._checking)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)  # blocked

    ctx.hal.wifi_nexmon_activate_firmware()
    tool._gate.check(ctx)
    _wait_until(lambda: not tool._gate._checking)
    tool.render(draw, img)  # unblocked, idle
    tool._running = True
    tool._error = "boom"
    tool.render(draw, img)  # error view
    tool.deinit(ctx)


def test_start_turns_nexmon_monitor_on_then_off_when_capture_ends(tool, ctx):
    # MockWifiHAL's sniff_packets loop is short and finite, so this exercises
    # swap(True) on start and swap(False) in the worker's own finally block
    # without racing a second OK press against natural completion.
    ctx.hal.wifi_nexmon_activate_firmware()
    tool.init(ctx)
    _wait_until(lambda: not tool._gate._checking)
    assert tool._gate.blocked is False

    tool.on_key(ctx, "OK")  # start
    _wait_until(lambda: ctx.hal.wifi_nexmon_active() is True)
    _wait_until(lambda: ctx.hal.wifi_nexmon_active() is False, timeout=2.0)
    tool.deinit(ctx)


def test_back_while_running_stops_monitor_mode(tool, ctx):
    ctx.hal.wifi_nexmon_activate_firmware()
    tool.init(ctx)
    _wait_until(lambda: not tool._gate._checking)

    tool.on_key(ctx, "OK")
    _wait_until(lambda: ctx.hal.wifi_nexmon_active() is True)

    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    _wait_until(lambda: ctx.hal.wifi_nexmon_active() is False)


def test_deinit_while_running_stops_monitor_mode(tool, ctx):
    ctx.hal.wifi_nexmon_activate_firmware()
    tool.init(ctx)
    _wait_until(lambda: not tool._gate._checking)

    tool.on_key(ctx, "OK")
    _wait_until(lambda: ctx.hal.wifi_nexmon_active() is True)

    tool.deinit(ctx)
    _wait_until(lambda: ctx.hal.wifi_nexmon_active() is False)
