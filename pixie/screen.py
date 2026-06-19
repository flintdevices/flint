from __future__ import annotations
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider


@runtime_checkable
class Screen(Protocol):
    @property
    def module_name(self) -> str: ...

    def render(self, draw: "RenderTarget", img: "Image.Image", theme: "ThemeProvider") -> None: ...
    def on_key(self, key: str) -> str | None: ...
