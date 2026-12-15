from __future__ import annotations

from contextlib import contextmanager

import pytest

from flint.core.errors import FlintHWUnavailableError
from flint.core.prefs import Prefs, PrefsStore


class _FakeHal:
    def __init__(self, monitor_iface=None, nexmon_fw_active=False):
        self._monitor_iface = monitor_iface
        self._nexmon_fw_active = nexmon_fw_active
        self.swapped_on = False
        self.disabled_iface = None
        self.monitor_mode_calls = []
        self.channel_calls = []
        self.capture_events = []

    def wifi_monitor_iface(self):
        return self._monitor_iface

    def wifi_monitor_mode(self, iface):
        self.monitor_mode_calls.append(iface)
        return f"{iface}mon"

    def wifi_disable_monitor_mode(self, iface):
        self.disabled_iface = iface

    def wifi_nexmon_fw_active(self):
        return self._nexmon_fw_active

    def wifi_nexmon_swap(self, enable):
        if enable and not self._nexmon_fw_active:
            raise FlintHWUnavailableError("nexmon firmware not active")
        self.swapped_on = enable

    def wifi_nexmon_set_channel(self, channel):
        self.channel_calls.append(channel)

    @contextmanager
    def wifi_beacon_capture_session(self, interface, on_beacon, stop_flag):
        self.capture_events.append(("open", interface))

        def capture(timeout):
            self.capture_events.append(("sniff", timeout))
            on_beacon({"ssid": "Test", "bssid": "aa:bb:cc:dd:ee:ff", "channel": 1, "rssi": -40})

        try:
            yield capture
        finally:
            self.capture_events.append(("close", interface))


class _FakeCtx:
    def __init__(self, **kw):
        self.hal = _FakeHal(**kw)
        self.ui_fps_cap = None


def test_enter_monitor_mode_dongle_path(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="dongle"))
    from tools.wifi._iface import enter_monitor_mode

    ctx = _FakeCtx(monitor_iface="wlan1")
    iface = enter_monitor_mode(ctx, "wlan0")
    assert iface == "wlan1mon"
    assert ctx.hal.monitor_mode_calls == ["wlan1"]


def test_enter_monitor_mode_dongle_path_falls_back_without_hal_pick(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="dongle"))
    from tools.wifi._iface import enter_monitor_mode

    ctx = _FakeCtx(monitor_iface=None)
    iface = enter_monitor_mode(ctx, "wlan0")
    assert iface == "wlan0mon"
    assert ctx.hal.monitor_mode_calls == ["wlan0"]


def test_enter_monitor_mode_onboard_path(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))
    from tools.wifi._iface import enter_monitor_mode

    ctx = _FakeCtx(nexmon_fw_active=True)
    iface = enter_monitor_mode(ctx, "wlan0")
    assert iface == "wlan0"
    assert ctx.hal.swapped_on is True


def test_enter_monitor_mode_onboard_path_raises_when_firmware_not_active(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))
    from tools.wifi._iface import enter_monitor_mode

    ctx = _FakeCtx(nexmon_fw_active=False)
    with pytest.raises(FlintHWUnavailableError):
        enter_monitor_mode(ctx, "wlan0")
    assert ctx.hal.swapped_on is False


def test_exit_monitor_mode_dongle_path(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="dongle"))
    from tools.wifi._iface import exit_monitor_mode

    ctx = _FakeCtx()
    exit_monitor_mode(ctx, "wlan1mon")
    assert ctx.hal.disabled_iface == "wlan1mon"


def test_monitor_source_ready_dongle_path(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="dongle"))
    from tools.wifi._iface import monitor_source_ready

    assert monitor_source_ready(_FakeCtx(monitor_iface="wlan1")) is True
    assert monitor_source_ready(_FakeCtx(monitor_iface=None)) is False


def test_monitor_source_ready_onboard_path(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))
    from tools.wifi._iface import monitor_source_ready

    assert monitor_source_ready(_FakeCtx(nexmon_fw_active=True)) is True
    assert monitor_source_ready(_FakeCtx(nexmon_fw_active=False)) is False


