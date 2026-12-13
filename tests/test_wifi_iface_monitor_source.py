from __future__ import annotations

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


class _FakeCtx:
    def __init__(self, **kw):
        self.hal = _FakeHal(**kw)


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


def test_channel_hop_is_noop_on_dongle_path(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="dongle"))
    from tools.wifi._iface import start_onboard_channel_hop

    ctx = _FakeCtx(monitor_iface="wlan1")
    stop = start_onboard_channel_hop(ctx, lambda _exc: None)
    stop()
    assert ctx.hal.channel_calls == []


def test_channel_hop_cycles_channels_on_onboard_path(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))
    import tools.wifi._iface as iface_mod

    monkeypatch.setattr(iface_mod, "_HOP_INTERVAL_S", 0.01)
    monkeypatch.setattr(iface_mod, "_POST_HOP_SETTLE_S", 0.0)

    ctx = _FakeCtx(nexmon_fw_active=True)
    stop = iface_mod.start_onboard_channel_hop(ctx, lambda _exc: None)
    # Let the loop run through at least one full cycle before stopping.
    import time
    time.sleep(0.05)
    stop()

    assert ctx.hal.channel_calls, "expected at least one channel set"
    assert set(ctx.hal.channel_calls).issubset(set(iface_mod._HOP_CHANNELS))


def test_channel_hop_reports_failure_and_stops(tmp_path, monkeypatch):
    """A failed channel set is reported once instead of being swallowed."""
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))
    import tools.wifi._iface as iface_mod

    monkeypatch.setattr(iface_mod, "_HOP_INTERVAL_S", 0.01)
    monkeypatch.setattr(iface_mod, "_POST_HOP_SETTLE_S", 0.0)

    ctx = _FakeCtx(nexmon_fw_active=True)
    errors = []

    def flaky_set_channel(channel):
        ctx.hal.channel_calls.append(channel)
        raise FlintHWUnavailableError("nexutil channel timed out")

    ctx.hal.wifi_nexmon_set_channel = flaky_set_channel

    stop = iface_mod.start_onboard_channel_hop(ctx, errors.append)
    import time
    time.sleep(0.05)
    stop()

    assert len(ctx.hal.channel_calls) == 1
    assert len(errors) == 1
    assert str(errors[0]) == "nexutil channel timed out"
