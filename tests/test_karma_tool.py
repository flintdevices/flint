import os
os.environ["FLINT_MOCK_HAL"] = "1"

import threading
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
    from tools.wifi.karma import KarmaTool
    return KarmaTool()


# ---------------------------------------------------------------------------
# Registry / contract
# ---------------------------------------------------------------------------

def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("karma")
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
# Render — must never raise in any state
# ---------------------------------------------------------------------------

def test_render_config_screen_does_not_raise(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_probes_screen_empty_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._nav_push("PROBES")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_probes_screen_with_data_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._nav_push("PROBES")
    tool._probes["HomeNetwork"] = 5
    tool._probes["CoffeeShop"] = 2
    tool._probes["iPhone_XYZ"] = 1
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_attack_screen_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._nav_push("PROBES")
    tool._nav_push("ATTACK")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_attack_screen_with_credentials_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._nav_push("PROBES")
    tool._nav_push("ATTACK")
    tool._credentials.append({"ip": "10.0.0.1", "fields": {"email": "a@b.com", "password": "secret"}})
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_creds_tab_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._nav_push("PROBES")
    tool._nav_push("ATTACK")
    tool._attack_tab = 1
    tool._credentials.append({"ip": "10.0.0.1", "fields": {"email": "a@b.com", "password": "x"}})
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# on_key — must not raise in any state
# ---------------------------------------------------------------------------

def test_on_key_back_from_config_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_key1_toggles_monitoring_flag(tool, ctx):
    import unittest.mock
    tool.init(ctx)
    tool._nav_push("PROBES")
    assert tool._monitoring is False
    # Patch wifi_monitor_mode and sniff_probes so the worker thread blocks
    # long enough for us to assert the intermediate state.
    barrier = threading.Event()
    def _noop_monitor(iface):
        return iface
    def _blocking_sniff(iface, cb, stop_flag):
        barrier.wait(timeout=2)
    with unittest.mock.patch.object(ctx.hal, "wifi_monitor_mode", _noop_monitor), \
         unittest.mock.patch.object(ctx.hal, "wifi_sniff_probes", _blocking_sniff):
        tool.on_key(ctx, "KEY1")
        time.sleep(0.02)  # let thread reach the barrier
        assert tool._monitoring is True
        tool.on_key(ctx, "KEY1")
        assert tool._monitoring is False
    barrier.set()
    tool.deinit(ctx)


def test_on_key_up_down_scroll_probes(tool, ctx):
    tool.init(ctx)
    tool._nav_push("PROBES")
    tool._probes["A"] = 3
    tool._probes["B"] = 2
    tool._probes["C"] = 1
    tool.on_key(ctx, "DOWN")
    assert tool._selected_idx == 1
    tool.on_key(ctx, "UP")
    assert tool._selected_idx == 0
    tool.deinit(ctx)


def test_on_key_up_does_not_go_below_zero(tool, ctx):
    tool.init(ctx)
    tool._nav_push("PROBES")
    tool.on_key(ctx, "UP")
    assert tool._selected_idx == 0
    tool.deinit(ctx)


def test_on_key_ok_in_attack_stops_ap(tool, ctx):
    tool.init(ctx)
    tool._nav_push("PROBES")
    tool._nav_push("ATTACK")
    tool._ap_running = True
    tool.on_key(ctx, "OK")
    assert tool._ap_running is False
    tool.deinit(ctx)


def test_on_key_left_right_cycles_attack_tab(tool, ctx):
    tool.init(ctx)
    tool._nav_push("PROBES")
    tool._nav_push("ATTACK")
    assert tool._attack_tab == 0
    tool.on_key(ctx, "RIGHT")
    assert tool._attack_tab == 1
    tool.on_key(ctx, "LEFT")
    assert tool._attack_tab == 0
    tool.deinit(ctx)


def test_on_key_back_from_attack_returns_to_probes(tool, ctx):
    tool.init(ctx)
    tool._nav_push("PROBES")
    tool._nav_push("ATTACK")
    tool.on_key(ctx, "BACK")
    assert tool.current_view == "PROBES"
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Probe recording
# ---------------------------------------------------------------------------

def test_on_probe_records_ssid_count(tool, ctx):
    tool.init(ctx)
    tool._on_probe("aa:bb:cc:dd:ee:ff", "TestNet", -70)
    tool._on_probe("aa:bb:cc:dd:ee:ff", "TestNet", -68)
    assert tool._probes.get("TestNet", 0) >= 2
    tool.deinit(ctx)


def test_on_probe_ignores_empty_ssid(tool, ctx):
    tool.init(ctx)
    tool._on_probe("aa:bb:cc:dd:ee:ff", "", -70)
    assert "" not in tool._probes
    tool.deinit(ctx)


def test_on_probe_ignores_broadcast(tool, ctx):
    tool.init(ctx)
    tool._on_probe("aa:bb:cc:dd:ee:ff", "Broadcast", -70)
    assert "Broadcast" not in tool._probes
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------

def test_portal_templates_loaded_from_assets():
    from tools.wifi.karma import _TEMPLATES, _ASSETS_DIR
    assert _ASSETS_DIR.is_dir(), f"assets dir missing: {_ASSETS_DIR}"
    assert len(_TEMPLATES) >= 1


def test_portal_template_keys_match_html_files():
    from tools.wifi.karma import _TEMPLATES, _ASSETS_DIR
    on_disk = {p.stem for p in _ASSETS_DIR.glob("*.html")}
    assert set(_TEMPLATES.keys()) == on_disk


# ---------------------------------------------------------------------------
# Credential capture
# ---------------------------------------------------------------------------

def test_capture_credential_appends_entry(tool, ctx):
    tool.init(ctx)
    tool._capture_credential("1.2.3.4", {"password": "hunter2"})
    assert len(tool._credentials) == 1
    assert tool._credentials[0]["ip"] == "1.2.3.4"
    assert tool._credentials[0]["fields"]["password"] == "hunter2"
    tool.deinit(ctx)


def test_capture_credential_stores_timestamp(tool, ctx):
    tool.init(ctx)
    tool._capture_credential("1.2.3.4", {"email": "x@y.com"})
    assert "timestamp" in tool._credentials[0]
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

class _ImmediateThread:
    """Runs the target synchronously in the caller's thread — avoids races
    between the test assertions and a real daemon thread's scheduling."""

    def __init__(self, target=None, args=(), kwargs=None, daemon=None):
        self._target = target
        self._args = args
        self._kwargs = kwargs or {}

    def start(self) -> None:
        self._target(*self._args, **self._kwargs)


def test_cli_params_declared(tool):
    keys = {p.key for p in tool.cli_params}
    assert keys == {"iface", "template", "ssid"}


def test_cli_run_rejects_when_monitoring_already_running(tool, ctx):
    tool._monitoring = True
    events = []
    with unittest.mock.patch.object(tool, "_toggle_monitoring") as mock_toggle:
        tool.cli_run(ctx, {}, events.append, lambda: False)
    mock_toggle.assert_not_called()
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_rejects_when_ap_already_running(tool, ctx):
    tool._ap_running = True
    events = []
    with unittest.mock.patch.object(tool, "_toggle_monitoring") as mock_toggle:
        tool.cli_run(ctx, {}, events.append, lambda: False)
    mock_toggle.assert_not_called()
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_monitors_probes_when_no_ssid_given(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.karma.time.sleep", lambda s: None)
    events = []
    tool.cli_run(ctx, {"iface": "wlan0"}, events.append, lambda: True)
    assert tool._iface == "wlan0"
    assert not tool._monitoring
    results = [e["data"] for e in events if e["type"] == "result"]
    assert results
    assert "probes" in results[0]
    tool.deinit(ctx)


def test_cli_run_launches_ap_with_target_ssid(tool, ctx, monkeypatch):
    captured: dict = {}

    def fake_start_ap(ssid: str) -> None:
        captured["ssid"] = ssid
        tool._ap_running = True

    monkeypatch.setattr(tool, "_start_ap", fake_start_ap)
    monkeypatch.setattr("tools.wifi.karma.threading.Thread", _ImmediateThread)
    stop_mock = unittest.mock.Mock()
    monkeypatch.setattr(tool, "_stop_ap", stop_mock)

    events = []
    tool.cli_run(
        ctx,
        {"iface": "wlan1", "template": tool._template, "ssid": "TestNet"},
        events.append,
        lambda: True,
    )

    assert captured["ssid"] == "TestNet"
    assert tool._iface == "wlan1"
    stop_mock.assert_called_once()
    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("launching AP" in line for line in lines)
    results = [e["data"] for e in events if e["type"] == "result"]
    assert results
    assert results[0]["ssid"] == "TestNet"
    tool.deinit(ctx)


def test_cli_run_reports_captured_credentials(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.karma.time.sleep", lambda s: None)
    monkeypatch.setattr("tools.wifi.karma.threading.Thread", _ImmediateThread)

    def fake_start_ap(ssid: str) -> None:
        tool._ap_running = True
        tool._credentials.append({"ip": "10.0.0.5", "fields": {"password": "hunter2"}})

    monkeypatch.setattr(tool, "_start_ap", fake_start_ap)
    monkeypatch.setattr(tool, "_stop_ap", lambda: setattr(tool, "_ap_running", False))

    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        return call_count["n"] > 1

    events = []
    tool.cli_run(ctx, {"ssid": "TestNet"}, events.append, should_stop)

    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("10.0.0.5" in line and "hunter2" in line for line in lines)
    tool.deinit(ctx)
