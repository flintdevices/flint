import os

from PIL import Image

from flint.display.base import Display
from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT


class WaylandSDLDisplay(Display):
    """Renders to a fullscreen SDL2/Wayland surface.

    Used on the CardputerZero when a Wayland compositor (labwc) is running.
    Writing to /dev/fb0 is unsafe there because the KMS compositor continuously
    overwrites the legacy fbdev compat layer; a proper Wayland surface avoids
    that competition entirely.

    SDL_VIDEODRIVER must be set before pygame.init() — the env var is written
    here so that callers do not need to arrange it externally.
    """

    def __init__(self) -> None:
        os.environ["SDL_VIDEODRIVER"] = "wayland"
        import pygame
        pygame.init()
        self._screen = pygame.display.set_mode(
            (DISPLAY_WIDTH, DISPLAY_HEIGHT),
            pygame.FULLSCREEN | pygame.NOFRAME,
        )
        pygame.display.set_caption("flint")
        self._pygame = pygame
        self._closed = False

    def show(self, img: Image.Image) -> None:
        if self._closed:
            return
        raw = img.tobytes()
        surface = self._pygame.image.frombuffer(raw, (DISPLAY_WIDTH, DISPLAY_HEIGHT), "RGB")
        self._screen.blit(surface, (0, 0))
        self._pygame.display.flip()

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._pygame.quit()
