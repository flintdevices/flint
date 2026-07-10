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
    from tools.wifi.handshake_capture import HandshakeCapture
    return HandshakeCapture()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("handshake_capture")
    assert t is not None
    assert t.name
    assert t.category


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


def test_render_warn_does_not_raise(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_config_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # WARN → CONFIG
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_all_states_do_not_raise(tool, ctx):
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.init(ctx)
    tool.render(draw, img)  # warning gate
    tool.deinit(ctx)
    tool.init(ctx)
    tool._warning.acknowledged = True
    tool.render(draw, img)  # CONFIG
    tool.deinit(ctx)
    tool.init(ctx)
    tool._warning.acknowledged = True
    tool._nav_push("CAPTURE")
    tool.render(draw, img)  # CAPTURE
    tool.deinit(ctx)


def test_on_key_ok_in_warn_acknowledges_and_enters_config(tool, ctx):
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


def test_on_key_back_does_not_raise_any_state(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")  # warning
    tool.deinit(ctx)
    tool.init(ctx)
    tool._warning.acknowledged = True
    tool.on_key(ctx, "BACK")  # CONFIG
    tool.deinit(ctx)
    tool.init(ctx)
    tool._warning.acknowledged = True
    tool._nav_push("CAPTURE")
    tool.on_key(ctx, "BACK")  # CAPTURE
    tool.deinit(ctx)


def test_capture_worker_stops_on_deinit(tool, ctx):
    tool.init(ctx)
    tool._warning.acknowledged = True
    tool._nav_push("CAPTURE")
    tool._running = True
    tool.deinit(ctx)
    assert not tool._running


def test_build_argv_deauth_enabled(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # enter CONFIG
    # simulate param values directly
    if tool._param_screen is not None:
        tool._param_screen.values["bssid"] = "AA:BB:CC:DD:EE:FF"
        tool._param_screen.values["iface"] = "wlan0mon"
        tool._param_screen.values["channel"] = 6
        tool._param_screen.values["deauth"] = True
    argv = tool._build_deauth_argv()
    assert "aireplay-ng" in argv
    assert "--deauth" in argv
    assert "AA:BB:CC:DD:EE:FF" in argv or "-a" in argv
    tool.deinit(ctx)


def test_build_airodump_argv(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    if tool._param_screen is not None:
        tool._param_screen.values["bssid"] = "AA:BB:CC:DD:EE:FF"
        tool._param_screen.values["iface"] = "wlan0mon"
        tool._param_screen.values["channel"] = 6
        tool._param_screen.values["write_prefix"] = "/tmp/hs_test"
    argv = tool._build_airodump_argv()
    assert "airodump-ng" in argv
    assert "wlan0mon" in argv
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    keys = {p.key for p in tool.cli_params}
    assert keys == {"bssid", "channel", "deauth", "iface", "write_prefix"}


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool._running = True
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: True)
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_starts_capture_with_args(tool, ctx, monkeypatch):
    real_sleep = time.sleep
    monkeypatch.setattr("tools.wifi.handshake_capture.time.sleep", lambda s: real_sleep(0.01))
    events = []
    tool.cli_run(
        ctx,
        {"bssid": "AA:BB:CC:DD:EE:FF", "iface": "wlan0mon", "channel": 6,
         "deauth": False, "write_prefix": "/tmp/hs_cli_test"},
        events.append,
        lambda: True,  # stop immediately, skip the poll loop
    )
    assert tool._param_screen is not None
    assert tool._param_screen.values["bssid"] == "AA:BB:CC:DD:EE:FF"
    assert tool._param_screen.values["iface"] == "wlan0mon"
    assert any(e["type"] == "result" for e in events)
    tool.deinit(ctx)


def test_cli_run_reports_captured_handshake(tool, ctx, monkeypatch):
    real_sleep = time.sleep
    monkeypatch.setattr("tools.wifi.handshake_capture.time.sleep", lambda s: real_sleep(0.01))

    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        return call_count["n"] > 5

    events = []
    tool.cli_run(
        ctx,
        {"iface": "wlan0mon", "deauth": False, "write_prefix": "/tmp/hs_cli_test2"},
        events.append,
        should_stop,
    )
    result = next(e for e in events if e["type"] == "result")
    assert "eapol_count" in result["data"]
    assert "cap_file" in result["data"]
    tool.deinit(ctx)
