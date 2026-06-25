import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from flint.ui.theme import Theme


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.wifi.wifi_manager import WifiManagerTool
    t = WifiManagerTool()
    return t


def test_tab_from_status_navigates_to_monitor(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    assert tool.current_view == "status"
    tool.on_key(ctx, "TAB")
    assert tool.current_view == "monitor"
    tool.deinit(ctx)


def test_monitor_view_renders_without_error(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "TAB")

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())  # must not raise
    tool.deinit(ctx)


def test_back_from_monitor_returns_to_status(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "TAB")
    assert tool.current_view == "monitor"
    tool.on_key(ctx, "BACK")
    assert tool.current_view == "status"
    tool.deinit(ctx)


def test_monitor_view_renders_nexmon_header_without_error(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool._nexmon_installed = True
    tool._nexmon_active = True
    tool._monitor_error = None
    tool._monitor_toggling = False
    tool.on_key(ctx, "TAB")

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())
    tool.deinit(ctx)


def test_monitor_view_renders_nexmon_not_installed(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool._nexmon_installed = False
    tool._nexmon_active = False
    tool.on_key(ctx, "TAB")

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())
    tool.deinit(ctx)


def test_monitor_view_renders_toggle_error(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool._nexmon_installed = True
    tool._monitor_error = "toggle failed: permission denied"
    tool.on_key(ctx, "TAB")

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())
    tool.deinit(ctx)


def test_ok_from_monitor_calls_nexmon_swap(tool, ctx, monkeypatch):
    swapped = []

    def fake_swap(enable):
        swapped.append(enable)

    monkeypatch.setattr(ctx.hal, "wifi_nexmon_swap", fake_swap)
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_installed", lambda: True)
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_active", lambda: False)

    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "TAB")
    tool.on_key(ctx, "OK")
    time.sleep(0.1)
    assert True in swapped
    tool.deinit(ctx)
