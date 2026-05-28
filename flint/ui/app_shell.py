from __future__ import annotations
from datetime import datetime
from typing import TYPE_CHECKING

from PIL import Image

from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT, ScaledDraw, _default_font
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
        self._status_bar = StatusBar()

    def on_key(self, key: str) -> None:
        if key == "BACK" and self._stack.depth() > 1:
            screen = self._stack.pop()
            if screen is not None and hasattr(screen, "destroy"):
                screen.destroy()
        else:
            top = self._stack.top()
            if top is not None:
                top.on_key(key)

    def render(self) -> Image.Image:
        theme = self._theme
        img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
        draw = ScaledDraw(img)

        draw.rectangle([0, 0, DISPLAY_WIDTH, DISPLAY_HEIGHT], fill=theme.bg)

        screen = self._stack.top()
        if screen:
            screen.render(draw, img, theme)

        module_name = screen.module_name if screen else ""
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
        )

        self._render_module_label(draw, theme, module_name)

        return img

    def _render_module_label(self, draw: ScaledDraw, theme: "Theme", module_name: str) -> None:
        font = _default_font(theme.font_size_sm)
        y = DISPLAY_HEIGHT - theme.module_label_h + theme.padding_y
        label_w = draw._draw.textlength(module_name, font=font)
        x = (DISPLAY_WIDTH - label_w) // 2
        draw.text((x, y), module_name, fill=theme.muted, font=font)
