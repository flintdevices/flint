from __future__ import annotations
from typing import Any, TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from PIL import Image


class Widget(Protocol):
    def render(
        self,
        draw: Any,
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None: ...
