from flint.input.base import Input

_PYGAME_KEY_MAP = {
    273: "UP",      # K_UP
    274: "DOWN",    # K_DOWN
    276: "LEFT",    # K_LEFT
    275: "RIGHT",   # K_RIGHT
    13:  "OK",      # K_RETURN
    49:  "KEY1",    # K_1
    50:  "KEY2",    # K_2
    51:  "KEY3",    # K_3
    8:   "KEY4",    # K_BACKSPACE
    27:  "BACK",    # K_ESCAPE
}


class KeyboardInput(Input):
    """Reads pygame keyboard events for emulator mode."""

    def get_key(self) -> str | None:
        try:
            import pygame
        except ImportError:
            return None
        for event in pygame.event.get(pygame.KEYDOWN):
            key = _PYGAME_KEY_MAP.get(event.key)
            if key:
                return key
        return None
