import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import unittest.mock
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
    from tools.wifi.wifi_deauth import WifiDeauth
    return WifiDeauth()


class _ImmediateThread:
    """Runs the target synchronously so worker side effects are observable."""

    def __init__(self, target=None, args=(), daemon=None):
        self._target = target
        self._args = args

    def start(self) -> None:
        if self._target is not None:
            self._target(*self._args)

    def is_alive(self) -> bool:
        return False

    def join(self, timeout=None) -> None:
        pass


# ---------------------------------------------------------------------------
# Registry / contract
# ---------------------------------------------------------------------------

def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("wifi_deauth")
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
# Initial state — legality warning screen
# ---------------------------------------------------------------------------

def test_warning_not_acknowledged_after_init(tool, ctx):
    tool.init(ctx)
    assert not tool._warning.acknowledged
    tool.deinit(ctx)


def test_ok_on_warn_acknowledges_and_enters_config(tool, ctx):
    tool.init(ctx)
    assert not tool._warning.acknowledged
    tool.on_key(ctx, "OK")
    assert tool._warning.acknowledged
    assert tool.current_view == "CONFIG"
    tool.deinit(ctx)


def test_back_on_warn_exits_tool(tool, ctx):
    """BACK on the warning screen exits the tool immediately."""
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# CONFIG screen — ParamScreen navigation
# ---------------------------------------------------------------------------

