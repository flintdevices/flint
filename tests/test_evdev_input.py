import os
os.environ["FLINT_MOCK_HAL"] = "1"

import logging
import sys

import flint.input.evdev_input as evdev_input_mod
from flint.input.evdev_input import _auto_detect_device, EvdevInput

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
    monkeypatch.setitem(sys.modules, "evdev", None)
    assert evdev_input_mod._scan_for_keyboard() is None


def test_reader_logs_once_and_returns_when_no_device_found(caplog):
    inp = EvdevInput.__new__(EvdevInput)
    inp._device_path = None
    inp.keyboard_available = False
    with caplog.at_level(logging.WARNING, logger=evdev_input_mod.__name__):
        inp._reader()
    assert sum("no keyboard" in r.message.lower() for r in caplog.records) == 1


def test_reader_logs_once_when_evdev_module_unavailable(monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "evdev", None)
    inp = EvdevInput.__new__(EvdevInput)
    inp._device_path = "/dev/input/event0"
    with caplog.at_level(logging.WARNING, logger=evdev_input_mod.__name__):
        inp._reader()
    assert sum("evdev module not available" in r.message for r in caplog.records) == 1


def test_reader_logs_open_failure_once_not_every_retry(monkeypatch, caplog):
    import evdev

    call_count = {"n": 0}

    class AlwaysFailsDevice:
        def __init__(self, path):
            call_count["n"] += 1
            raise OSError("no such device")

    monkeypatch.setattr(evdev, "InputDevice", AlwaysFailsDevice)

    sleep_calls = {"n": 0}

    def fake_sleep(_):
        sleep_calls["n"] += 1
        if sleep_calls["n"] >= 3:
            raise SystemExit  # breaks the infinite retry loop for the test

    monkeypatch.setattr(evdev_input_mod.time, "sleep", fake_sleep)

    inp = EvdevInput.__new__(EvdevInput)
    inp._device_path = "/dev/input/event0"
    inp._press_times = {}
    inp._locks = set()
    inp._q = evdev_input_mod.queue.SimpleQueue()

    with caplog.at_level(logging.WARNING, logger=evdev_input_mod.__name__):
        try:
            inp._reader()
        except SystemExit:
            pass

    assert call_count["n"] == 3
    assert inp.keyboard_available is False
    assert sum("unavailable" in r.message for r in caplog.records) == 1


def test_init_sets_keyboard_available_false_when_no_device(monkeypatch):
    monkeypatch.setattr(evdev_input_mod, "_auto_detect_device", lambda: None)
    inp = EvdevInput()
    inp._thread.join(timeout=1)
    assert inp.keyboard_available is False
