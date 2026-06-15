from __future__ import annotations
from datetime import datetime
from typing import TYPE_CHECKING

from PIL import Image

from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT, ScaledDraw
from flint.ui.status_bar import StatusBar

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from flint.ui.nav_stack import NavStack
    from flint.ui.theme import Theme


class AppShell:
    def __init__(self, stack: "NavStack", theme: "Theme", ctx: "FlintContext") -> None:
        self._stack = stack
        self._theme = theme
        self._ctx = ctx
        ctx.theme = theme
        self._status_bar = StatusBar()

    def is_text_editing(self) -> bool:
        top = self._stack.top()
        fn = getattr(top, "is_text_editing", None)
        return callable(fn) and bool(fn())

    def on_key(self, key: str) -> str | None:
        top = self._stack.top()
        if top is not None:
            result = top.on_key(key)
            if result == "BACK" and self._stack.depth() > 1:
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
        # Use deep dark background
        img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
        draw = ScaledDraw(img)

        draw.rectangle([0, 0, DISPLAY_WIDTH, DISPLAY_HEIGHT], fill=theme.bg)

        screen = self._stack.top()
        if screen:
            # Render screen content in the "AREA CENTRAL"
            screen.render(draw, img, theme)

        # Render Header
        module_name = screen.module_name if screen else "FLINT"
        time_str = datetime.now().strftime("%H:%M")
        battery: int | None = None
        hal_battery = getattr(self._ctx.hal, "battery_level", None)
        if callable(hal_battery):
            try:
                battery = hal_battery()
            except Exception:
                battery = None

        self._status_bar.render(
            draw, img, theme,
            time_str=time_str,
            battery=battery,
            module_name=module_name,
            status_icons=list(self._ctx.status_icons),
        )

        return img
