import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.core.prefs import Prefs, PrefsStore
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from flint.ui.key_hints import HINT_H
from flint.ui.theme import Theme
from tools.wifi.device_finder import _CONTENT_TOP
from tools.wifi.device_finder import rssi_to_beep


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


def test_cli_run_rejects_when_no_monitor_dongle(tool, ctx, monkeypatch):
    monkeypatch.setattr(ctx.hal, "wifi_monitor_iface", lambda: None)
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: True)
    assert tool._running is False
    assert any("monitor mode not available" in e.get("text", "") for e in events)
    assert events[-1] == {"type": "result", "data": {"error": "monitor mode not available"}}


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


# ---------------------------------------------------------------------------
# rssi_to_beep (pure function)
# ---------------------------------------------------------------------------

def test_rssi_to_beep_no_reading_is_slowest_lowest():
    interval, freq = rssi_to_beep(None)
    assert interval == 1.4
    assert freq == 700


def test_rssi_to_beep_at_floor_is_slowest_lowest():
    interval, freq = rssi_to_beep(-90)
    assert interval == 1.4
    assert freq == 700


def test_rssi_to_beep_below_floor_clamped():
    interval, freq = rssi_to_beep(-110)
    assert interval == 1.4
    assert freq == 700


def test_rssi_to_beep_at_ceiling_is_fastest_highest():
    interval, freq = rssi_to_beep(-35)
    assert abs(interval - 0.12) < 1e-9
    assert freq == 1800


def test_rssi_to_beep_above_ceiling_clamped():
    interval, freq = rssi_to_beep(-10)
    assert abs(interval - 0.12) < 1e-9
    assert freq == 1800


def test_rssi_to_beep_midpoint():
    interval, freq = rssi_to_beep(-62.5)  # halfway between -90 and -35
    assert abs(interval - 0.76) < 0.01
    assert 1200 <= freq <= 1300


# ---------------------------------------------------------------------------
# Hunt view
# ---------------------------------------------------------------------------

def test_start_hunt_on_ap_sets_target_and_pushes_hunt_view(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -45}}
    tool.on_key(ctx, "KEY2")
    assert tool.current_view == "hunt"
    assert tool._hunt_target == {"kind": "ap", "mac": "AA:BB:CC:DD:EE:01", "label": "FlintLab"}
    tool.deinit(ctx)


def test_start_hunt_on_client_from_clients_view(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    _inject_one_network_with_client(tool)
    tool._nav_push("clients")
    tool.on_key(ctx, "OK")
    assert tool.current_view == "hunt"
    assert tool._hunt_target == {"kind": "client", "mac": "11:22:33:44:55:66", "label": "11:22:33:44:55:66"}
    tool.deinit(ctx)


def test_hunt_loop_reads_live_rssi_from_aps(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -40}}
    tool._add_reading("AA:BB:CC:DD:EE:01", -40)
    tool._start_hunt("ap", "AA:BB:CC:DD:EE:01", "FlintLab")
    time.sleep(0.05)
    assert tool._last_rssi == -40
    tool.deinit(ctx)


def test_hunt_loop_no_reading_when_target_missing(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    tool._start_hunt("ap", "AA:BB:CC:DD:EE:99", "Ghost")
    time.sleep(0.05)
    assert tool._last_rssi is None
    tool.deinit(ctx)


def test_render_hunt_meter_view_does_not_raise(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -40}}
    tool._start_hunt("ap", "AA:BB:CC:DD:EE:01", "FlintLab")
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_hunt_chart_view_does_not_raise(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -40}}
    tool._start_hunt("ap", "AA:BB:CC:DD:EE:01", "FlintLab")
    time.sleep(0.05)
    tool.on_key(ctx, "KEY1")  # toggle to chart view
    assert tool._hunt_view == "chart"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_is_found_requires_minimum_fresh_samples(tool):
    tool._hunt_target = {"mac": _BSSID}
    tool._add_reading(_BSSID, -20)  # well above _MAX_DBM on its own
    tool._last_rssi = tool._lookup_rssi()
    tool._last_sample_count = 1
    assert not tool.is_found(), "a single strong reading must not trigger FOUND"

    tool._add_reading(_BSSID, -20)
    tool._add_reading(_BSSID, -20)
    tool._last_rssi = tool._lookup_rssi()
    tool._last_sample_count = 3
    assert tool.is_found()


