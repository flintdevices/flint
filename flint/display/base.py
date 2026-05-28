from abc import ABC, abstractmethod
from PIL import Image


class Display(ABC):
    @abstractmethod
    def show(self, img: Image.Image) -> None:
        """Push a PIL Image to the physical display."""
        ...

    @abstractmethod
    def close(self) -> None:
        """Release display resources."""
        ...