def test_exit_monitor_mode_onboard_path(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))
    from tools.wifi._iface import exit_monitor_mode

    ctx = _FakeCtx(nexmon_fw_active=True)
    ctx.hal.swapped_on = True
    exit_monitor_mode(ctx, "wlan0")
    assert ctx.hal.swapped_on is False
    assert ctx.hal.disabled_iface is None


def test_windowed_sweep_closes_capture_session_before_each_channel_hop(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))
    import tools.wifi._iface as iface_mod

    monkeypatch.setattr(iface_mod, "_POST_CAPTURE_SETTLE_S", 0.0, raising=False)
    ctx = _FakeCtx(nexmon_fw_active=True)
    events = []
    ctx.hal.capture_events = events
    stopped = [False]
    beacons_seen = [0]

    def on_beacon(_beacon):
        beacons_seen[0] += 1
        if beacons_seen[0] >= 3:
            stopped[0] = True

    original_set_channel = ctx.hal.wifi_nexmon_set_channel

    def set_channel(channel):
        original_set_channel(channel)
        events.append(("channel", channel))

    ctx.hal.wifi_nexmon_set_channel = set_channel
    iface_mod.run_onboard_channel_sweep(
        ctx,
        "wlan0",
        on_beacon,
        lambda: stopped[0],
        lambda _exc: None,
    )

    assert events == [
        ("channel", 1), ("open", "wlan0"), ("sniff", 2.0), ("close", "wlan0"),
        ("channel", 6), ("open", "wlan0"), ("sniff", 2.0), ("close", "wlan0"),
        ("channel", 11), ("open", "wlan0"), ("sniff", 2.0), ("close", "wlan0"),
    ]


def test_windowed_sweep_reports_channel_failure_and_stops(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))
    import tools.wifi._iface as iface_mod

    monkeypatch.setattr(iface_mod, "_POST_CAPTURE_SETTLE_S", 0.0, raising=False)
    ctx = _FakeCtx(nexmon_fw_active=True)
    errors = []
    events = []
    ctx.hal.capture_events = events

    def set_channel(channel):
        ctx.hal.channel_calls.append(channel)
        events.append(("channel", channel))
        if channel == 6:
            raise FlintHWUnavailableError("nexutil channel timed out")

    ctx.hal.wifi_nexmon_set_channel = set_channel
    iface_mod.run_onboard_channel_sweep(
        ctx,
        "wlan0",
        lambda _beacon: None,
        lambda: False,
        errors.append,
    )

    assert ctx.hal.channel_calls == [1, 6]
    assert events == [
        ("channel", 1),
        ("open", "wlan0"),
        ("sniff", 2.0),
        ("close", "wlan0"),
        ("channel", 6),
    ]
    assert [str(error) for error in errors] == ["nexutil channel timed out"]


def test_windowed_sweep_finishes_settle_then_stops_before_next_channel(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))
    import tools.wifi._iface as iface_mod

    monkeypatch.setattr(iface_mod, "_POST_CAPTURE_SETTLE_S", 1.0, raising=False)
    ctx = _FakeCtx(nexmon_fw_active=True)
    events = []
    ctx.hal.capture_events = events
    stopped = [False]
    sleeps = []
    original_set_channel = ctx.hal.wifi_nexmon_set_channel

    def set_channel(channel):
        original_set_channel(channel)
        events.append(("channel", channel))

    ctx.hal.wifi_nexmon_set_channel = set_channel

    def stop_after_first_settle_sleep(seconds):
        sleeps.append(seconds)
        stopped[0] = True

    monkeypatch.setattr(iface_mod.time, "sleep", stop_after_first_settle_sleep)
    iface_mod.run_onboard_channel_sweep(
        ctx,
        "wlan0",
        lambda _beacon: None,
        lambda: stopped[0],
        lambda _exc: None,
    )

    assert ctx.hal.channel_calls == [1]
    assert sleeps == [1.0]
    assert events == [
        ("channel", 1),
        ("open", "wlan0"),
        ("sniff", 2.0),
        ("close", "wlan0"),
    ]
