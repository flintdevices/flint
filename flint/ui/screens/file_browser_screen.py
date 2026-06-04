from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, TYPE_CHECKING

from flint.display.config import _default_font
from flint.display.theme import (
    BG_SECONDARY, CYAN_500,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED,
    load_icon_font as _load_icon_font,
)
from flint.ui.focus import FocusRing
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, draw_alert, HEADER_H
from flint.ui.widgets.scrollbar import draw_scrollbar

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw
    from flint.ui.theme import Theme

_ICON_DIR  = chr(0xF07B)  # fa-folder
_ICON_FILE = chr(0xF15B)  # fa-file


@dataclass
class _Entry:
    name: str
    path: Path
    is_dir: bool


class FileBrowserScreen:
    def __init__(
        self,
        root: Path = Path.home(),
        on_select: Callable[[Path], None] = lambda _: None,
        *,
        mode: str = "file",
        filter: str | None = None,
        title: str = "FILES",
    ) -> None:
        self._root = root
        self._on_select = on_select
        self._mode = mode
        self._filter = filter
        self._title = title
        self._cwd = root
        self._entries: list[_Entry] = []
        self._focus = FocusRing(1)
        self._scroll = 0
        self._error: str | None = None
        self._load_entries()

    @property
    def module_name(self) -> str:
        return self._title

    def _load_entries(self) -> None:
        self._error = None
        try:
            children = sorted(self._cwd.iterdir(), key=lambda p: p.name.lower())
        except (PermissionError, OSError) as exc:
            self._error = str(exc)
            self._entries = []
            self._focus = FocusRing(1)
            return

        dirs = [_Entry(p.name, p, True) for p in children if p.is_dir()]

        if self._mode == "dir":
            entries = dirs
        else:
            if self._filter is None:
                files = [_Entry(p.name, p, False) for p in children if p.is_file()]
            else:
                files = [_Entry(p.name, p, False) for p in children if p.is_file() and p.suffix == self._filter]
            entries = dirs + files

        if self._cwd != Path("/"):
            entries = [_Entry("..", self._cwd.parent, True)] + entries

        self._entries = entries
        self._focus = FocusRing(max(1, len(entries)))
        self._scroll = 0

    @property
    def focused_entry(self) -> "_Entry | None":
        if not self._entries:
            return None
        return self._entries[self._focus.index]

    def on_key(self, key: str) -> str | None:
        if key == "UP":
            self._focus.move_prev()
            self._clamp_scroll()
            return None
        if key == "DOWN":
            self._focus.move_next()
            self._clamp_scroll()
            return None
        if key == "OK":
            return self._handle_ok()
        if key == "BACK":
            return self._handle_back()
        if key in ("KEY2", "LONG_OK"):
            return "ACTION"
        return None

    def _handle_ok(self) -> str | None:
        if not self._entries:
            return None
        entry = self._entries[self._focus.index]
        if entry.is_dir:
            self._cwd = entry.path
            self._load_entries()
        else:
            self._on_select(entry.path)
        return None

    def _handle_back(self) -> str | None:
        if self._cwd == self._root:
            return "BACK"
        self._cwd = self._cwd.parent
        self._load_entries()
        return None

    def _clamp_scroll(self, visible: int = 8) -> None:
        idx = self._focus.index
        if idx < self._scroll:
            self._scroll = idx
        elif idx >= self._scroll + visible:
            self._scroll = idx - visible + 1

    def render(
        self,
        draw: "ScaledDraw",
        img: "Image.Image",
        theme: "Theme",
        hints: list[tuple[str, str]] | None = None,
    ) -> None:
        w, h = img.width, img.height
        font = _default_font(theme.font_size_sm)
        icon_font = _load_icon_font(theme.font_size_sm)

        draw_tool_header(draw, img, self._title)

        crumb_h = theme.font_size_sm + theme.padding_y
        self._render_breadcrumb(draw, font, w, HEADER_H, crumb_h)

        row_h = theme.font_size_sm + theme.padding_y + 4
        top = HEADER_H + crumb_h + theme.padding_y
        bottom = h - HINT_H - theme.padding_y
        content_h = bottom - top
        visible = max(1, content_h // row_h)

        self._clamp_scroll(visible)

        if self._error:
            draw_alert(img, (0, top, w, top + 16), self._error, variant="error")
        elif not self._entries:
            self._render_empty(draw, font, top, bottom, w)
        else:
            self._render_entries(draw, font, icon_font, top, row_h, visible, w)
            draw_scrollbar(
                draw,
                x=w - 4,
                y_top=top,
                height=content_h,
                total=len(self._entries),
                visible=visible,
                offset=self._scroll,
                accent=theme.accent,
            )

        footer = hints if hints is not None else [("▲▼", "Scroll"), ("OK", "Open"), ("BACK", "Back")]
        render_key_hints(draw, img, hints=footer)

    def _render_breadcrumb(self, draw: "ScaledDraw", font, w: int, y_top: int, crumb_h: int) -> None:
        crumb = str(self._cwd)
        max_chars = (w - 8) // 6
        if len(crumb) > max_chars:
            crumb = "…" + crumb[-(max_chars - 1):]
        y = y_top + (crumb_h - font.size) // 2
        draw.text((4, y), crumb, font=font, fill=TEXT_SECONDARY)

    def _render_empty(self, draw: "ScaledDraw", font, top: int, bottom: int, w: int) -> None:
        msg = "Empty directory"
        try:
            tw = draw.textlength(msg, font=font)
        except Exception:
            tw = len(msg) * 6
        x = (w - tw) // 2
        y = top + (bottom - top) // 2
        draw.text((x, y), msg, font=font, fill=TEXT_MUTED)

    def _render_entries(self, draw: "ScaledDraw", font, icon_font, top: int, row_h: int, visible: int, w: int) -> None:
        for i in range(visible):
            abs_i = self._scroll + i
            if abs_i >= len(self._entries):
                break
            entry = self._entries[abs_i]
            focused = abs_i == self._focus.index
            y = top + i * row_h

            if focused:
                draw.rectangle([0, y - 2, w, y + row_h - 2], fill=BG_SECONDARY)

            color = CYAN_500 if focused else (TEXT_SECONDARY if entry.is_dir else TEXT_PRIMARY)
            icon = _ICON_DIR if entry.is_dir else _ICON_FILE
            label = (entry.name + "/") if entry.is_dir else entry.name

            draw.text((4, y), icon, font=icon_font, fill=color)
            draw.text((4 + row_h, y), label, font=font, fill=color)
