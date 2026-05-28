import os
import threading
import queue
from flint.input.base import Input

_EVDEV_KEY_MAP = {
    103: "UP",
    108: "DOWN",
    105: "LEFT",
    106: "RIGHT",
    28:  "OK",
    57:  "KEY1",
    14:  "KEY2",
    15:  "KEY3",
    1:   "BACK",
}


def _auto_detect_device() -> str:
    device = os.environ.get("FLINT_KEYBOARD_DEVICE", "")
    if device:
        return device
    for i in range(8):
        try:
            with open(f"/sys/class/input/event{i}/device/name") as f:
                if "tca8418" in f.read().lower():
                    return f"/dev/input/event{i}"
        except Exception:
            pass
    return "/dev/input/event3"


class EvdevInput(Input):
    """Physical TCA8418 keyboard reader via evdev. Background thread."""

    def __init__(self):
        self._q: queue.SimpleQueue = queue.SimpleQueue()
        self._device_path = _auto_detect_device()
        self._thread = threading.Thread(target=self._reader, daemon=True)
        self._thread.start()

    def _reader(self):
        try:
            import evdev
        except ImportError:
            return
        device = None
        while True:
            try:
                if device is None:
                    device = evdev.InputDevice(self._device_path)
                for event in device.read_loop():
                    if event.type != evdev.ecodes.EV_KEY:
                        continue
                    if event.value == 1:  # key down only
                        key = _EVDEV_KEY_MAP.get(event.code)
                        if key:
                            self._q.put(key)
            except Exception:
                device = None
                import time
                time.sleep(0.5)

    def get_key(self) -> str | None:
        try:
            return self._q.get_nowait()
        except queue.Empty:
            return None
