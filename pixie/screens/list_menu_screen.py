from __future__ import annotations
from dataclasses import dataclass
from typing import Callable, TYPE_CHECKING, Any, Sequence

from pixie.focus import FocusRing
from pixie.font import load_font, load_bold_font, load_icon_font
from pixie.i18n import tr
from pixie.key_hints import render_key_hints, HINT_H
from pixie.action_bar import ACTION_BAR_H, render_action_bar
from pixie.tokens import STONE_600, TEXT_ACCENT, TEXT_MUTED, TEXT_SECONDARY, BG_ELEVATED
from pixie.primitives import draw_shadow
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
    value: str | None = None
    choices: list[str] | None = None
    on_change: Callable[[str], None] | None = None


# Backward-compat alias
ListMenuItem = ListItem


class ListMenuScreen:
    def __init__(
        self,
        items: list[ListItem],
        on_select: Callable[[int], None],
        module_name: str = "",
        show_exit: bool = False,
        actions: Sequence[str | None] | None = None,
        slot_centers: Sequence[int] | None = None,
        slot_key_labels: Sequence[str] | None = None,
    ) -> None:
        # ADR-0022: when set, the footer is the positional action bar (labels
        # over keys 4–8) instead of the text hints. The host may reassign
        # ``actions`` between frames (e.g. Start/Stop) and handles KEY1…KEY5.
        # slot_centers/slot_key_labels let a board without 5 Cardputer-style
        # number-row keys (e.g. Flipper One) override the bar's geometry and
        # key-label prefix; None keeps today's exact Cardputer behavior.
        self.actions = actions
        self.slot_centers = slot_centers
        self.slot_key_labels = slot_key_labels
        self._on_select = on_select
        self._module_name = module_name
        self._show_exit = show_exit
        self._exit_index: int | None = None
        if show_exit:
            self._items = list(items) + [ListItem(label=tr("Exit"), icon=_EXIT_ICON)]
            self._exit_index = len(self._items) - 1
        else:
            self._items = list(items)
        self._focus = FocusRing(max(1, len(self._items)))
        self._scroll_offset = 0

    @property
    def module_name(self) -> str:
        return self._module_name

    @property
    def index(self) -> int:
        return self._focus.index

    def select(self, index: int) -> None:
        """Move focus to `index` (clamped) without going through on_key.

        For a caller that embeds this screen as one state among several (e.g. a
        tool returning here after a sub-flow) and needs to restore the row the
        user had focused before leaving.
        """
        self._focus.select(index)
        self._follow_selection()

    def _cycle_item(self, item: ListItem, direction: int) -> None:
        if not item.choices:
            return
        current = item.value if item.value in item.choices else item.choices[0]
        idx = (item.choices.index(current) + direction) % len(item.choices)
        item.value = item.choices[idx]
        if item.on_change:
            item.on_change(item.value)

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
            item = self._items[self._focus.index]
            if item.choices:
                self._cycle_item(item, 1)
            else:
                self._on_select(self._focus.index)
        elif key == "RIGHT":
            item = self._items[self._focus.index]
            if item.choices:
                self._cycle_item(item, 1)
        elif key == "LEFT":
            item = self._items[self._focus.index]
            if item.choices:
                self._cycle_item(item, -1)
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
        # ADR-0023: the action bar is taller than the text-hint footer, so a
        # screen with slot actions must reserve the larger footprint.
        footer_reserve = ACTION_BAR_H + 1 if self.actions is not None else HINT_H + theme.padding_y
        bottom = h - footer_reserve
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
                row_y0 = y - 2
                row_y1 = y + row_h - 3
                draw.rectangle([(0, row_y0), (w - 1, row_y1)], fill=BG_ELEVATED)
                draw.line([(0, row_y0), (w - 1, row_y0)], fill=STONE_600, width=1)
                draw_shadow(draw, (0, row_y0, w - 1, row_y1), level=1)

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
                fill=theme.fg if selected else TEXT_SECONDARY,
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

            # inline cycling value: < value >
            if item.choices is not None:
                bracket_color = TEXT_ACCENT if selected else TEXT_MUTED
                val_text = item.value or ""
                display = f"< {val_text} >"
                try:
                    cw = int(draw.textlength(display, font=sub_font))
                except Exception:
                    cw = len(display) * 5
                cx = w - cw - theme.padding_x
                try:
                    lbw = int(draw.textlength("< ", font=sub_font))
                    vw = int(draw.textlength(val_text, font=sub_font))
                except Exception:
                    lbw = 4
                    vw = len(val_text) * 5
                draw.text((cx, y), "< ", fill=bracket_color, font=sub_font)
                draw.text((cx + lbw, y), val_text, fill=theme.fg if selected else theme.muted, font=sub_font)
                draw.text((cx + lbw + vw, y), " >", fill=bracket_color, font=sub_font)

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

        if self.actions is not None:
            render_action_bar(
                draw, img, self.actions,
                base_centers=self.slot_centers, key_labels=self.slot_key_labels,
            )
            return
        focused_item = self._items[self._focus.index] if self._items else None
        if focused_item and focused_item.choices:
            hints = [("▲▼", tr("Scroll")), ("◄ ►", tr("Cycle"))]
        else:
            hints = [("▲▼", tr("Scroll")), ("OK", tr("Open"))]
        if self._show_exit:
            hints.append(("ESC 1s", tr("Exit app")))
        else:
            hints.append(("ESC", tr("Back")))
        render_key_hints(draw, img, hints=hints)
