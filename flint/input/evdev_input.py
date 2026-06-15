import os
import time
import threading
import queue
from flint.input.base import Input
from flint.input.keycodes import SYM_LAYER, FN_LAYER

_REPEAT_KEYS = {"UP", "DOWN"}
_LONG_PRESS_KEYS = {"OK", "BACK"}
_LONG_PRESS_THRESHOLDS: dict[str, float] = {"OK": 0.5, "BACK": 1.0}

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
    # Modifier and special keys from DTS cardputerzero-overlay.dts
    29:  "LCTRL",
    42:  "LSHIFT",
    56:  "LALT",
    58:  "CAPSLOCK",
    102: "HOME",
    110: "INSERT",
}


def _auto_detect_device() -> str:
    device = os.environ.get("FLINT_KEYBOARD_DEVICE", "")
    if device:
        return device
    try:
        entries = os.listdir("/sys/class/input")
    except OSError:
        entries = [f"event{i}" for i in range(8)]
    for name in sorted(entries):
        if not name.startswith("event"):
            continue
        try:
            with open(f"/sys/class/input/{name}/device/name") as f:
                if "tca8418" in f.read().lower():
                    return f"/dev/input/{name}"
        except Exception:
            pass
    return "/dev/input/event3"


def _process_key_event(
    q: queue.SimpleQueue,
    press_times: dict[int, float],
    event,
    now: float,
) -> None:
    """Process one evdev EV_KEY event. Mutates press_times, appends to q."""
    def _resolve(code: int) -> str | None:
        return _EVDEV_KEY_MAP.get(code) or SYM_LAYER.get(code) or FN_LAYER.get(code)

    # value 0 = key-up, 1 = key-down, 2 = key-repeat
    if event.value == 0:
        key = _resolve(event.code)
        if key and key in _LONG_PRESS_KEYS:
            pressed_at = press_times.pop(event.code, now)
            threshold = _LONG_PRESS_THRESHOLDS.get(key, 0.5)
            if now - pressed_at >= threshold:
                q.put(f"LONG_{key}")
            else:
                q.put(key)  # short press emitted on key-up
        else:
            press_times.pop(event.code, None)
        return

    if event.value not in (1, 2):
        return

    key = _resolve(event.code)
    if not key:
        return

    if event.value == 1:
        press_times[event.code] = now
        if key not in _LONG_PRESS_KEYS:
            q.put(key)
    else:
        # key-repeat (value == 2): only emit for repeat-eligible keys
        if key in _REPEAT_KEYS:
            q.put(key)


class EvdevInput(Input):
    """Physical TCA8418 keyboard reader via evdev. Background thread."""

    def __init__(self):
        self._q: queue.SimpleQueue = queue.SimpleQueue()
        self._press_times: dict[int, float] = {}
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
                    _process_key_event(self._q, self._press_times, event, time.monotonic())
            except Exception:
                device = None
                time.sleep(0.5)

    def get_key(self) -> str | None:
        try:
            return self._q.get_nowait()
        except queue.Empty:
            return None
