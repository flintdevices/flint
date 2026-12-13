import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image

from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from flint.ui.theme import Theme
from pixie.keys import KEY1


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.wifi.wifi_manager import WifiManagerTool
    return WifiManagerTool()


def _render(tool):
    img = Image.new("RGB", (320, 170))
    tool.render(ScaledDraw(img), img, Theme())


def test_hub_registered_with_firmware_view():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("wifi_manager")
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
        _render(tool)
        if tool._firmware_view._view == view:
            return
        time.sleep(0.005)
    raise AssertionError(
        f"firmware view never reached {view!r} "
        f"(stuck at {tool._firmware_view._view!r})"
    )


def _open_firmware(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "KEY4")
    assert tool.current_view == "firmware"


def test_gates_to_activate_warn_when_firmware_not_active(tool, ctx):
    ctx.hal.wifi_nexmon_restore_firmware()
    _open_firmware(tool, ctx)
    _wait_for_view(tool, "activate_warn")
    tool.deinit(ctx)


def test_gates_to_ready_when_firmware_active(tool, ctx):
    ctx.hal.wifi_nexmon_activate_firmware()
    _open_firmware(tool, ctx)
    _wait_for_view(tool, "ready")
    tool.deinit(ctx)


def test_gates_to_pending_reboot_when_activated_but_not_rebooted(tool, ctx, monkeypatch):
    """Activate ran (file copied) but the device hasn't rebooted since —
    wifi_nexmon_fw_active() is False, same as "never activated", but the
    view must tell the user to reboot, not to Activate again."""
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_fw_active", lambda: False)
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_activation_pending_reboot", lambda: True)
    _open_firmware(tool, ctx)
    _wait_for_view(tool, "pending_reboot")
    tool.deinit(ctx)


def test_pending_reboot_ok_reboots_the_device(tool, ctx, monkeypatch):
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_fw_active", lambda: False)
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_activation_pending_reboot", lambda: True)
    _open_firmware(tool, ctx)
    _wait_for_view(tool, "pending_reboot")

    tool.on_key(ctx, "OK")
    _wait_for_view(tool, "rebooting")

    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline and getattr(ctx.hal._sys, "reboot_calls", 0) == 0:
        time.sleep(0.01)
    assert getattr(ctx.hal._sys, "reboot_calls", 0) >= 1
    tool.deinit(ctx)


def test_activate_and_restore_warnings_say_they_reboot_automatically():
    from tools.wifi._firmware_view import _ACTIVATE_LINES, _RESTORE_LINES

    assert any("reboots automatically" in line for line in _ACTIVATE_LINES)
    assert any("reboots automatically" in line for line in _RESTORE_LINES)


def test_render_every_view_does_not_raise(tool, ctx):
    ctx.hal.wifi_nexmon_restore_firmware()
    _open_firmware(tool, ctx)
    _wait_for_view(tool, "activate_warn")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    state = tool._snapshot()
    state["probed"] = False
    for view in [
        "gate", "activate_warn", "activating", "rebooting",
        "pending_reboot", "ready", "restore_warn", "restoring",
        "error",
    ]:
        tool._firmware_view._view = view
        tool._firmware_view._error = "boom"
        tool._firmware_view.render(draw, img, Theme(), state)
    tool.deinit(ctx)


def test_full_activate_to_restore_flow(tool, ctx):
    ctx.hal.wifi_nexmon_restore_firmware()
    _open_firmware(tool, ctx)
    _wait_for_view(tool, "activate_warn")

    tool.on_key(ctx, "OK")
    _wait_for_view(tool, "rebooting")
    assert ctx.hal.wifi_nexmon_fw_active() is True

    # Re-gate as if the tool were reopened after the (simulated) reboot.
    tool2 = type(tool)()
    _open_firmware(tool2, ctx)
    _wait_for_view(tool2, "ready")

    tool2.on_key(ctx, KEY1)  # go to restore warning
    assert tool2._firmware_view._view == "restore_warn"
    tool2.on_key(ctx, "OK")
    _wait_for_view(tool2, "rebooting")
    assert ctx.hal.wifi_nexmon_fw_active() is False

    tool2.deinit(ctx)
    tool.deinit(ctx)


def test_ready_view_does_not_toggle_monitor_mode(tool, ctx):
    # Firmware view manages firmware only — monitor on/off is a consumer
    # tool's concern (e.g. tools/wifi/nexmon_monitor.py), not this view's.
    ctx.hal.wifi_nexmon_activate_firmware()
    _open_firmware(tool, ctx)
    _wait_for_view(tool, "ready")

    tool.on_key(ctx, "OK")
    assert ctx.hal.wifi_nexmon_active() is False
    tool.deinit(ctx)
