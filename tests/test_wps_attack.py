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
    from tools.wifi.wps_attack import WpsAttackTool
    return WpsAttackTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("wps_attack")
    assert tool is not None
    assert tool.name
    assert tool.category == "WiFi"


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed * 1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_with_theme_does_not_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_render_warn_state(tool, ctx):
    tool.init(ctx)
    assert not tool._warning.acknowledged
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_ok_advances_from_warn(tool, ctx):
    tool.init(ctx)
    assert not tool._warning.acknowledged
    tool.on_key(ctx, "OK")
    assert tool._warning.acknowledged
    assert tool.current_view == "CONFIG"
    tool.deinit(ctx)


def test_on_key_back_in_warn_exits_tool(tool, ctx):
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    tool.deinit(ctx)


def test_on_key_back_in_config_exits_tool(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")       # -> CONFIG
    assert tool.current_view == "CONFIG"
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    tool.deinit(ctx)


def test_render_config_state(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    tool.on_key(ctx, "OK")       # enter CONFIG
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_on_key_ok_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_build_argv_pixie(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")   # enter CONFIG
    # fill in required params manually
    if tool._param_screen is not None:
        tool._param_screen.values["iface"] = "wlan0mon"
        tool._param_screen.values["bssid"] = "AA:BB:CC:DD:EE:FF"
        tool._param_screen.values["channel"] = 6
        tool._param_screen.values["mode"] = "pixie"
    argv = tool._build_argv()
    assert "reaver" in argv
    assert "-K" in argv
    assert "1" in argv
    tool.deinit(ctx)


def test_build_argv_brute(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")   # enter CONFIG
    if tool._param_screen is not None:
        tool._param_screen.values["iface"] = "wlan0mon"
        tool._param_screen.values["bssid"] = "AA:BB:CC:DD:EE:FF"
        tool._param_screen.values["channel"] = 6
        tool._param_screen.values["mode"] = "brute"
    argv = tool._build_argv()
    assert "reaver" in argv
    assert "-K" not in argv
    tool.deinit(ctx)


def test_display_parser_filters_empty(tool, ctx):
    tool.init(ctx)
    assert tool._display_parser("") is None
    assert tool._display_parser("   ") is None
    tool.deinit(ctx)


def test_display_parser_passes_content(tool, ctx):
    tool.init(ctx)
    assert tool._display_parser("[+] WPS PIN: 12345678") == "[+] WPS PIN: 12345678"
    tool.deinit(ctx)


def test_parse_pin_from_output(tool, ctx):
    tool.init(ctx)
    tool._found_pin = ""
    tool._found_psk = ""
    tool._parse_reaver_line("[+] WPS PIN: '12345678'")
    assert tool._found_pin == "12345678"
    tool.deinit(ctx)


def test_parse_psk_from_output(tool, ctx):
    tool.init(ctx)
    tool._found_pin = ""
    tool._found_psk = ""
    tool._parse_reaver_line("[+] WPA PSK: 'mysecret'")
    assert tool._found_psk == "mysecret"
    tool.deinit(ctx)
