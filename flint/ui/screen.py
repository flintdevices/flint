from __future__ import annotations
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw
    from flint.ui.theme import Theme


@runtime_checkable
class Screen(Protocol):
    @property
    def module_name(self) -> str: ...

    def render(self, draw: "ScaledDraw", img: "Image.Image", theme: "Theme") -> None: ...
    def on_key(self, key: str) -> str | None: ...
