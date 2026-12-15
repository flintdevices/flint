from __future__ import annotations

import time

from flint.core.prefs import Prefs, PrefsStore


def _wait_for(predicate, timeout=1.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


class _FakeHal:
    def __init__(self, monitor_iface=None, nexmon_fw_active=False):
        self._monitor_iface = monitor_iface
        self._nexmon_fw_active = nexmon_fw_active

    def wifi_monitor_iface(self):
        return self._monitor_iface

    def wifi_nexmon_fw_active(self):
        return self._nexmon_fw_active


class _FakeCtx:
    def __init__(self, **kw):
        self.hal = _FakeHal(**kw)


def test_dongle_pref_checks_dongle_presence(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="dongle"))
    from flint.ui.monitor_source_gate import MonitorSourceGate

    gate = MonitorSourceGate()
    gate.check(_FakeCtx(monitor_iface="wlan1", nexmon_fw_active=False))
    assert _wait_for(lambda: gate.blocked is False)


def test_dongle_pref_ignores_nexmon_firmware(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="dongle"))
    from flint.ui.monitor_source_gate import MonitorSourceGate

    gate = MonitorSourceGate()
    gate.check(_FakeCtx(monitor_iface=None, nexmon_fw_active=True))
    assert _wait_for(lambda: gate._available is False)
    assert gate.blocked is True


def test_dongle_gate_reports_available_onboard_alternative(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="dongle"))
    from flint.ui.monitor_source_gate import MonitorSourceGate

    gate = MonitorSourceGate()
    gate.check(_FakeCtx(monitor_iface=None, nexmon_fw_active=True))

    assert _wait_for(lambda: gate._available is False and gate.alternate_available)
    assert gate.blocked is True
    assert PrefsStore.load().monitor_source == "dongle"


def test_dongle_gate_checks_alternative_even_if_selected_probe_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="dongle"))
    from flint.ui.monitor_source_gate import MonitorSourceGate

    class BrokenDongleHal(_FakeHal):
        def wifi_monitor_iface(self):
            raise RuntimeError("iw unavailable")

    class BrokenDongleCtx:
        hal = BrokenDongleHal(monitor_iface=None, nexmon_fw_active=True)

    gate = MonitorSourceGate()
    gate.check(BrokenDongleCtx())

    assert _wait_for(lambda: gate._available is False and gate._checking is False)
    assert gate.alternate_available is True
    assert gate.blocked is True


def test_onboard_gate_reports_available_dongle_alternative(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))
    from flint.ui.monitor_source_gate import MonitorSourceGate

    gate = MonitorSourceGate()
    gate.check(_FakeCtx(monitor_iface="wlan1", nexmon_fw_active=False))

    assert _wait_for(lambda: gate._available is False and gate.alternate_available)
    assert gate.blocked is True
    assert PrefsStore.load().monitor_source == "onboard"


def test_render_passes_alternative_availability_to_selected_source_message(
    tmp_path, monkeypatch
):
    import flint.ui.monitor_source_gate as gate_module

    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="dongle"))
    captured = {}
    monkeypatch.setattr(
        gate_module,
        "render_no_monitor",
        lambda *_args, **kwargs: captured.update(kwargs),
    )

    gate = gate_module.MonitorSourceGate()
    gate.check(_FakeCtx(monitor_iface=None, nexmon_fw_active=True))
    assert _wait_for(lambda: gate._available is False and gate.alternate_available)
    gate.render(None, None, None)

    assert captured["nexmon_available"] is True


def test_onboard_pref_checks_nexmon_firmware(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))
    from flint.ui.monitor_source_gate import MonitorSourceGate

    gate = MonitorSourceGate()
    gate.check(_FakeCtx(monitor_iface=None, nexmon_fw_active=True))
    assert _wait_for(lambda: gate.blocked is False)


def test_onboard_pref_ignores_dongle_presence(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))
    from flint.ui.monitor_source_gate import MonitorSourceGate

    gate = MonitorSourceGate()
    gate.check(_FakeCtx(monitor_iface="wlan1", nexmon_fw_active=False))
    assert _wait_for(lambda: gate._available is False)
    assert gate.blocked is True


def test_render_dispatches_to_render_no_monitor_for_dongle(tmp_path, monkeypatch):
    from PIL import Image
    from flint.display.config import ScaledDraw
    from flint.ui.theme import Theme

    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="dongle"))
    from flint.ui.monitor_source_gate import MonitorSourceGate

    gate = MonitorSourceGate()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    gate.render(draw, img, Theme())  # must not raise


def test_render_dispatches_to_render_no_nexmon_for_onboard(tmp_path, monkeypatch):
    from PIL import Image
    from flint.display.config import ScaledDraw
    from flint.ui.theme import Theme

    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))
    from flint.ui.monitor_source_gate import MonitorSourceGate

    gate = MonitorSourceGate()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    gate.render(draw, img, Theme())  # must not raise


def test_nexmon_gate_checking_does_not_show_activation_instructions(monkeypatch):
    from PIL import Image

    from flint.display.config import ScaledDraw
    from flint.ui.nexmon_unavailable import render_no_nexmon
    from flint.ui.theme import Theme

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    rendered = []
    original_text = ScaledDraw.text

    def capture_text(target, xy, text, *args, **kwargs):
        rendered.append(str(text))
        return original_text(target, xy, text, *args, **kwargs)

    monkeypatch.setattr(ScaledDraw, "text", capture_text)
    render_no_nexmon(draw, img, Theme(), checking=True)

    text = " ".join(rendered).lower()
    assert "checking nexmon firmware state" in text
    assert "go activate it" not in text
    assert "check again" not in text


def test_back_key_exits():
    from flint.ui.monitor_source_gate import MonitorSourceGate

    gate = MonitorSourceGate()
    assert gate.on_key(_FakeCtx(), "BACK") == "BACK"


def test_ok_key_rechecks(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="dongle"))
    from flint.ui.monitor_source_gate import MonitorSourceGate

    ctx = _FakeCtx(monitor_iface=None)
    gate = MonitorSourceGate()
    gate.check(ctx)
    assert _wait_for(lambda: gate._available is False)

    ctx.hal._monitor_iface = "wlan1"
    assert gate.on_key(ctx, "OK") is None
    assert _wait_for(lambda: gate.blocked is False)
