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
