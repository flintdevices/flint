import time
from flint.input.base import Input

try:
    import pygame
    _PYGAME_KEY_MAP = {
        pygame.K_UP:        "UP",
        pygame.K_DOWN:      "DOWN",
        pygame.K_LEFT:      "LEFT",
        pygame.K_RIGHT:     "RIGHT",
        pygame.K_RETURN:    "OK",
        pygame.K_BACKSPACE: "BACKSPACE",
        pygame.K_ESCAPE:    "BACK",
        pygame.K_TAB:       "TAB",
        pygame.K_F1:        "KEY1",
        pygame.K_F2:        "KEY2",
        pygame.K_F3:        "KEY3",
        pygame.K_F4:        "KEY4",
        pygame.K_F5:        "KEY5",
    }
    _KEYDOWN = pygame.KEYDOWN
    _KEYUP   = pygame.KEYUP
except ImportError:
    _PYGAME_KEY_MAP = {}
    _KEYDOWN = 768
    _KEYUP   = 769


_REPEAT_KEYS = {"UP", "DOWN"}
_LONG_PRESS_KEYS = {"OK", "BACK"}
_LONG_PRESS_THRESHOLDS: dict[str, float] = {"OK": 0.5, "BACK": 1.0}
_REPEAT_DELAY_MS = 400
_REPEAT_INTERVAL_MS = 80


def _process_pygame_event(
    pending: list,
    pressed: set,
    press_times: dict,
    event_type: int,
    key: int,
    unicode_: str,
    now: float,
) -> None:
    if event_type == _KEYUP:
        pressed.discard(key)
        mapped = _PYGAME_KEY_MAP.get(key)
        if mapped and mapped in _LONG_PRESS_KEYS:
            pressed_at = press_times.pop(key, now)
            threshold = _LONG_PRESS_THRESHOLDS.get(mapped, 0.5)
            if now - pressed_at >= threshold:
                pending.append(f"LONG_{mapped}")
            else:
                pending.append(mapped)  # short press emitted on key-up
        else:
            press_times.pop(key, None)
        return

    if event_type != _KEYDOWN:
        return

    is_repeat = key in pressed
    pressed.add(key)

    mapped = _PYGAME_KEY_MAP.get(key)
    if mapped:
        if mapped in _LONG_PRESS_KEYS:
            if not is_repeat:
                press_times[key] = now
            # do NOT emit on key-down for long-press keys; wait for key-up
        elif is_repeat and mapped not in _REPEAT_KEYS:
            pass  # suppress non-repeat-eligible repeats
        else:
            pending.append(mapped)
    elif not is_repeat and unicode_ and unicode_.isprintable():
        pending.append(unicode_)


class KeyboardInput(Input):
    """Reads pygame keyboard events for emulator mode."""

    def __init__(self):
        self._pending: list[str] = []
        self._pressed: set[int] = set()
        self._press_times: dict[int, float] = {}
        try:
            import pygame
            pygame.key.set_repeat(_REPEAT_DELAY_MS, _REPEAT_INTERVAL_MS)
        except Exception:
            pass

    def get_key(self) -> str | None:
        try:
            import pygame
        except ImportError:
            return None

        for event in pygame.event.get((pygame.KEYDOWN, pygame.KEYUP)):
            _process_pygame_event(
                self._pending, self._pressed, self._press_times,
                event.type, event.key, getattr(event, "unicode", ""), time.monotonic()
            )

        if self._pending:
            return self._pending.pop(0)
        return None