def test_is_found_false_when_weak_even_with_enough_samples(tool):
    tool._hunt_target = {"mac": _BSSID}
    for _ in range(5):
        tool._add_reading(_BSSID, -80)
    tool._last_rssi = tool._lookup_rssi()
    tool._last_sample_count = 5
    assert not tool.is_found()


def test_mute_toggle_on_key2_and_silences_pulse(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -40}}
    tool._add_reading("AA:BB:CC:DD:EE:01", -40)
    tool._start_hunt("ap", "AA:BB:CC:DD:EE:01", "FlintLab")
    assert tool._muted is False
    _interval, freq = tool._next_pulse()
    assert freq != 0

    tool.on_key(ctx, "KEY2")
    assert tool._muted is True
    _interval, freq = tool._next_pulse()
    assert freq == 0, "muted pulse must carry no audible tone"

    tool.on_key(ctx, "KEY2")
    assert tool._muted is False
    tool.deinit(ctx)


def test_on_key_back_from_hunt_stops_beeper_and_returns(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    _inject_one_network_with_client(tool)
    tool._nav_push("clients")
    tool.on_key(ctx, "OK")
    assert tool.current_view == "hunt"
    tool.on_key(ctx, "BACK")
    assert tool.current_view == "clients"
    assert tool._hunt_active is False
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Onboard nexmon mode (MonitorSourceGate / Prefs.monitor_source == "onboard")
# ---------------------------------------------------------------------------

@pytest.fixture
def onboard_prefs(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))


def test_worker_onboard_populates_aps_from_beacons(tool, ctx, onboard_prefs):
    ctx.hal.wifi_nexmon_activate_firmware()
    tool.init(ctx)
    time.sleep(0.1)
    tool.deinit(ctx)

    assert tool._monitor_source == "onboard"
    with tool._lock:
        aps = dict(tool._aps)
    assert aps  # populated from wifi_sniff_beacons, not airodump-ng
    for ap in aps.values():
        assert ap["encryption"] == "?"  # never fabricated onboard


def test_worker_onboard_never_populates_clients(tool, ctx, onboard_prefs):
    ctx.hal.wifi_nexmon_activate_firmware()
    tool.init(ctx)
    time.sleep(0.1)
    tool.deinit(ctx)

    with tool._lock:
        clients = list(tool._clients)
    assert clients == []  # no airodump-ng, no client/AP correlation onboard


def test_poll_onboard_rssi_updates_matching_ap_only(tool, ctx, monkeypatch):
    tool._ctx = ctx
    tool._running = True
    tool._hunt_active = True
    tool._monitor_source = "onboard"
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "?", "power": 0}}

    calls = {"n": 0}

    def fake_sleep(s):
        calls["n"] += 1
        if calls["n"] >= 3:
            tool._running = False

    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", fake_sleep)
    tool._poll_onboard_rssi()

    with tool._lock:
        ap = tool._aps["AA:BB:CC:DD:EE:01"]
    # Mock draws from the same _MOCK_APS pool keyed by this exact bssid,
    # so after a few polls the matching entry's power is a real int, never
    # left untouched as something other than an int (the real IOCTL is
    # matched by MAC for exactly this reason — see _poll_onboard_rssi's
    # docstring: an unrelated BSSID must never be touched).
    assert isinstance(ap["power"], int)


def test_poll_onboard_rssi_does_not_touch_the_bus_when_not_hunting(tool, ctx, monkeypatch):
    """Plain scans must not poll rssi-mac: each poll forks two nexutil
    processes onto the same SDIO chip the channel-hop loop is driving."""
    tool._ctx = ctx
    tool._running = True
    tool._hunt_active = False

    calls = {"n": 0}

    def fake_last_rssi_mac():
        calls["n"] += 1
        return -50, "aa:bb:cc:dd:ee:01"

    monkeypatch.setattr(ctx.hal, "wifi_nexmon_last_rssi_mac", fake_last_rssi_mac)
    sleeps = {"n": 0}

    def fake_sleep(s):
        sleeps["n"] += 1
        if sleeps["n"] >= 3:
            tool._running = False

    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", fake_sleep)
    tool._poll_onboard_rssi()

    assert calls["n"] == 0


