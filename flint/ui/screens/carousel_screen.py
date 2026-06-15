from __future__ import annotations
from dataclasses import dataclass
from typing import Callable, TYPE_CHECKING

from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT, ScaledDraw, _default_font
from flint.display.theme import load_icon_font as _load_icon_font, TEXT_SIZE
from flint.ui.key_hints import render_key_hints, HINT_H

if TYPE_CHECKING:
    from PIL import Image
    from flint.ui.theme import Theme


@dataclass
class CarouselItem:
    label: str
    icon: str | None = None


_EXIT_ICON = chr(0xF011)  # fa-power-off


class CarouselScreen:
    def __init__(
        self,
        items: list[CarouselItem],
        on_select: Callable[[int], None],
        module_name: str = "",
        show_dots: bool = True,
        show_exit: bool = False,
    ) -> None:
        self._on_select = on_select
        self._module_name = module_name
        self._show_dots = show_dots
        self._show_exit = show_exit
        self._exit_index: int | None = None
        if show_exit:
            self._items = list(items) + [CarouselItem(label="Exit", icon=_EXIT_ICON)]
            self._exit_index = len(self._items) - 1
        else:
            self._items = list(items)
        self._index = 0

    @property
    def module_name(self) -> str:
        return self._module_name

    def on_key(self, key: str) -> str | None:
        if not self._items:
            return None
        n = len(self._items)
        if key == "RIGHT":
            self._index = (self._index + 1) % n
        elif key == "LEFT":
            self._index = (self._index - 1) % n
        elif key in ("OK", "ENTER"):
            if self._exit_index is not None and self._index == self._exit_index:
                return "QUIT"
            self._on_select(self._index)
        elif key == "BACK":
            return "BACK"
        elif key == "LONG_BACK":
            return "QUIT"
        return None

    def render(self, draw: ScaledDraw, img: "Image.Image", theme: "Theme") -> None:
        if not self._items:
            return

        item = self._items[self._index]

        top = theme.status_bar_h
        bottom = DISPLAY_HEIGHT - HINT_H - theme.padding_y
        area_h = bottom - top
        cx = DISPLAY_WIDTH // 2

        # Left/right navigation arrows
        arrow_y = top + area_h // 2 - theme.font_size_lg // 2
        arrow_font = _default_font(theme.font_size_lg)
        draw.text((theme.padding_x, arrow_y), "<", fill=theme.muted, font=arrow_font)
        draw.text(
            (DISPLAY_WIDTH - theme.carousel_arrow_w - theme.padding_x, arrow_y),
            ">",
            fill=theme.muted,
            font=arrow_font,
        )

        icon_size = TEXT_SIZE["3xl"]
        font_icon = _load_icon_font(icon_size)
        font_label = _default_font(theme.font_size_lg)

        if item.icon:
            total_h = icon_size + theme.padding_y + theme.font_size_lg
            icon_y = top + (area_h - total_h) // 2
            label_y = icon_y + icon_size + theme.padding_y

            icon_w = draw._draw.textlength(item.icon, font=font_icon)
            label_w = draw._draw.textlength(item.label.upper(), font=font_label)

            draw.text(
                (cx - icon_w // 2, icon_y),
                item.icon,
                fill=theme.accent,
                font=font_icon,
            )
            draw.text(
                (cx - label_w // 2, label_y),
                item.label.upper(),
                fill=theme.fg,
                font=font_label,
            )
        else:
            label_w = draw._draw.textlength(item.label.upper(), font=font_label)
            label_y = top + area_h // 2 - theme.font_size_lg // 2
            draw.text(
                (cx - label_w // 2, label_y),
                item.label.upper(),
                fill=theme.fg,
                font=font_label,
            )

        # Page indicator dots
        if self._show_dots and len(self._items) > 1:
            dot_spacing = 8
            total_w = len(self._items) * dot_spacing
            dot_x_start = cx - total_w // 2
            dot_y = bottom - theme.font_size_xs - theme.padding_y

            for i in range(len(self._items)):
                dot = "●" if i == self._index else "○"
                draw.text(
                    (dot_x_start + i * dot_spacing, dot_y),
                    dot,
                    fill=theme.accent if i == self._index else theme.muted,
                    font=_default_font(theme.font_size_xs),
                )

        hints = [("◄ ►", "Navigate"), ("OK", "Select")]
        if self._show_exit:
            hints.append(("BACK 1s", "Exit app"))
        render_key_hints(draw, img, hints=hints)
