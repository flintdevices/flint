from PIL import Image
from flint.display.base import Display
from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.config import EMULATOR_SCALE

WIN_W = DISPLAY_WIDTH  * EMULATOR_SCALE
WIN_H = DISPLAY_HEIGHT * EMULATOR_SCALE


class PygameDisplay(Display):
    def __init__(self):
        import pygame
        pygame.init()
        self._screen = pygame.display.set_mode((WIN_W, WIN_H))
        pygame.display.set_caption("flint emulator")
        self._pygame = pygame
        self._closed = False

    def show(self, img: Image.Image) -> None:
        if self._closed:
            return
        if img.width != WIN_W or img.height != WIN_H:
            # Fallback: image was rendered at logical size — scale up with
            # LANCZOS instead of NEAREST so it at least looks smooth.
            img = img.resize((WIN_W, WIN_H), Image.Resampling.LANCZOS)
        raw = img.tobytes()
        surface = self._pygame.image.frombuffer(raw, (WIN_W, WIN_H), "RGB")
        self._screen.blit(surface, (0, 0))
        self._pygame.display.flip()

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._pygame.quit()
