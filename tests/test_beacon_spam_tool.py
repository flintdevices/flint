import os
os.environ["FLINT_MOCK_HAL"] = "1"

import threading
import time
import unittest.mock
import pytest
from pathlib import Path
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
    from tools.wifi.beacon_spam import BeaconSpam
    return BeaconSpam()


# ---------------------------------------------------------------------------
# Registry / contract
# ---------------------------------------------------------------------------

def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("beacon_spam")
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


# ---------------------------------------------------------------------------
# Initial state — legal warning
# ---------------------------------------------------------------------------

def test_warning_not_acknowledged_after_init(tool, ctx):
    tool.init(ctx)
    assert not tool._warning.acknowledged
    tool.deinit(ctx)


def test_ok_on_warn_acknowledges_and_enters_config(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    assert tool._warning.acknowledged
    assert tool.current_view == "CONFIG"
    tool.deinit(ctx)


def test_back_on_warn_exits_tool(tool, ctx):
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# CONFIG screen — fields present
# ---------------------------------------------------------------------------

def test_config_has_mode_field(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    keys = [p.key for p in tool._param_screen._params]
    assert "mode" in keys
    tool.deinit(ctx)


def test_config_has_iface_field(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    keys = [p.key for p in tool._param_screen._params]
    assert "iface" in keys
    tool.deinit(ctx)


def test_config_has_channel_field(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    keys = [p.key for p in tool._param_screen._params]
    assert "channel" in keys
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# argv construction
# ---------------------------------------------------------------------------

def test_build_argv_funny_mode(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    v = tool._param_screen.values
    v["mode"] = "funny"
    v["iface"] = "wlan0mon"
    v["channel"] = 6
    argv = tool._build_argv(iface="wlan0mon", channel=6, ssid_file="/tmp/ssids.txt")
    assert argv[0] == "mdk4"
    assert "wlan0mon" in argv
    assert "b" in argv
    assert "-f" in argv
    assert "/tmp/ssids.txt" in argv
    tool.deinit(ctx)


def test_build_argv_includes_channel(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    argv = tool._build_argv(iface="wlan0mon", channel=11, ssid_file="/tmp/s.txt")
    assert "-c" in argv
    idx = argv.index("-c")
    assert argv[idx + 1] == "11"
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Asset files present
# ---------------------------------------------------------------------------

def test_funny_ssid_asset_exists():
    assets = Path("tools/wifi/assets")
    assert (assets / "beacon_funny.txt").exists()


def test_rickroll_ssid_asset_exists():
    assets = Path("tools/wifi/assets")
    assert (assets / "beacon_rickroll.txt").exists()


def test_funny_ssid_asset_has_entries():
    path = Path("tools/wifi/assets/beacon_funny.txt")
    lines = [ln.strip() for ln in path.read_text().splitlines() if ln.strip()]
    assert len(lines) >= 10


def test_rickroll_ssid_asset_has_entries():
    path = Path("tools/wifi/assets/beacon_rickroll.txt")
    lines = [ln.strip() for ln in path.read_text().splitlines() if ln.strip()]
    assert len(lines) >= 8


# ---------------------------------------------------------------------------
# Render — must never raise in any state
# ---------------------------------------------------------------------------

def _render(tool):
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)


def test_render_warn_does_not_raise(tool, ctx):
    tool.init(ctx)
    _render(tool)
    tool.deinit(ctx)


def test_render_config_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    _render(tool)
    tool.deinit(ctx)


def test_render_status_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    # force STATUS state without actually running mdk4
    tool._nav_push("CONFIG")
    tool._nav_push("STATUS")
    tool._running = False
    tool._beacons = 0
    _render(tool)
    tool.deinit(ctx)


def test_render_status_running_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool._nav_push("CONFIG")
    tool._nav_push("STATUS")
    tool._running = True
    tool._beacons = 42
    _render(tool)
    tool.deinit(ctx)


def test_render_status_error_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool._nav_push("CONFIG")
    tool._nav_push("STATUS")
    tool._running = False
    tool._error = "mdk4 not found"
    _render(tool)
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Key handling
# ---------------------------------------------------------------------------

def test_ok_on_status_stops_running(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool._nav_push("CONFIG")
    tool._nav_push("STATUS")
    tool._running = True
    tool.on_key(ctx, "OK")
    assert not tool._running
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    keys = {p.key for p in tool.cli_params}
    assert keys == {"mode", "channel", "iface"}


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool._running = True
    events = []
    with unittest.mock.patch.object(tool, "_attack_worker") as mock_worker:
        tool.cli_run(ctx, {}, events.append, lambda: False)
    mock_worker.assert_not_called()
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_starts_with_args(tool, ctx):
    with unittest.mock.patch.object(tool, "_attack_worker"):
        tool.cli_run(
            ctx,
            {"mode": "rickroll", "channel": 11, "iface": "wlan1mon"},
            lambda e: None,
            lambda: True,
        )
    v = tool._param_screen.values
    assert v["mode"] == "rickroll"
    assert v["channel"] == 11
    assert v["iface"] == "wlan1mon"


def test_cli_run_reports_beacon_count(tool, ctx):
    def fake_worker():
        tool._beacons = 42
        tool._running = False

    events = []
    with unittest.mock.patch.object(tool, "_attack_worker", side_effect=fake_worker):
        tool.cli_run(ctx, {}, events.append, lambda: (time.sleep(0.05) or True))

    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["beacons"] == 42


# ---------------------------------------------------------------------------
# Subprocess error surfacing (flint-community#3)
# ---------------------------------------------------------------------------

def test_attack_worker_surfaces_error_line_not_just_exit_code(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # -> CONFIG
    tool._ctx = ctx

    def fake_spawn(argv, on_line, stop_flag):
        on_line("MDK4 by ASPj of k2wrlz, using the osdep library from aircrack-ng\n")
        on_line("ERROR: mdk4 requires root privileges.\n")
        return 1

    with unittest.mock.patch.object(ctx.hal, "sys_spawn", side_effect=fake_spawn):
        tool._attack_worker()

    assert tool._error == "ERROR: mdk4 requires root privileges."
    # Only the ERROR-prefixed line is excluded from the progress count.
    assert tool._beacons == 1
    tool.deinit(ctx)


def test_attack_worker_falls_back_to_exit_code_without_error_line(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool._ctx = ctx

    def fake_spawn(argv, on_line, stop_flag):
        return 1

    with unittest.mock.patch.object(ctx.hal, "sys_spawn", side_effect=fake_spawn):
        tool._attack_worker()

    assert tool._error == "mdk4 exit 1"
    tool.deinit(ctx)


def test_attack_worker_counts_normal_lines_as_beacons(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool._ctx = ctx

    def fake_spawn(argv, on_line, stop_flag):
        on_line("sending beacons...\n")
        on_line("sending beacons...\n")
        return 0

    with unittest.mock.patch.object(ctx.hal, "sys_spawn", side_effect=fake_spawn):
        tool._attack_worker()

    assert tool._error is None
    assert tool._beacons == 2
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Cleanup (flint-community#3)
# ---------------------------------------------------------------------------

def test_deinit_joins_running_worker_thread(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")

    release = threading.Event()

    def slow_spawn(argv, on_line, stop_flag):
        release.wait(timeout=2.0)
        return 0

    with unittest.mock.patch.object(ctx.hal, "sys_spawn", side_effect=slow_spawn):
        tool._nav_push("STATUS")
        tool._running = True
        tool._worker_thread = threading.Thread(target=tool._attack_worker, daemon=True)
        tool._worker_thread.start()
        time.sleep(0.05)  # let the worker actually enter sys_spawn
        release.set()
        tool.deinit(ctx)

    assert tool._worker_thread is None
    assert not tool._running


def test_cleanup_tmp_file_removes_ssid_file(tool, ctx):
    tool.init(ctx)
    path = tool._build_ssid_file("funny")
    assert Path(path).exists()
    tool._cleanup_tmp_file()
    assert not Path(path).exists()
    assert tool._tmp_ssid_file is None
    tool.deinit(ctx)


def test_deinit_cleans_up_tmp_file(tool, ctx):
    tool.init(ctx)
    path = tool._build_ssid_file("funny")
    assert Path(path).exists()
    tool.deinit(ctx)
    assert not Path(path).exists()
