from PIL import Image
from flint.display.base import Display


class NullDisplay(Display):
    def show(self, img: Image.Image) -> None:
        pass

    def close(self) -> None:
        pass
