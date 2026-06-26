from abc import ABC, abstractmethod
from PIL import Image


class Display(ABC):
    refresh_interval_ms: int = 0

    @abstractmethod
    def show(self, img: Image.Image) -> None:
        """Push a PIL Image to the physical display."""
        ...

    @abstractmethod
    def close(self) -> None:
        """Release display resources."""
        ...