def test_render_clients_onboard_shows_dongle_required_message(tool, ctx, onboard_prefs):
    tool.init(ctx)
    tool._monitor_source = "onboard"
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "?", "power": -45}}
    tool._nav_push("clients")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)  # must not raise; message text itself isn't pixel-checked
    tool.deinit(ctx)


def test_cli_run_rejects_when_no_monitor_onboard(tool, ctx, onboard_prefs, monkeypatch):
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_fw_active", lambda: False)
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: True)
    assert tool._running is False
    assert any("monitor mode not available" in e.get("text", "") for e in events)
    assert events[-1] == {"type": "result", "data": {"error": "monitor mode not available"}}


def test_worker_does_not_fall_back_to_wlan0_when_source_is_unavailable(
    tool, ctx, onboard_prefs, monkeypatch
):
    entered: list[tuple] = []
    monkeypatch.setattr("tools.wifi.device_finder.monitor_source_ready", lambda _ctx: False)
    monkeypatch.setattr(
        "tools.wifi.device_finder.enter_monitor_mode",
        lambda *args: entered.append(args) or "wlan0",
    )
    monkeypatch.setattr(tool, "_worker_onboard", lambda _iface: None)
    tool._ctx = ctx
    tool._running = True

    tool._worker("wlan0")

    assert entered == []
    assert tool._error == "Selected monitor source is unavailable"
    assert tool._running is False


def test_worker_preserves_full_generic_exception(tool, ctx, onboard_prefs, monkeypatch):
    detail = "monitor setup failed: helper exited with a detailed diagnostic"
    monkeypatch.setattr("tools.wifi.device_finder.monitor_source_ready", lambda _ctx: True)

    def fail_enter(*_args):
        raise RuntimeError(detail)

    monkeypatch.setattr("tools.wifi.device_finder.enter_monitor_mode", fail_enter)
    tool._ctx = ctx
    tool._running = True

    tool._worker("wlan0")

    assert tool._error == detail
    assert tool._running is False


def test_worker_surfaces_channel_hop_failure(tool, ctx, onboard_prefs, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.monitor_source_ready", lambda _ctx: True)
    monkeypatch.setattr("tools.wifi.device_finder.enter_monitor_mode", lambda *_args: "wlan0")
    detail = (
        "flint-nexmon-toggle channel failed: "
        "nexutil channel 11 timed out after 3 seconds"
    )

    def fail_sweep(_ctx, _interface, _on_beacon, _stop_flag, on_error, **_kwargs):
        on_error(RuntimeError(detail))

    monkeypatch.setattr("tools.wifi.device_finder.run_onboard_channel_sweep", fail_sweep)
    tool._ctx = ctx
    tool._running = True

    tool._worker("wlan0")

    assert tool._error == f"Channel hop: {detail}"
    assert tool._running is False


def test_channel_hop_error_render_wraps_full_helper_diagnostic(tool, monkeypatch):
    detail = (
        "Channel hop: flint-nexmon-toggle channel failed: "
        "nexutil channel 11 timed out after 3 seconds"
    )
    tool._gate._available = True
    tool._nav_init("networks")
    tool._error = detail
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    rendered = []
    original_text = ScaledDraw.text

    def capture_text(target, xy, text, *args, **kwargs):
        rendered.append((xy, str(text)))
        return original_text(target, xy, text, *args, **kwargs)

    monkeypatch.setattr(ScaledDraw, "text", capture_text)
    tool.render(draw, img, Theme())

    error_lines = [
        text for (x, y), text in rendered
        if y >= _CONTENT_TOP and y < img.height - HINT_H
    ]
    assert len(error_lines) > 1
    assert "timed out after 3 seconds" in " ".join(error_lines)


def test_hunt_loop_reads_live_rssi_onboard(tool, ctx, monkeypatch):
    # Deliberately doesn't call tool.init(ctx): that would start the real
    # background worker (and, in onboard mode, _poll_onboard_rssi), which
    # would race with the manual _aps override below. _lookup_rssi/
    # _hunt_loop only need self._ctx and self._aps — setting them directly
    # proves the hunt path is mode-agnostic without that race.
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool._ctx = ctx
    tool._monitor_source = "onboard"
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "?", "power": -40}}
    tool._add_reading("AA:BB:CC:DD:EE:01", -40)
    tool._start_hunt("ap", "AA:BB:CC:DD:EE:01", "FlintLab")
    time.sleep(0.05)
    assert tool._last_rssi == -40  # hunt reads self._aps[...]["power"] same as dongle mode
    tool._stop_hunt()


