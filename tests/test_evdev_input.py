import os
os.environ["FLINT_MOCK_HAL"] = "1"

import flint.input.evdev_input as evdev_input_mod
from flint.input.evdev_input import _auto_detect_device

_ENV_VARS = (
    "FLINT_KEYBOARD_DEVICE",
    "APPLAUNCH_LINUX_KEYBOARD_DEVICE",
    "LV_LINUX_KEYBOARD_DEVICE",
)


def _clear_env(monkeypatch):
    for var in _ENV_VARS:
        monkeypatch.delenv(var, raising=False)


def test_auto_detect_prefers_flint_env_var(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setenv("FLINT_KEYBOARD_DEVICE", "/dev/input/event9")
    monkeypatch.setenv("APPLAUNCH_LINUX_KEYBOARD_DEVICE", "/dev/input/event1")
    assert _auto_detect_device() == "/dev/input/event9"


def test_auto_detect_falls_back_to_applaunch_env_var(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setenv("APPLAUNCH_LINUX_KEYBOARD_DEVICE", "/dev/input/event5")
    assert _auto_detect_device() == "/dev/input/event5"


def test_auto_detect_falls_back_to_lv_env_var(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setenv("LV_LINUX_KEYBOARD_DEVICE", "/dev/input/event7")
    assert _auto_detect_device() == "/dev/input/event7"


def test_auto_detect_uses_stock_by_path_when_present(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setattr(
        evdev_input_mod.os.path, "exists",
        lambda p: p == evdev_input_mod._STOCK_BY_PATH,
    )
    assert _auto_detect_device() == evdev_input_mod._STOCK_BY_PATH


def test_auto_detect_scans_dev_input_by_capability(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setattr(evdev_input_mod.os.path, "exists", lambda p: False)
    monkeypatch.setattr(evdev_input_mod.os, "listdir", lambda p: ["event0", "event1", "js0"])

    import evdev

    class FakeDevice:
        def __init__(self, path):
            self.path = path

        def capabilities(self):
            if self.path == "/dev/input/event1":
                return {evdev.ecodes.EV_KEY: [evdev.ecodes.KEY_A, evdev.ecodes.KEY_ENTER]}
            return {evdev.ecodes.EV_KEY: [evdev.ecodes.KEY_VOLUMEUP]}

        def close(self):
            pass

    monkeypatch.setattr(evdev, "InputDevice", FakeDevice)
    assert _auto_detect_device() == "/dev/input/event1"


def test_auto_detect_returns_none_when_nothing_found(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setattr(evdev_input_mod.os.path, "exists", lambda p: False)
    monkeypatch.setattr(evdev_input_mod.os, "listdir", lambda p: ["event0"])

    import evdev

    class FakeDevice:
        def __init__(self, path):
            pass

        def capabilities(self):
            return {evdev.ecodes.EV_KEY: [evdev.ecodes.KEY_VOLUMEUP]}

        def close(self):
            pass

    monkeypatch.setattr(evdev, "InputDevice", FakeDevice)
    assert _auto_detect_device() is None


def test_auto_detect_skips_unreadable_device(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setattr(evdev_input_mod.os.path, "exists", lambda p: False)
    monkeypatch.setattr(evdev_input_mod.os, "listdir", lambda p: ["event0", "event1"])

    import evdev

    class FakeDevice:
        def __init__(self, path):
            if path == "/dev/input/event0":
                raise PermissionError("denied")
            self.path = path

        def capabilities(self):
            return {evdev.ecodes.EV_KEY: [evdev.ecodes.KEY_A]}

        def close(self):
            pass

    monkeypatch.setattr(evdev, "InputDevice", FakeDevice)
    assert _auto_detect_device() == "/dev/input/event1"


def test_scan_returns_none_when_evdev_unavailable(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "evdev", None)
    assert evdev_input_mod._scan_for_keyboard() is None