def test_config_screen_exists_after_warn_dismissed(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    assert tool.current_view == "CONFIG"
    assert tool._param_screen is not None
    tool.deinit(ctx)


def test_config_has_bssid_field(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    keys = [p.key for p in tool._param_screen._params]
    assert "bssid" in keys
    tool.deinit(ctx)


def test_config_has_client_field(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    keys = [p.key for p in tool._param_screen._params]
    assert "client" in keys
    tool.deinit(ctx)


def test_config_has_count_field(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    keys = [p.key for p in tool._param_screen._params]
    assert "count" in keys
    tool.deinit(ctx)


def test_config_has_iface_field(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    keys = [p.key for p in tool._param_screen._params]
    assert "iface" in keys
    tool.deinit(ctx)


def test_count_default_is_zero(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    assert tool._param_screen.values["count"] == 0
    tool.deinit(ctx)


def test_config_down_moves_selection(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    initial = tool._param_screen.selected_index
    tool.on_key(ctx, "DOWN")
    assert tool._param_screen.selected_index == initial + 1
    tool.deinit(ctx)


def test_config_ok_on_run_button_transitions_to_status(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")   # dismiss warn
    # Navigate to RUN button
    for _ in range(10):
        tool.on_key(ctx, "DOWN")
    assert tool._param_screen.at_run_button
    tool.on_key(ctx, "OK")
    assert tool.current_view == "STATUS"
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# aireplay-ng argv construction
# ---------------------------------------------------------------------------

def test_attack_argv_broadcast_mode(tool, ctx):
    """count=0, bssid set, no client → broadcast deauth, no -c flag."""
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool._param_screen.values["bssid"] = "AA:BB:CC:DD:EE:FF"
    tool._param_screen.values["client"] = ""
    tool._param_screen.values["count"] = 0
    tool._param_screen.values["iface"] = "wlan0mon"
    argv = tool._build_argv()
    assert argv[0] == "aireplay-ng"
    assert "--deauth" in argv
    assert "0" in argv
    assert "-a" in argv
    assert "AA:BB:CC:DD:EE:FF" in argv
    assert "-c" not in argv
    assert argv[-1] == "wlan0mon"


def test_attack_argv_targeted_mode(tool, ctx):
    """client MAC set → -c flag added."""
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool._param_screen.values["bssid"] = "AA:BB:CC:DD:EE:FF"
    tool._param_screen.values["client"] = "11:22:33:44:55:66"
    tool._param_screen.values["count"] = 5
    tool._param_screen.values["iface"] = "wlan0mon"
    argv = tool._build_argv()
    assert "-c" in argv
    c_idx = argv.index("-c")
    assert argv[c_idx + 1] == "11:22:33:44:55:66"
    assert "5" in argv


def test_attack_argv_uses_iface_from_params(tool, ctx):
    """Interface from params is used, not hardcoded 'wlan0mon'."""
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool._param_screen.values["bssid"] = "00:11:22:33:44:55"
    tool._param_screen.values["client"] = ""
    tool._param_screen.values["count"] = 0
    tool._param_screen.values["iface"] = "wlan1mon"
    argv = tool._build_argv()
    assert argv[-1] == "wlan1mon"


def test_attack_argv_bssid_defaults_to_broadcast(tool, ctx):
    """Empty BSSID → FF:FF:FF:FF:FF:FF broadcast."""
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool._param_screen.values["bssid"] = ""
    tool._param_screen.values["client"] = ""
    tool._param_screen.values["count"] = 0
    tool._param_screen.values["iface"] = "wlan0mon"
    argv = tool._build_argv()
    a_idx = argv.index("-a")
    assert argv[a_idx + 1] == "FF:FF:FF:FF:FF:FF"


# ---------------------------------------------------------------------------
# STATUS screen
# ---------------------------------------------------------------------------

def test_ok_in_status_stops_attack(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")   # dismiss warn
    for _ in range(10):
        tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")   # start attack → STATUS
    assert tool.current_view == "STATUS"
    tool.on_key(ctx, "OK")   # stop
    assert not tool._running
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Render — must never raise in any state
# ---------------------------------------------------------------------------

def _render(tool, img_size=(320, 170)):
    img = Image.new("RGB", img_size)
    draw = ScaledDraw(img)
    tool.render(draw, img)


def test_render_warn_screen_does_not_raise(tool, ctx):
    tool.init(ctx)
    assert not tool._warning.acknowledged
    _render(tool)
    tool.deinit(ctx)


def test_render_config_screen_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    assert tool._warning.acknowledged
    assert tool.current_view == "CONFIG"
    _render(tool)
    tool.deinit(ctx)


def test_render_status_screen_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    for _ in range(10):
        tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    assert tool.current_view == "STATUS"
    _render(tool)
    tool.deinit(ctx)


def test_render_does_not_raise_after_deinit(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    _render(tool)


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    keys = {p.key for p in tool.cli_params}
    assert keys == {"bssid", "client", "count", "iface"}


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool._running = True
    events = []
    with unittest.mock.patch.object(tool, "_attack_worker") as mock_worker:
        tool.cli_run(ctx, {}, events.append, lambda: False)
    mock_worker.assert_not_called()
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_starts_attack_with_args(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.wifi_deauth.threading.Thread", _ImmediateThread)
    events = []
    with unittest.mock.patch.object(tool, "_attack_worker"):
        tool.cli_run(
            ctx,
            {"bssid": "AA:BB:CC:DD:EE:FF", "client": "11:22:33:44:55:66", "count": 5, "iface": "wlan1mon"},
            events.append,
            lambda: True,
        )
    assert tool._param_screen.values["bssid"] == "AA:BB:CC:DD:EE:FF"
    assert tool._param_screen.values["client"] == "11:22:33:44:55:66"
    assert tool._param_screen.values["count"] == 5
    assert tool._param_screen.values["iface"] == "wlan1mon"
    assert any(e["type"] == "result" for e in events)


def test_cli_run_reports_packet_progress(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.wifi_deauth.threading.Thread", _ImmediateThread)
    monkeypatch.setattr("tools.wifi.wifi_deauth.time.sleep", lambda s: None)

    def fake_attack() -> None:
        tool._packets = 3

    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        return call_count["n"] > 1

    events = []
    with unittest.mock.patch.object(tool, "_attack_worker", side_effect=fake_attack):
        tool.cli_run(ctx, {}, events.append, should_stop)

    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("packets: 3" in line for line in lines)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["packets"] == 3
