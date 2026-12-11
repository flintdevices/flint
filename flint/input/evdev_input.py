import os
import time
import threading
import queue
import logging
from flint.input.base import Input
from flint.input.keycodes import SYM_LAYER, FN_LAYER

_log = logging.getLogger(__name__)

_REPEAT_KEYS = {"UP", "DOWN"}
_LONG_PRESS_KEYS = {"OK", "BACK"}
_LONG_PRESS_THRESHOLDS: dict[str, float] = {"OK": 0.5, "BACK": 1.0}

# Action slots KEY1–KEY5 are NOT mapped here: they are the plain digit keys 4–8
# (keycodes 5–9 below), promoted to KEY1–KEY5 by the input filter only while no
# text field is being edited (flint/input/cardputer_nav_filter.py, ADR-0022).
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
    # No punctuation here: the CardputerZero base layer has none, and the
    # driver reuses the US punctuation keycodes (26, 27, 39, …) as Sym-layer
    # carriers — see SYM_LAYER in keycodes.py.
    # Modifier and special keys from DTS cardputerzero-overlay.dts
    29:  "LCTRL",
    42:  "LSHIFT",
    56:  "LALT",
    58:  "CAPSLOCK",
    102: "HOME",
    110: "INSERT",
}

_KEY_LEFTSHIFT = 42
_KEY_CAPSLOCK = 58

# Modifier keys consumed by the reader itself — never emitted as tokens.
_CONSUMED_MODIFIERS = {_KEY_LEFTSHIFT, _KEY_CAPSLOCK}

# US-layout shifted characters. The tca8418 driver reports Shift as a plain
# KEY_LEFTSHIFT event and letters with unshifted keycodes; under Wayland, XKB
# us(basic) applies Shift. flint reads raw evdev, so it mirrors that here.
_SHIFTED = dict(zip("1234567890", "!@#$%^&*()"))


def _apply_modifiers(key: str, shift: bool, caps: bool) -> str:
    if len(key) != 1:
        return key
    if key.isalpha():
        return key.upper() if shift != caps else key
    if shift:
        return _SHIFTED.get(key, key)
    return key


# Stock CardputerZero's TCA8418 keyboard, exposed at a stable by-path node
# regardless of which /dev/input/eventN it enumerates as.
_STOCK_BY_PATH = "/dev/input/by-path/platform-3f804000.i2c-event"

# Both stock APPLaunch and Gh0st OS set these to name the keyboard device the
# launcher has already granted this app access to — trust them before any
# filesystem guessing (see flint issue #306).
_LAUNCHER_ENV_VARS = (
    "FLINT_KEYBOARD_DEVICE",
    "APPLAUNCH_LINUX_KEYBOARD_DEVICE",
    "LV_LINUX_KEYBOARD_DEVICE",
)


def _auto_detect_device() -> str | None:
    for var in _LAUNCHER_ENV_VARS:
        device = os.environ.get(var, "")
        if device:
            return device
    if os.path.exists(_STOCK_BY_PATH):
        return _STOCK_BY_PATH
    return _scan_for_keyboard()


def _scan_for_keyboard() -> str | None:
    try:
        import evdev
    except ImportError:
        return None
    try:
        entries = sorted(os.listdir("/dev/input"))
    except OSError:
        return None
    for name in entries:
        if not name.startswith("event"):
            continue
        path = f"/dev/input/{name}"
        try:
            device = evdev.InputDevice(path)
            keys = device.capabilities().get(evdev.ecodes.EV_KEY, [])
            device.close()
        except (OSError, PermissionError):
            continue
        if evdev.ecodes.KEY_A in keys:
            return path
    return None


def _process_key_event(
    q: queue.SimpleQueue,
    press_times: dict[int, float],
    event,
    now: float,
    locks: set[str] | None = None,
) -> None:
    """Process one evdev EV_KEY event. Mutates press_times/locks, appends to q.

    Shift state is derived from press_times (KEY_LEFTSHIFT is present while
    held). *locks* holds the CapsLock toggle across calls.
    """
    if locks is None:
        locks = set()

    if event.code in _CONSUMED_MODIFIERS:
        if event.value == 0:
            press_times.pop(event.code, None)
        elif event.value == 1:
            press_times[event.code] = now
            if event.code == _KEY_CAPSLOCK:
                locks.symmetric_difference_update({"CAPSLOCK"})
        return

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
            if event.code in _EVDEV_KEY_MAP:
                key = _apply_modifiers(
                    key, _KEY_LEFTSHIFT in press_times, "CAPSLOCK" in locks
                )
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
        self._locks: set[str] = set()
        self._device_path = _auto_detect_device()
        self.keyboard_available = self._device_path is not None
        self._thread = threading.Thread(target=self._reader, daemon=True)
        self._thread.start()

    def _reader(self):
        if self._device_path is None:
            _log.warning("no keyboard device found — physical input disabled")
            return
        try:
            import evdev
        except ImportError:
            _log.warning("evdev module not available — physical input disabled")
            return
        device = None
        logged_open_failure = False
        while True:
            try:
                if device is None:
                    device = evdev.InputDevice(self._device_path)
                    self.keyboard_available = True
                    logged_open_failure = False
                for event in device.read_loop():
                    if event.type != evdev.ecodes.EV_KEY:
                        continue
                    _process_key_event(
                        self._q, self._press_times, event, time.monotonic(), self._locks
                    )
            except Exception as exc:
                device = None
                self.keyboard_available = False
                if not logged_open_failure:
                    _log.warning("keyboard device %s unavailable: %s", self._device_path, exc)
                    logged_open_failure = True
                time.sleep(0.5)

    def get_key(self) -> str | None:
        try:
            return self._q.get_nowait()
        except queue.Empty:
            return None
