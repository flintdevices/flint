from PIL import Image
from flint.display.base import Display
from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.config import EMULATOR_SCALE


class PygameDisplay(Display):
    def __init__(self, caps=None):
        import pygame
        lw = caps.display_width  if caps else DISPLAY_WIDTH
        lh = caps.display_height if caps else DISPLAY_HEIGHT
        self._win_w = lw * EMULATOR_SCALE
        self._win_h = lh * EMULATOR_SCALE
        pygame.init()
        self._screen = pygame.display.set_mode((self._win_w, self._win_h))
        pygame.display.set_caption("flint emulator")
        self._pygame = pygame
        self._closed = False

    def show(self, img: Image.Image) -> None:
        if self._closed:
            return
        if img.width != self._win_w or img.height != self._win_h:
            # Fallback: image was rendered at logical size — scale up with
            # LANCZOS instead of NEAREST so it at least looks smooth.
            img = img.resize((self._win_w, self._win_h), Image.Resampling.LANCZOS)
        raw = img.tobytes()
        surface = self._pygame.image.frombuffer(raw, (self._win_w, self._win_h), "RGB")
        self._screen.blit(surface, (0, 0))
        self._pygame.display.flip()

    def pump_events(self) -> bool:
        """Process pygame events; returns False when the window close button is pressed."""
        if self._closed:
            return False
        for event in self._pygame.event.get(self._pygame.QUIT):
            return False
        return True

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._pygame.quit()