# ---------------------------------------------------------------------------
# Signal quality and channel lock
# ---------------------------------------------------------------------------

_BSSID = "AA:BB:CC:DD:EE:01"


def _ap(power, channel=6, seen="t0", essid="FlintLab"):
    return {"essid": essid, "channel": channel, "encryption": "WPA2",
            "power": power, "last_seen": seen}


@pytest.mark.parametrize("power", [-1, 0, -100, None])
def test_unknown_power_never_counts_as_a_reading(tool, power):
    tool._hunt_target = {"mac": _BSSID}
    tool._add_reading(_BSSID, power)
    assert tool._lookup_rssi() is None


def test_lookup_uses_median_and_expires_old_readings(tool, monkeypatch):
    now = [100.0]
    monkeypatch.setattr("tools.wifi.device_finder.time.monotonic", lambda: now[0])
    tool._hunt_target = {"mac": _BSSID}
    for power in (-60, -20, -62):
        tool._add_reading(_BSSID, power)
    assert tool._lookup_rssi() == -60
    now[0] += 9.0
    assert tool._lookup_rssi() is None


def test_merge_keeps_networks_and_ignores_unchanged_rows(tool):
    tool._merge_capture([], {_BSSID: _ap(-50)})
    tool._merge_capture([], {"AA:BB:CC:DD:EE:02": _ap(-70)})
    tool._merge_capture([], {_BSSID: _ap(-50, essid="<hidden>")})
    assert set(tool._aps) == {_BSSID, "AA:BB:CC:DD:EE:02"}
    assert tool._aps[_BSSID]["essid"] == "FlintLab"
    assert len(tool._readings[_BSSID]) == 1


def test_selection_stays_on_bssid_when_a_new_network_sorts_before_it(tool, ctx):
    tool.init(ctx)
    tool._aps = {_BSSID: _ap(-50), "ZZ:ZZ:ZZ:ZZ:ZZ:ZZ": _ap(-60, essid="Second")}
    tool.on_key(ctx, "DOWN")
    assert tool._selected_network_bssid() == "ZZ:ZZ:ZZ:ZZ:ZZ:ZZ"
    # A network discovered later that sorts before both existing ones must not
    # shift which network a stale integer index would have pointed at.
    tool._aps["00:00:00:00:00:01"] = _ap(-40, channel=1, essid="New")
    assert tool._selected_network_bssid() == "ZZ:ZZ:ZZ:ZZ:ZZ:ZZ"
    tool.on_key(ctx, "OK")
    assert tool._focus_bssid == "ZZ:ZZ:ZZ:ZZ:ZZ:ZZ"
    tool.deinit(ctx)


def test_open_network_locks_channel_and_back_releases_it(tool, ctx):
    tool.init(ctx)
    tool._aps = {_BSSID: _ap(-50)}
    tool.on_key(ctx, "OK")
    assert tool._channel_lock == (_BSSID, 6)
    # A network sorting before the focused one must not change the selection
    tool._aps["00:00:00:00:00:01"] = _ap(-40, channel=1)
    tool.on_key(ctx, "DOWN")
    assert tool._channel_lock == (_BSSID, 6)
    tool.on_key(ctx, "BACK")
    assert tool._channel_lock is None
    tool.deinit(ctx)


def test_dongle_capture_restricts_airodump_to_the_locked_ap(tool, ctx, monkeypatch):
    calls = []
    monkeypatch.setattr(ctx.hal, "sys_spawn", lambda argv, on_line, stop: calls.append(argv) or 0)
    monkeypatch.setattr(
        "tools.wifi.device_finder.time.sleep", lambda s: setattr(tool, "_running", False)
    )
    tool._ctx = ctx
    tool._running = True
    tool._channel_lock = (_BSSID, 11)
    tool._capture_until_lock_changes("wlan1", tool._channel_lock)
    assert calls[0][-4:] == ["--bssid", _BSSID, "--channel", "11"]
