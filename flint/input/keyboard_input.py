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
except ImportError:
    _PYGAME_KEY_MAP = {}


_REPEAT_KEYS = {"UP", "DOWN"}
_REPEAT_DELAY_MS = 400
_REPEAT_INTERVAL_MS = 80


class KeyboardInput(Input):
    """Reads pygame keyboard events for emulator mode."""

    def __init__(self):
        self._pending: list[str] = []
        self._pressed: set[int] = set()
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
            if event.type == pygame.KEYUP:
                self._pressed.discard(event.key)
                continue
            # KEYDOWN: first press OR repeat (set_repeat fires KEYDOWN again)
            is_repeat = event.key in self._pressed
            self._pressed.add(event.key)

            key = _PYGAME_KEY_MAP.get(event.key)
            if key:
                if is_repeat and key not in _REPEAT_KEYS:
                    continue
                self._pending.append(key)
            elif not is_repeat and event.unicode and event.unicode.isprintable():
                self._pending.append(event.unicode)

        if self._pending:
            return self._pending.pop(0)
        return None
