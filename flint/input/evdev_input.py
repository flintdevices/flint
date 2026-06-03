import os
import threading
import queue
from flint.input.base import Input

_REPEAT_KEYS = {"UP", "DOWN"}

# TODO(cardputer): map KEY1–KEY5 to physical TCA8418 keys on Cardputer hardware.
# The evdev keycodes depend on which physical keys are wired; update _EVDEV_KEY_MAP
# with the correct codes once the hardware mapping is confirmed.
_EVDEV_KEY_MAP = {
    103: "UP",
    108: "DOWN",
    105: "LEFT",
    106: "RIGHT",
    28:  "OK",
    1:   "BACK",
    14:  "BACKSPACE",
    15:  "TAB",
    57:  " ",
    2:   "1",
    3:   "2",
    4:   "3",
    5:   "4", 6: "5", 7: "6", 8: "7", 9: "8", 10: "9", 11: "0",
    16: "q", 17: "w", 18: "e", 19: "r", 20: "t", 21: "y", 22: "u", 23: "i", 24: "o", 25: "p",
    30: "a", 31: "s", 32: "d", 33: "f", 34: "g", 35: "h", 36: "j", 37: "k", 38: "l",
    44: "z", 45: "x", 46: "c", 47: "v", 48: "b", 49: "n", 50: "m",
    52: ".", 12: "-", 13: "=", 26: "[", 27: "]", 39: ";", 40: "'", 41: "`", 43: "\\", 51: ",", 53: "/",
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
                    # value 1 = key down, value 2 = key repeat (kernel autorepeat)
                    if event.value not in (1, 2):
                        continue
                    key = _EVDEV_KEY_MAP.get(event.code)
                    if key and (event.value == 1 or key in _REPEAT_KEYS):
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
