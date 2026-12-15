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


def test_windowed_sweep_stops_hopping_after_max_channel_changes(tmp_path, monkeypatch):
    """A 2026-12-14 cpz hardware run reproduced a nexutil channel timeout with
    no kernel -110/SDIO evidence at all, and a follow-up status query hung
    too (full firmware command-path wedge, not a slow chanspec call). Fewer
    chanspec IOCTLs per sweep lowers how often a session can hit this
    intermittent firmware wedge (see ADR-0040 amendment); it cannot recover
    from the wedge once it happens.
    """
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))
    import tools.wifi._iface as iface_mod

    monkeypatch.setattr(iface_mod, "_POST_CAPTURE_SETTLE_S", 0.0, raising=False)
    monkeypatch.setattr(iface_mod, "_MAX_CHANNEL_CHANGES_PER_SWEEP", 2, raising=False)
    ctx = _FakeCtx(nexmon_fw_active=True)
    events = []
    ctx.hal.capture_events = events
    original_set_channel = ctx.hal.wifi_nexmon_set_channel

    def set_channel(channel):
        original_set_channel(channel)
        events.append(("channel", channel))

    ctx.hal.wifi_nexmon_set_channel = set_channel

    windows_seen = [0]
    stopped = [False]

    from contextlib import contextmanager

    orig_capture_session = ctx.hal.wifi_beacon_capture_session

    @contextmanager
    def counting_capture_session(interface, on_beacon_cb, stop_flag_cb):
        with orig_capture_session(interface, on_beacon_cb, stop_flag_cb) as capture:
            yield capture
            windows_seen[0] += 1
            if windows_seen[0] >= 5:
                stopped[0] = True

    ctx.hal.wifi_beacon_capture_session = counting_capture_session

    iface_mod.run_onboard_channel_sweep(
        ctx, "wlan0", lambda _beacon: None, lambda: stopped[0], lambda _exc: None
    )

    assert ctx.hal.channel_calls == [1, 6]
    assert windows_seen[0] == 5
    # Every window after the cap keeps listening on the last channel set (6),
    # with no further ("channel", ...) events.
    channel_events = [e for e in events if e[0] == "channel"]
    assert channel_events == [("channel", 1), ("channel", 6)]


def test_windowed_sweep_caps_ui_fps_while_running_and_restores_after(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))
    import tools.wifi._iface as iface_mod

    monkeypatch.setattr(iface_mod, "_POST_CAPTURE_SETTLE_S", 0.0, raising=False)
    ctx = _FakeCtx(nexmon_fw_active=True)
    cap_during_beacon = []
    stopped = [False]

    def on_beacon(_beacon):
        cap_during_beacon.append(ctx.ui_fps_cap)
        stopped[0] = True

    assert ctx.ui_fps_cap is None
    iface_mod.run_onboard_channel_sweep(ctx, "wlan0", on_beacon, lambda: stopped[0], lambda _exc: None)

    assert cap_during_beacon == [iface_mod._ONBOARD_SWEEP_UI_FPS]
    assert ctx.ui_fps_cap is None


def test_windowed_sweep_restores_ui_fps_cap_on_channel_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))
    import tools.wifi._iface as iface_mod

    ctx = _FakeCtx(nexmon_fw_active=True)

    def set_channel(_channel):
        raise FlintHWUnavailableError("nexutil channel timed out")

    ctx.hal.wifi_nexmon_set_channel = set_channel
    iface_mod.run_onboard_channel_sweep(ctx, "wlan0", lambda _b: None, lambda: False, lambda _exc: None)

    assert ctx.ui_fps_cap is None
