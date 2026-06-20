from __future__ import annotations

import errno
import hashlib
import threading
import time
from enum import Enum, auto
from pathlib import Path
from typing import TYPE_CHECKING


from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    BG_ELEVATED, BG_SECONDARY, TEXT_INVERSE,
)
from flint.ui.focus import FocusRing
from flint.ui.key_hints import render_key_hints, HINT_H as _HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H, draw_alert
from pixie.screens.file_browser_screen import FileBrowserScreen
from flint.ui.theme import Theme
from pixie.widgets.modal import Modal
from pixie.widgets.stat_card import StatCard
from pixie.text_entry import open_text_entry
from pixie.widgets.stats_grid import StatsGrid
from pixie.widgets.string_editor import StringEditor

if TYPE_CHECKING:
    from flint.core.context import FlintContext


class _State(Enum):
    BROWSE = auto()
    ACTION_MENU = auto()
    RENAME = auto()
    MOVE = auto()
    DETAILS = auto()
    EDITOR = auto()
    NEW_FOLDER = auto()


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
        self._editor_path: Path | None = None
        self._lines: list[str] = []
        self._lines_ready: bool = False
        self._editor_dirty: bool = False
        self._editor_error: str | None = None
        self._editor_truncated: bool = False
        self._editor_focus: FocusRing = FocusRing(1)
        self._line_editor: StringEditor | None = None
        self._mkdir_editor: StringEditor | None = None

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

    def is_text_editing(self, ctx) -> bool:
        return (
            self._rename_editor is not None
            or self._mkdir_editor is not None
            or self._line_editor is not None
        )

    def on_key(self, ctx: FlintContext, key: str) -> str | tuple | None:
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
        if self._state == _State.NEW_FOLDER:
            return self._on_key_new_folder(ctx, key)
        if self._state == _State.DETAILS:
            return self._on_key_details(ctx, key)
        if self._state == _State.EDITOR:
            return self._on_key_editor(ctx, key)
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
        if key == "TAB":
            self._enter_action_menu()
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
            self._action_items = ["New Folder", "Rename", "Move", "Details", "Delete"]
        else:
            self._action_items = ["New Folder", "Open/Edit", "Rename", "Move", "Details", "Delete"]
        self._action_focus = FocusRing(len(self._action_items))
        self._state = _State.ACTION_MENU

    def _on_key_action_menu(self, ctx: FlintContext, key: str) -> str | tuple | None:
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
            result = self._dispatch_action(ctx, action)
            if isinstance(result, tuple):
                return result
        return None

    def _dispatch_action(self, ctx: FlintContext, action: str) -> tuple | None:
        entry = self._browser.focused_entry if self._browser else None
        if action == "New Folder":
            push = open_text_entry(
                "New Folder", "",
                self._do_mkdir,
                ctx.capabilities.has_keyboard,
            )
            if push is not None:
                return push
            self._mkdir_editor = StringEditor("")
            self._state = _State.NEW_FOLDER
        elif action == "Rename" and entry:
            self._rename_target = entry.path
            push = open_text_entry(
                "Rename", entry.name,
                self._do_rename,
                ctx.capabilities.has_keyboard,
            )
            if push is not None:
                return push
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
        elif action == "Open/Edit" and entry and not entry.is_dir:
            self._enter_editor_state(entry.path)
        return None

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

    def _enter_editor_state(self, path: Path) -> None:
        self._editor_path = path
        self._lines = []
        self._lines_ready = False
        self._editor_dirty = False
        self._editor_error = None
        self._editor_truncated = False
        self._line_editor = None
        self._state = _State.EDITOR
        threading.Thread(target=self._load_file, args=(path,), daemon=True).start()

    def _load_file(self, path: Path) -> None:
        try:
            raw = path.read_bytes()
            if b"\x00" in raw[:512]:
                self._editor_error = "Binary file — cannot edit"
                self._lines_ready = True
                return
            text = raw.decode("utf-8", errors="replace")
            lines = text.splitlines()
            if len(lines) > 500:
                lines = lines[:500]
                self._editor_truncated = True
            self._lines = lines
        except OSError as exc:
            self._editor_error = str(exc)
        self._editor_focus = FocusRing(max(1, len(self._lines)))
        self._lines_ready = True

    def _on_key_editor(self, ctx: FlintContext, key: str) -> str | None:
        if self._line_editor is not None:
            result = self._line_editor.on_key(key)
            if result is True:   # OK — commit
                idx = self._editor_focus.index
                self._lines[idx] = self._line_editor.value
                self._editor_dirty = True
                self._line_editor = None
            elif result is False:  # BACK — cancel
                self._line_editor = None
            return None

        if key == "BACK":
            if self._editor_dirty:
                self._modal = Modal(
                    "UNSAVED",
                    "Discard changes?",
                    confirm="YES",
                    cancel="NO",
                    on_result=self._on_discard_result,
                )
            else:
                self._state = _State.BROWSE
            return None
        if key in ("TAB", "KEY2"):
            self._save_editor()
            return None
        if key == "UP":
            self._editor_focus.move_prev()
            return None
        if key == "DOWN":
            self._editor_focus.move_next()
            return None
        if key == "OK" and self._lines:
            idx = self._editor_focus.index
            self._line_editor = StringEditor(self._lines[idx])
            return None
        return None

    def _save_editor(self) -> None:
        if self._editor_path is None:
            return
        try:
            self._editor_path.write_text("\n".join(self._lines))
            self._editor_dirty = False
        except OSError as exc:
            self._error = str(exc)
        self._state = _State.BROWSE
        if self._browser:
            self._browser._load_entries()

    def _on_discard_result(self, confirmed: bool) -> None:
        self._modal = None
        if confirmed:
            self._editor_dirty = False
            self._state = _State.BROWSE

    def _render_editor(self, c: ScaledDraw, img, t: Theme) -> None:
        w, h = img.width, img.height
        title = (self._editor_path.name if self._editor_path else "EDITOR")
        if self._editor_dirty:
            title += "  [modified]"
        if self._editor_truncated:
            title += "  [truncated]"
        draw_tool_header(c, img, title)

        font = _default_font(t.font_size_xs)
        top = HEADER_H + 2
        row_h = t.font_size_xs + 3
        visible = max(1, (h - top - _HINT_H - 2) // row_h)

        if self._editor_error:
            draw_alert(img, (0, top, w, top + 16), self._editor_error, draw=c, variant="error")
        elif not self._lines_ready:
            c.text((4, top + 4), "Loading…", fill=t.muted, font=font)
        else:
            scroll = max(0, self._editor_focus.index - visible + 1)
            for i in range(visible):
                abs_i = scroll + i
                if abs_i >= len(self._lines):
                    break
                focused = self._editor_focus.is_focused(abs_i)
                y = top + i * row_h
                if focused:
                    c.rectangle([0, y - 1, w, y + row_h - 1], fill=BG_SECONDARY)
                num = f"{abs_i + 1:3d} "
                line_text = (
                    self._line_editor.display
                    if (focused and self._line_editor)
                    else self._lines[abs_i]
                )
                c.text((2, y), num, fill=t.muted, font=font)
                c.text((26, y), line_text, fill=t.accent if focused else t.fg, font=font)

        if self._line_editor:
            render_key_hints(c, img, hints=[("◄ ►", "Cursor"), ("▲▼", "Char"), ("OK", "Confirm"), ("BACK", "Cancel")], text_color=t.muted)
        else:
            render_key_hints(c, img, hints=[("OK", "Edit"), ("TAB", "Save"), ("▲▼", "Line"), ("BACK", "Cancel")], text_color=t.muted)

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

    def _render_details(self, c: ScaledDraw, img, t: Theme) -> None:
        draw_tool_header(c, img, "DETAILS")
        w, h = img.width, img.height
        font = _default_font(t.font_size_sm)
        name = self._details_path.name if self._details_path else ""
        c.text((4, HEADER_H + 3), name, fill=t.accent, font=font)

        md5_display = (self._details_md5[:8] + "…") if self._details_md5 else "Computing…"

        grid = StatsGrid(cards=[
            StatCard("SIZE",     self._details_size),
            StatCard("MODIFIED", self._details_mtime),
            StatCard("MD5",      md5_display),
            StatCard("CREATED",  self._details_ctime),
        ])
        top = HEADER_H + t.font_size_sm + 8
        grid.render(c, img, rect=(4, top, w - 8, h - top - _HINT_H - 4))

        render_key_hints(c, img, hints=[("BACK", "Back")], text_color=t.muted)

    def _on_key_move(self, ctx: FlintContext, key: str) -> str | None:
        assert self._move_browser is not None
        if key == "BACK":
            self._move_browser = None
            self._move_target = None
            self._state = _State.BROWSE
            return None
        if key in ("TAB", "KEY2", "ACTION"):
            dest_dir = self._move_browser._cwd
            assert self._move_target is not None
            new_path = dest_dir / self._move_target.name
            try:
                self._move_target.rename(new_path)
            except OSError as exc:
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

    def _do_rename(self, new_name: str) -> None:
        new_name = new_name.strip()
        if not new_name or self._rename_target is None:
            self._error = "Name cannot be empty"
            return
        new_path = self._rename_target.parent / new_name
        try:
            self._rename_target.rename(new_path)
        except OSError as exc:
            self._error = str(exc)
        self._rename_target = None
        self._state = _State.BROWSE
        if self._browser:
            self._browser._load_entries()

    def _do_mkdir(self, name: str) -> None:
        name = name.strip()
        if not name:
            self._error = "Name cannot be empty"
            return
        cwd = self._browser._cwd if self._browser else Path.home()
        try:
            (cwd / name).mkdir()
        except OSError as exc:
            self._error = str(exc)
        self._state = _State.BROWSE
        if self._browser:
            self._browser._load_entries()

    def _on_key_rename(self, ctx: FlintContext, key: str) -> str | None:
        assert self._rename_editor is not None
        if key == "BACK":
            self._rename_editor = None
            self._rename_target = None
            self._state = _State.BROWSE
            return None
        if key == "OK":
            self._do_rename(self._rename_editor.value)
            self._rename_editor = None
            return None
        self._rename_editor.on_key(key)
        return None

    def _on_key_new_folder(self, ctx: FlintContext, key: str) -> str | None:
        assert self._mkdir_editor is not None
        if key == "BACK":
            self._mkdir_editor = None
            self._state = _State.BROWSE
            return None
        if key == "OK":
            self._do_mkdir(self._mkdir_editor.value)
            self._mkdir_editor = None
            return None
        self._mkdir_editor.on_key(key)
        return None

    def _render_new_folder(self, c: ScaledDraw, img, t: Theme) -> None:
        assert self._mkdir_editor is not None
        w, h = img.width, img.height
        pad_x, pad_y = 30, 45
        box_x0, box_y0 = pad_x, pad_y
        box_x1, box_y1 = w - pad_x, h - pad_y

        c.rectangle([0, 0, w, h], fill=t.bg)
        c.rectangle([box_x0, box_y0, box_x1, box_y1], fill=BG_ELEVATED)
        c.rectangle([box_x0, box_y0, box_x1, box_y1], outline=t.muted, width=1)

        font = _default_font(t.font_size_sm)
        c.text((box_x0 + 8, box_y0 + 4), "NEW FOLDER", fill=t.accent, font=font)
        c.line([(box_x0, box_y0 + 16), (box_x1, box_y0 + 16)], fill=t.muted, width=1)
        c.text((box_x0 + 8, box_y0 + 22), self._mkdir_editor.display, fill=t.fg, font=font)

        render_key_hints(c, img, hints=[("◄ ►", "Cursor"), ("▲▼", "Char"), ("OK", "Create"), ("BACK", "Cancel")], text_color=t.muted)

    def _render_action_menu(self, c: ScaledDraw, img, t: Theme) -> None:
        w, h = img.width, img.height
        pad_x, pad_y = 40, 30
        box_x0, box_y0 = pad_x, pad_y
        box_x1, box_y1 = w - pad_x, h - pad_y

        c.rectangle([0, 0, w, h], fill=t.bg)
        c.rectangle([box_x0, box_y0, box_x1, box_y1], fill=BG_ELEVATED)
        c.rectangle([box_x0, box_y0, box_x1, box_y1], outline=t.muted, width=1)

        font = _default_font(t.font_size_sm)
        c.text((box_x0 + 8, box_y0 + 4), "ACTIONS", fill=t.accent, font=font)
        c.line([(box_x0, box_y0 + 16), (box_x1, box_y0 + 16)], fill=t.muted, width=1)

        row_h = t.font_size_sm + 4
        y = box_y0 + 20
        for i, item in enumerate(self._action_items):
            focused = self._action_focus.is_focused(i)
            if focused:
                c.rectangle([box_x0 + 2, y - 1, box_x1 - 2, y + row_h - 1], fill=t.accent)
            c.text(
                (box_x0 + 8, y),
                item,
                font=font,
                fill=TEXT_INVERSE if focused else t.fg,
            )
            y += row_h

        render_key_hints(c, img, hints=[("▲▼", "Select"), ("OK", "Confirm"), ("BACK", "Cancel")], text_color=t.muted)

    def _render_rename(self, c: ScaledDraw, img, t: Theme) -> None:
        assert self._rename_editor is not None
        w, h = img.width, img.height
        pad_x, pad_y = 30, 45
        box_x0, box_y0 = pad_x, pad_y
        box_x1, box_y1 = w - pad_x, h - pad_y

        c.rectangle([0, 0, w, h], fill=t.bg)
        c.rectangle([box_x0, box_y0, box_x1, box_y1], fill=BG_ELEVATED)
        c.rectangle([box_x0, box_y0, box_x1, box_y1], outline=t.muted, width=1)

        font = _default_font(t.font_size_sm)
        c.text((box_x0 + 8, box_y0 + 4), "RENAME", fill=t.accent, font=font)
        c.line([(box_x0, box_y0 + 16), (box_x1, box_y0 + 16)], fill=t.muted, width=1)
        c.text((box_x0 + 8, box_y0 + 22), self._rename_editor.display, fill=t.fg, font=font)

        render_key_hints(c, img, hints=[("◄ ►", "Cursor"), ("▲▼", "Char"), ("OK", "Save"), ("BACK", "Cancel")], text_color=t.muted)

    def render(self, c: ScaledDraw, img, theme: Theme | None = None) -> None:
        t = theme or Theme()
        if self._state == _State.BROWSE:
            assert self._browser is not None
            self._browser.render(c, img, t, hints=[("OK", "Open"), ("TAB", "Actions"), ("▲▼", "Scroll"), ("BACK", "Back")])
        elif self._state == _State.ACTION_MENU:
            assert self._browser is not None
            self._browser.render(c, img, t)
            self._render_action_menu(c, img, t)
        elif self._state == _State.RENAME:
            assert self._browser is not None
            self._browser.render(c, img, t)
            self._render_rename(c, img, t)
        elif self._state == _State.NEW_FOLDER:
            assert self._browser is not None
            self._browser.render(c, img, t)
            self._render_new_folder(c, img, t)
        elif self._state == _State.MOVE:
            assert self._move_browser is not None
            self._move_browser.render(c, img, t, hints=[("OK", "Enter"), ("TAB", "Move here"), ("▲▼", "Scroll"), ("BACK", "Cancel")])
        elif self._state == _State.DETAILS:
            self._render_details(c, img, t)
        elif self._state == _State.EDITOR:
            self._render_editor(c, img, t)

        if self._modal and self._modal.active:
            self._modal.render(c, img)
        elif self._error:
            draw_alert(img, (0, 0, img.width, 16), self._error, draw=c, variant="error")
