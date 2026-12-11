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
    from tools.wifi.device_finder import DeviceFinder
    return DeviceFinder()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("device_finder")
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


def test_render_networks_view_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_up_down_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "UP")
    tool.on_key(ctx, "DOWN")
    tool.deinit(ctx)


def test_on_key_back_from_root_exits(tool, ctx):
    tool.init(ctx)
    assert tool.on_key(ctx, "BACK") == "BACK"
    tool.deinit(ctx)


def test_on_key_ok_pushes_clients_view(tool, ctx):
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -45}}
    tool.on_key(ctx, "OK")
    assert tool.current_view == "clients"
    tool.deinit(ctx)


def test_cli_params_declared(tool):
    assert tool.cli_params == []


def _inject_one_network_with_client(tool) -> None:
    tool._aps = {
        "AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -45},
    }
    tool._clients = [
        {"mac": "11:22:33:44:55:66", "bssid": "AA:BB:CC:DD:EE:01", "power": -55,
         "packets": 10, "probes": [], "vendor": "Apple", "essid": "FlintLab"},
    ]


def test_render_clients_view_does_not_raise(tool, ctx):
    tool.init(ctx)
    _inject_one_network_with_client(tool)
    tool._nav_push("clients")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_clients_view_empty_state_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -45}}
    tool._nav_push("clients")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_back_from_clients_returns_to_networks(tool, ctx):
    tool.init(ctx)
    _inject_one_network_with_client(tool)
    tool._nav_push("clients")
    result = tool.on_key(ctx, "BACK")
    assert result is None
    assert tool.current_view == "networks"
    tool.deinit(ctx)
