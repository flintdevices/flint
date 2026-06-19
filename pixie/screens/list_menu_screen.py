from __future__ import annotations
from dataclasses import dataclass, field
from typing import Callable, TYPE_CHECKING, Any

from pixie.focus import FocusRing
from pixie.font import load_font, load_bold_font, load_icon_font
from pixie.key_hints import render_key_hints, HINT_H
from pixie.tokens import STONE_700, TEXT_ACCENT
from pixie.widgets.scrollbar import draw_scrollbar

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget

_EXIT_ICON = chr(0xF011)  # fa-power-off


@dataclass
class ListItem:
    label: str
    icon: str | None = None
    sublabel: str | None = None
    badge: str | None = None
    right_text: str | None = None


# Backward-compat alias
ListMenuItem = ListItem


class ListMenuScreen:
    def __init__(
        self,
        items: list[ListItem],
        on_select: Callable[[int], None],
        module_name: str = "",
        show_exit: bool = False,
    ) -> None:
        self._on_select = on_select
        self._module_name = module_name
        self._show_exit = show_exit
        self._exit_index: int | None = None
        if show_exit:
            self._items = list(items) + [ListItem(label="Exit", icon=_EXIT_ICON)]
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

    def render(self, draw: "RenderTarget", img: "Image.Image", theme: Any) -> None:
        w, h = img.width, img.height

        has_sublabel = any(item.sublabel for item in self._items)
        row_h = (theme.font_size_sm + theme.padding_y + 4) + (theme.font_size_sm - 2 if has_sublabel else 0)

        top = theme.status_bar_h + theme.padding_y
        bottom = h - HINT_H - theme.padding_y
        content_h = bottom - top
        visible = max(1, content_h // row_h)

        self._follow_selection(visible)

        font = load_font(theme.font_size_sm)
        bold_font = load_bold_font(theme.font_size_sm)
        icon_font = load_icon_font(theme.font_size_sm)
        sub_font = load_font(max(8, theme.font_size_sm - 2))

        y = top
        for rel_i in range(visible):
            abs_i = self._scroll_offset + rel_i
            if abs_i >= len(self._items):
                break
            item = self._items[abs_i]
            selected = abs_i == self._focus.index

            if selected:
                draw.rectangle([0, y - 2, w, y + row_h - 2], fill=STONE_700)

            x = theme.padding_x
            if item.icon:
                draw.text(
                    (x, y),
                    item.icon,
                    fill=theme.accent if selected else theme.muted,
                    font=icon_font,
                )
                x += theme.font_size_sm + 4

            label_font = bold_font if selected else font
            draw.text(
                (x, y),
                item.label.upper(),
                fill=theme.fg if selected else theme.muted,
                font=label_font,
            )

            # right_text — pinned to right margin
            if item.right_text:
                try:
                    rw = int(draw.textlength(item.right_text, font=sub_font))
                except Exception:
                    rw = len(item.right_text) * 5
                draw.text(
                    (w - rw - theme.padding_x, y),
                    item.right_text,
                    fill=theme.accent if selected else theme.muted,
                    font=sub_font,
                )

            # badge — to the left of right_text
            if item.badge:
                try:
                    bw = int(draw.textlength(item.badge, font=sub_font))
                except Exception:
                    bw = len(item.badge) * 5
                right_x = w - theme.padding_x
                if item.right_text:
                    try:
                        right_x -= int(draw.textlength(item.right_text, font=sub_font)) + 6
                    except Exception:
                        right_x -= len(item.right_text) * 5 + 6
                draw.text(
                    (right_x - bw - 4, y),
                    item.badge,
                    fill=TEXT_ACCENT,
                    font=sub_font,
                )

            # sublabel — second line, muted, smaller
            if item.sublabel:
                draw.text(
                    (x, y + theme.font_size_sm),
                    item.sublabel,
                    fill=theme.muted,
                    font=sub_font,
                )

            y += row_h

        draw_scrollbar(
            draw,
            x=w - 4,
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
