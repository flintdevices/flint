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
    from tools.wifi.evil_twin import EvilTwinTool
    return EvilTwinTool()


def _render(tool, ctx):
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    return img


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("evil_twin")
    assert tool is not None
    assert tool.name
    assert tool.category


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


def test_render_scan_state_does_not_raise(tool, ctx):
    tool.init(ctx)
    _render(tool, ctx)
    tool.deinit(ctx)


def test_render_attack_state_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._nav_push("ATTACK")
    tool._view_tab = "ATTACK"
    _render(tool, ctx)
    tool.deinit(ctx)


def test_render_creds_state_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._nav_push("ATTACK")
    tool._view_tab = "CREDS"
    _render(tool, ctx)
    tool.deinit(ctx)


def test_on_key_back_from_scan_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_ok_with_no_aps_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._ap_list = []
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_ok_with_aps_launches_attack(tool, ctx):
    tool.init(ctx)
    tool._nav_push("SCAN")  # skip CONFIG — test focuses on SCAN→ATTACK transition
    tool._ap_list = [{"ssid": "TestNet", "bssid": "aa:bb:cc:dd:ee:ff", "channel": 6, "rssi": -60}]
    tool._scroll = 0
    tool.on_key(ctx, "OK")
    time.sleep(0.05)
    assert tool.current_view == "ATTACK" and tool._view_tab == "ATTACK"
    tool.deinit(ctx)


def test_on_key_up_down_scroll_scan(tool, ctx):
    tool.init(ctx)
    tool._nav_push("SCAN")  # skip CONFIG
    tool._ap_list = [
        {"ssid": f"Net{i}", "bssid": f"aa:bb:cc:dd:ee:{i:02x}", "channel": 1, "rssi": -70}
        for i in range(5)
    ]
    tool._scroll = 0
    tool.on_key(ctx, "DOWN")
    assert tool._scroll == 1
    tool.on_key(ctx, "UP")
    assert tool._scroll == 0
    tool.deinit(ctx)


def test_scroll_does_not_go_negative(tool, ctx):
    tool.init(ctx)
    tool._nav_push("SCAN")  # skip CONFIG
    tool._ap_list = [{"ssid": "X", "bssid": "aa:bb:cc:dd:ee:ff", "channel": 1, "rssi": -50}]
    tool._scroll = 0
    tool.on_key(ctx, "UP")
    assert tool._scroll == 0
    tool.deinit(ctx)


def test_key1_triggers_scan(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "KEY1")
    time.sleep(0.1)
    assert isinstance(tool._ap_list, list)
    tool.deinit(ctx)


def test_attack_stop_on_ok_in_attack_state(tool, ctx):
    tool.init(ctx)
    tool._nav_push("ATTACK")
    tool._view_tab = "ATTACK"
    tool._running = True
    tool.on_key(ctx, "OK")
    time.sleep(0.05)
    assert not tool._running
    tool.deinit(ctx)


def test_right_in_attack_switches_to_creds(tool, ctx):
    tool.init(ctx)
    tool._nav_push("ATTACK")
    tool._view_tab = "ATTACK"
    tool.on_key(ctx, "RIGHT")
    assert tool._view_tab == "CREDS"
    tool.deinit(ctx)


def test_left_in_creds_returns_to_attack(tool, ctx):
    tool.init(ctx)
    tool._nav_push("ATTACK")
    tool._view_tab = "CREDS"
    tool.on_key(ctx, "LEFT")
    assert tool._view_tab == "ATTACK"
    tool.deinit(ctx)


def test_assets_exist():
    from pathlib import Path
    assets = Path(__file__).parent.parent / "tools" / "wifi" / "assets"
    assert (assets / "hostapd_evil_twin.conf.tpl").exists()
    assert (assets / "dnsmasq_evil_twin.conf.tpl").exists()


def test_config_templates_have_placeholders():
    from pathlib import Path
    assets = Path(__file__).parent.parent / "tools" / "wifi" / "assets"
    hostapd = (assets / "hostapd_evil_twin.conf.tpl").read_text()
    dnsmasq = (assets / "dnsmasq_evil_twin.conf.tpl").read_text()
    assert "{iface}" in hostapd
    assert "{ssid}" in hostapd
    assert "{channel}" in hostapd
    assert "{iface}" in dnsmasq


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    keys = {p.key for p in tool.cli_params}
    assert keys == {"ssid", "bssid", "channel", "deauth_iface", "ap_iface"}


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool._running = True
    events = []
    with unittest.mock.patch.object(tool, "_attack_worker") as mock_worker:
        tool.cli_run(ctx, {}, events.append, lambda: False)
    mock_worker.assert_not_called()
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_starts_attack_with_args(tool, ctx):
    with unittest.mock.patch.object(tool, "_attack_worker"):
        tool.cli_run(
            ctx,
            {"ssid": "TargetNet", "bssid": "aa:bb:cc:dd:ee:ff", "channel": 11,
             "deauth_iface": "wlan0", "ap_iface": "wlan1"},
            lambda e: None,
            lambda: True,
        )
    assert tool._target == {"ssid": "TargetNet", "bssid": "aa:bb:cc:dd:ee:ff", "channel": 11}
    assert tool._deauth_iface == "wlan0"
    assert tool._ap_iface == "wlan1"


class _SyncThread:
    """Runs the target synchronously on .start() — deterministic thread stand-in."""

    def __init__(self, target=None, args=(), kwargs=None, daemon=None):
        self._target = target
        self._args = args
        self._kwargs = kwargs or {}

    def start(self) -> None:
        if self._target is not None:
            self._target(*self._args, **self._kwargs)


def test_cli_run_reports_captured_credentials(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.evil_twin.time.sleep", lambda s: None)
    monkeypatch.setattr("tools.wifi.evil_twin.threading.Thread", _SyncThread)

    def fake_worker():
        tool._credentials = [
            {"timestamp": "t", "ip": "10.0.66.5", "fields": {"password": "letmein"}},
        ]

    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        return call_count["n"] > 1  # let the loop run exactly once

    events = []
    with unittest.mock.patch.object(tool, "_attack_worker", side_effect=fake_worker):
        tool.cli_run(ctx, {}, events.append, should_stop)

    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("10.0.66.5" in line and "letmein" in line for line in lines)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["credentials"][0]["ip"] == "10.0.66.5"
