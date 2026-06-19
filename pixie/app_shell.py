from __future__ import annotations
from typing import TYPE_CHECKING, Callable

from PIL import Image, ImageDraw

from pixie.status_bar import StatusBar

if TYPE_CHECKING:
    from pixie.capabilities import Capabilities
    from pixie.nav_stack import NavStack
    from pixie.render_target import RenderTarget
    from pixie.status_provider import StatusProvider
    from pixie.theme_provider import ThemeProvider


def _default_draw_factory(img: Image.Image) -> "RenderTarget":
    """Wrap a PIL ImageDraw as a RenderTarget-compatible object."""
    d = ImageDraw.Draw(img)
    return d  # type: ignore[return-value]  # PIL Draw satisfies the protocol structurally


class AppShell:
    def __init__(
        self,
        stack: "NavStack",
        theme: "ThemeProvider",
        status: "StatusProvider",
        caps: "Capabilities",
        draw_factory: Callable[[Image.Image], "RenderTarget"] | None = None,
    ) -> None:
        self._stack = stack
        self._theme = theme
        self._status = status
        self._caps = caps
        self._draw_factory = draw_factory or _default_draw_factory
        self._status_bar = StatusBar()

    def is_text_editing(self) -> bool:
        top = self._stack.top()
        fn = getattr(top, "is_text_editing", None)
        return callable(fn) and bool(fn())

    def on_key(self, key: str) -> str | None:
        top = self._stack.top()
        if top is not None:
            result = top.on_key(key)
            if isinstance(result, tuple) and result[0] == "PUSH":
                self._stack.push(result[1])
            elif result == "BACK" and self._stack.depth() > 1:
                screen = self._stack.pop()
                if screen is not None and hasattr(screen, "destroy"):
                    screen.destroy()
            elif result == "RELOAD":
                return "RELOAD"
            elif result == "QUIT":
                return "QUIT"
        return None

    def render(self) -> Image.Image:
        theme = self._theme
        w = self._caps.display_width
        h = self._caps.display_height
        img = Image.new("RGB", (w, h))
        draw = self._draw_factory(img)

        draw.rectangle([0, 0, w, h], fill=theme.bg)

        screen = self._stack.top()
        if screen:
            screen.render(draw, img, theme)

        module_name = screen.module_name if screen else "FLINT"
        battery = self._status.battery
        time_str = self._status.time_str
        icons = self._status.status_icons

        self._status_bar.render(
            draw, img, theme,
            time_str=time_str,
            battery=battery,
            module_name=module_name,
            status_icons=list(icons),
        )

        return img
