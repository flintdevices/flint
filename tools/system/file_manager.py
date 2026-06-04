from __future__ import annotations

import hashlib
import threading
import time
from enum import Enum, auto
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    BG_ELEVATED, CYAN_500, STONE_700, TEXT_INVERSE, TEXT_PRIMARY,
    TEXT_SIZE, VOID,
)
from flint.ui.focus import FocusRing
from flint.ui.key_hints import render_key_hints
from flint.ui.screens.file_browser_screen import FileBrowserScreen
from flint.ui.widgets.modal import Modal
from flint.ui.widgets.string_editor import StringEditor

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
        self._rename_editor: StringEditor | None = None
        self._rename_target: Path | None = None
        self._error: str | None = None
        self._modal: Modal | None = None
        self._delete_target: Path | None = None
        self._move_browser: FileBrowserScreen | None = None
        self._move_target: Path | None = None
        self._details_path: Path | None = None
        self._details_size: str = ""
        self._details_mtime: str = ""
        self._details_ctime: str = ""
        self._details_md5: str | None = None
        self._details_ready: bool = False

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
        if self._modal and self._modal.active:
            self._modal.on_key(key)
            return None
        if self._state == _State.BROWSE:
            return self._on_key_browse(ctx, key)
        if self._state == _State.ACTION_MENU:
            return self._on_key_action_menu(ctx, key)
        if self._state == _State.RENAME:
            return self._on_key_rename(ctx, key)
        if self._state == _State.MOVE:
            return self._on_key_move(ctx, key)
        if self._state == _State.DETAILS:
            return self._on_key_details(ctx, key)
        return None

    def _on_key_browse(self, ctx: FlintContext, key: str) -> str | None:
        if self._error:
            self._error = None
            return None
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
        entry = self._browser.focused_entry if self._browser else None
        if action == "Rename" and entry:
            self._rename_target = entry.path
            self._rename_editor = StringEditor(entry.name)
            self._state = _State.RENAME
        elif action == "Move" and entry:
            self._move_target = entry.path
            self._move_browser = FileBrowserScreen(
                root=self._browser._cwd if self._browser else Path.home(),
                title=f"MOVE: {entry.name}",
                mode="dir",
            )
            self._state = _State.MOVE
        elif action == "Details" and entry:
            self._enter_details(entry.path)
        elif action == "Delete" and entry:
            self._delete_target = entry.path
            label = entry.name + ("/" if entry.is_dir else "")
            self._modal = Modal(
                "DELETE",
                f"Delete {label}?\nThis cannot be undone.",
                confirm="YES",
                cancel="NO",
                on_result=self._on_delete_result,
            )
        elif action == "Open/Edit":
            self._state = _State.EDITOR

    def _on_delete_result(self, confirmed: bool) -> None:
        self._modal = None
        if not confirmed or self._delete_target is None:
            self._delete_target = None
            self._state = _State.BROWSE
            return
        target = self._delete_target
        self._delete_target = None
        try:
            if target.is_dir():
                target.rmdir()
            else:
                target.unlink()
        except OSError as exc:
            msg = str(exc)
            if "Directory not empty" in msg or exc.errno == 39:
                self._error = "Directory not empty"
            else:
                self._error = msg
        if self._browser:
            self._browser._load_entries()
        self._state = _State.BROWSE

    def _enter_details(self, path: Path) -> None:
        self._details_path = path
        self._details_md5 = None
        self._details_ready = False
        try:
            stat = path.stat()
            size = stat.st_size
            if size < 1024:
                self._details_size = f"{size} B"
            elif size < 1024 * 1024:
                self._details_size = f"{size / 1024:.1f} KB"
            else:
                self._details_size = f"{size / (1024*1024):.1f} MB"
            self._details_mtime = time.strftime("%b %d %H:%M", time.localtime(stat.st_mtime))
            self._details_ctime = time.strftime("%b %d %H:%M", time.localtime(stat.st_ctime))
        except OSError:
            self._details_size = "?"
            self._details_mtime = "?"
            self._details_ctime = "?"
        self._state = _State.DETAILS
        if path.is_file():
            threading.Thread(target=self._compute_md5, args=(path,), daemon=True).start()
        else:
            self._details_md5 = "N/A"
            self._details_ready = True

    def _compute_md5(self, path: Path) -> None:
        try:
            h = hashlib.md5()
            with path.open("rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
            self._details_md5 = h.hexdigest()
        except OSError:
            self._details_md5 = "error"
        self._details_ready = True

    def _on_key_details(self, ctx: FlintContext, key: str) -> str | None:
        if key == "BACK":
            self._state = _State.BROWSE
        return None

    def _render_details(self, draw: ScaledDraw, img: Image.Image, theme: object) -> None:
        from flint.display.config import _default_font as _dfont
        from flint.display.theme import TEXT_SIZE, CYAN_500
        from flint.ui.key_hints import HINT_H as _HINT_H
        from flint.ui.primitives import draw_tool_header, HEADER_H
        from flint.ui.widgets.stat_card import StatCard
        from flint.ui.widgets.stats_grid import StatsGrid

        draw_tool_header(draw, img, "DETAILS")
        w, h = img.width, img.height
        font = _dfont(TEXT_SIZE["sm"])
        name = self._details_path.name if self._details_path else ""
        draw.text((4, HEADER_H + 3), name, fill=CYAN_500, font=font)

        md5_display = (self._details_md5[:8] + "…") if self._details_md5 else "Computing…"

        grid = StatsGrid(cards=[
            StatCard("SIZE",     self._details_size),
            StatCard("MODIFIED", self._details_mtime),
            StatCard("MD5",      md5_display),
            StatCard("CREATED",  self._details_ctime),
        ])
        top = HEADER_H + TEXT_SIZE["sm"] + 8
        grid.render(draw, img, rect=(4, top, w - 8, h - top - _HINT_H - 4))

        render_key_hints(draw, img, hints=[("BACK", "Back")])

    def _on_key_move(self, ctx: FlintContext, key: str) -> str | None:
        assert self._move_browser is not None
        if key == "BACK":
            self._move_browser = None
            self._move_target = None
            self._state = _State.BROWSE
            return None
        if key in ("KEY1", "ACTION"):
            dest_dir = self._move_browser._cwd
            assert self._move_target is not None
            new_path = dest_dir / self._move_target.name
            try:
                self._move_target.rename(new_path)
            except OSError as exc:
                import errno
                if exc.errno == errno.EXDEV:
                    self._error = "Cannot move across devices"
                else:
                    self._error = str(exc)
            self._move_browser = None
            self._move_target = None
            self._state = _State.BROWSE
            if self._browser:
                self._browser._load_entries()
            return None
        self._move_browser.on_key(key)
        return None

    def _on_key_rename(self, ctx: FlintContext, key: str) -> str | None:
        assert self._rename_editor is not None
        if key == "BACK":
            self._rename_editor = None
            self._rename_target = None
            self._state = _State.BROWSE
            return None
        if key == "OK":
            new_name = self._rename_editor.value.strip()
            if not new_name:
                self._error = "Name cannot be empty"
                return None
            assert self._rename_target is not None
            new_path = self._rename_target.parent / new_name
            try:
                self._rename_target.rename(new_path)
            except OSError as exc:
                self._error = str(exc)
                return None
            self._rename_editor = None
            self._rename_target = None
            self._state = _State.BROWSE
            if self._browser:
                self._browser._load_entries()
            return None
        self._rename_editor.on_key(key)
        return None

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

    def _render_rename(self, draw: ScaledDraw, img: Image.Image, theme: object) -> None:
        assert self._rename_editor is not None
        w, h = img.width, img.height
        pad_x, pad_y = 30, 45
        box_x0, box_y0 = pad_x, pad_y
        box_x1, box_y1 = w - pad_x, h - pad_y

        draw.rectangle([0, 0, w, h], fill=VOID)
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], fill=BG_ELEVATED)
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], outline=STONE_700, width=1)

        font = _default_font(TEXT_SIZE["sm"])
        draw.text((box_x0 + 8, box_y0 + 4), "RENAME", fill=CYAN_500, font=font)
        draw.line([(box_x0, box_y0 + 16), (box_x1, box_y0 + 16)], fill=STONE_700, width=1)
        draw.text((box_x0 + 8, box_y0 + 22), self._rename_editor.display, fill=TEXT_PRIMARY, font=font)

        render_key_hints(draw, img, hints=[("◄►", "Cursor"), ("▲▼", "Char"), ("OK", "Save"), ("BACK", "Cancel")])

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Theme = None) -> None:
        from flint.ui.primitives import draw_alert
        from flint.ui.theme import Theme as _Theme
        t = theme or _Theme()
        if self._state == _State.BROWSE:
            assert self._browser is not None
            self._browser.render(draw, img, t)
        elif self._state == _State.ACTION_MENU:
            assert self._browser is not None
            self._browser.render(draw, img, t)
            self._render_action_menu(draw, img, t)
        elif self._state == _State.RENAME:
            assert self._browser is not None
            self._browser.render(draw, img, t)
            self._render_rename(draw, img, t)
        elif self._state == _State.MOVE:
            assert self._move_browser is not None
            self._move_browser.render(draw, img, t)
            render_key_hints(draw, img, hints=[("▲▼", "Scroll"), ("OK", "Enter"), ("KEY1", "Move here"), ("BACK", "Cancel")])
        elif self._state == _State.DETAILS:
            self._render_details(draw, img, t)

        if self._modal and self._modal.active:
            self._modal.render(draw, img)
        elif self._error:
            draw_alert(img, (0, 0, img.width, 16), self._error, variant="error")
