from __future__ import annotations
from dataclasses import dataclass
from typing import Callable, TYPE_CHECKING

from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT, _default_font
from flint.display.theme import STONE_700, load_icon_font as _load_icon_font
from flint.ui.focus import FocusRing
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.widgets.scrollbar import draw_scrollbar

_EXIT_ICON = chr(0xF011)  # fa-power-off

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw
    from flint.ui.theme import Theme


@dataclass
class ListMenuItem:
    label: str
    icon: str | None = None


class ListMenuScreen:
    def __init__(
        self,
        items: list[ListMenuItem],
        on_select: Callable[[int], None],
        module_name: str = "",
        show_exit: bool = False,
    ) -> None:
        self._on_select = on_select
        self._module_name = module_name
        self._show_exit = show_exit
        self._exit_index: int | None = None
        if show_exit:
            self._items = list(items) + [ListMenuItem(label="Exit", icon=_EXIT_ICON)]
            self._exit_index = len(self._items) - 1
        else:
            self._items = list(items)
        self._focus = FocusRing(max(1, len(self._items)))
        self._scroll_offset = 0

    @property
    def module_name(self) -> str:
        return self._module_name

    @property
    def _index(self) -> int:
        return self._focus.index

    def on_key(self, key: str) -> str | None:
        if not self._items:
            return None
        if key == "DOWN":
            self._focus.move_next()
            self._follow_selection()
        elif key == "UP":
            self._focus.move_prev()
            self._follow_selection()
        elif key in ("OK", "ENTER"):
            if self._exit_index is not None and self._focus.index == self._exit_index:
                return "QUIT"
            self._on_select(self._focus.index)
        elif key == "BACK":
            return "BACK"
        elif key == "LONG_BACK":
            return "QUIT"
        return None

    def _follow_selection(self, visible: int = 8) -> None:
        idx = self._focus.index
        if idx < self._scroll_offset:
            self._scroll_offset = idx
        elif idx >= self._scroll_offset + visible:
            self._scroll_offset = idx - visible + 1

    def render(self, draw: "ScaledDraw", img: "Image.Image", theme: "Theme") -> None:
        row_h = theme.font_size_sm + theme.padding_y + 4
        top = theme.status_bar_h + theme.padding_y
        bottom = DISPLAY_HEIGHT - HINT_H - theme.padding_y
        content_h = bottom - top
        visible = max(1, content_h // row_h)

        self._follow_selection(visible)

        font = _default_font(theme.font_size_sm)
        icon_font = _load_icon_font(theme.font_size_sm)

        y = top
        for rel_i in range(visible):
            abs_i = self._scroll_offset + rel_i
            if abs_i >= len(self._items):
                break
            item = self._items[abs_i]
            selected = abs_i == self._focus.index

            if selected:
                draw.rectangle([0, y - 2, DISPLAY_WIDTH, y + theme.font_size_sm + 2], fill=STONE_700)

            x = theme.padding_x
            if item.icon:
                draw.text((x, y), item.icon, fill=theme.accent if selected else theme.muted, font=icon_font)
                x += theme.font_size_sm + 4

            draw.text(
                (x, y),
                item.label.upper(),
                fill=theme.fg if selected else theme.muted,
                font=font,
            )
            y += row_h

        draw_scrollbar(
            draw,
            x=DISPLAY_WIDTH - 4,
            y_top=top,
            height=content_h,
            total=len(self._items),
            visible=visible,
            offset=self._scroll_offset,
            accent=theme.accent,
        )

        hints = [("▲▼", "Scroll"), ("OK", "Open")]
        if self._show_exit:
            hints.append(("BACK 1s", "Exit app"))
        else:
            hints.append(("BACK", "Back"))
        render_key_hints(draw, img, hints=hints)
