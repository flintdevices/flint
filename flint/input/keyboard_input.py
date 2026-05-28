from flint.input.base import Input

try:
    import pygame
    _PYGAME_KEY_MAP = {
        pygame.K_UP:        "UP",
        pygame.K_DOWN:      "DOWN",
        pygame.K_LEFT:      "LEFT",
        pygame.K_RIGHT:     "RIGHT",
        pygame.K_RETURN:    "OK",
        pygame.K_1:         "KEY1",
        pygame.K_2:         "KEY2",
        pygame.K_3:         "KEY3",
        pygame.K_BACKSPACE: "BACKSPACE",
        pygame.K_ESCAPE:    "BACK",
    }
except ImportError:
    _PYGAME_KEY_MAP = {}


class KeyboardInput(Input):
    """Reads pygame keyboard events for emulator mode."""

    def __init__(self):
        self._pending: list[str] = []

    def get_key(self) -> str | None:
        try:
            import pygame
        except ImportError:
            return None
        for event in pygame.event.get(pygame.KEYDOWN):
            key = _PYGAME_KEY_MAP.get(event.key)
            if key:
                self._pending.append(key)
            elif event.unicode and event.unicode.isprintable():
                self._pending.append(event.unicode)
        if self._pending:
            return self._pending.pop(0)
        return None
