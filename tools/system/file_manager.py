from __future__ import annotations

from enum import Enum, auto
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    BG_ELEVATED, CYAN_500, STONE_700, TEXT_INVERSE, TEXT_MUTED, TEXT_PRIMARY,
    TEXT_SIZE, VOID,
)
from flint.ui.focus import FocusRing
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.screens.file_browser_screen import FileBrowserScreen

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from flint.ui.theme import Theme


class _State(Enum):
    BROWSE = auto()
    ACTION_MENU = auto()
    RENAME = auto()
    MOVE = auto()
    DETAILS = auto()
    EDITOR = auto()


@flint_tool
class FileManagerTool:
    id = "file_manager"
    name = "File Manager"
    category = "System"
    icon = chr(0xF07C)  # fa-folder-open

    def __init__(self) -> None:
        self._root: Path = Path.home()
        self._state: _State = _State.BROWSE
        self._browser: FileBrowserScreen | None = None
        self._ctx: FlintContext | None = None
        self._action_items: list[str] = []
        self._action_focus: FocusRing = FocusRing(1)

    def init(self, ctx: FlintContext) -> None:
        self._ctx = ctx
        self._state = _State.BROWSE
        self._browser = FileBrowserScreen(
            root=self._root,
            title="FILE MANAGER",
        )

    def deinit(self, ctx: FlintContext) -> None:
        self._browser = None
        self._state = _State.BROWSE

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if self._state == _State.BROWSE:
            return self._on_key_browse(ctx, key)
        if self._state == _State.ACTION_MENU:
            return self._on_key_action_menu(ctx, key)
        return None

    def _on_key_browse(self, ctx: FlintContext, key: str) -> str | None:
        assert self._browser is not None
        if key == "BACK":
            result = self._browser.on_key("BACK")
            if result == "BACK":
                return "BACK"
            return None
        result = self._browser.on_key(key)
        if result == "ACTION":
            self._enter_action_menu()
        elif key == "OK" and self._browser.focused_entry and not self._browser.focused_entry.is_dir:
            self._enter_action_menu()
        return None

    def _enter_action_menu(self) -> None:
        entry = self._browser.focused_entry if self._browser else None
        is_dir = entry.is_dir if entry else True
        if is_dir:
            self._action_items = ["Rename", "Move", "Details", "Delete"]
        else:
            self._action_items = ["Open/Edit", "Rename", "Move", "Details", "Delete"]
        self._action_focus = FocusRing(len(self._action_items))
        self._state = _State.ACTION_MENU

    def _on_key_action_menu(self, ctx: FlintContext, key: str) -> str | None:
        if key == "BACK":
            self._state = _State.BROWSE
            return None
        if key == "UP":
            self._action_focus.move_prev()
            return None
        if key == "DOWN":
            self._action_focus.move_next()
            return None
        if key == "OK":
            action = self._action_items[self._action_focus.index]
            self._dispatch_action(ctx, action)
        return None

    def _dispatch_action(self, ctx: FlintContext, action: str) -> None:
        if action == "Rename":
            self._state = _State.RENAME
        elif action == "Move":
            self._state = _State.MOVE
        elif action == "Details":
            self._state = _State.DETAILS
        elif action == "Delete":
            self._state = _State.BROWSE  # placeholder — Task 7 fills this
        elif action == "Open/Edit":
            self._state = _State.EDITOR

    def _render_action_menu(self, draw: ScaledDraw, img: Image.Image, theme: object) -> None:
        w, h = img.width, img.height
        pad_x, pad_y = 40, 30
        box_x0, box_y0 = pad_x, pad_y
        box_x1, box_y1 = w - pad_x, h - pad_y

        draw.rectangle([0, 0, w, h], fill=VOID)
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], fill=BG_ELEVATED)
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], outline=STONE_700, width=1)

        font = _default_font(TEXT_SIZE["sm"])
        draw.text((box_x0 + 8, box_y0 + 4), "ACTIONS", fill=CYAN_500, font=font)
        draw.line([(box_x0, box_y0 + 16), (box_x1, box_y0 + 16)], fill=STONE_700, width=1)

        row_h = TEXT_SIZE["sm"] + 4
        y = box_y0 + 20
        for i, item in enumerate(self._action_items):
            focused = self._action_focus.is_focused(i)
            if focused:
                draw.rectangle([box_x0 + 2, y - 1, box_x1 - 2, y + row_h - 1], fill=CYAN_500)
            draw.text(
                (box_x0 + 8, y),
                item,
                font=font,
                fill=TEXT_INVERSE if focused else TEXT_PRIMARY,
            )
            y += row_h

        render_key_hints(draw, img, hints=[("▲▼", "Select"), ("OK", "Confirm"), ("BACK", "Cancel")])

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Theme = None) -> None:
        from flint.ui.theme import Theme as _Theme
        t = theme or _Theme()
        if self._state == _State.BROWSE:
            assert self._browser is not None
            self._browser.render(draw, img, t)
        elif self._state == _State.ACTION_MENU:
            assert self._browser is not None
            self._browser.render(draw, img, t)
            self._render_action_menu(draw, img, t)
