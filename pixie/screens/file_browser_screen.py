from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, TYPE_CHECKING, Any

from pixie.focus import FocusRing
from pixie.font import load_font, load_icon_font
from pixie.key_hints import render_key_hints, HINT_H
from pixie.primitives import draw_tool_header, draw_alert, HEADER_H
from pixie.tokens import BG_ELEVATED, BG_SECONDARY, STONE_700
from pixie.widgets.scrollbar import draw_scrollbar

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget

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
        if key in ("KEY2", "LONG_OK"):
            return "ACTION"
        if not self._entries:
            if key == "BACK":
                return "BACK"
            return None
        if key == "DOWN":
            self._focus.move_next()
            self._clamp_scroll(8)
        elif key == "UP":
            self._focus.move_prev()
            self._clamp_scroll(8)
        elif key in ("OK", "ENTER"):
            entry = self._entries[self._focus.index]
            if entry.is_dir:
                self._cwd = entry.path
                self._load_entries()
            else:
                self._on_select(entry.path)
        elif key == "BACK":
            if self._cwd == self._root:
                return "BACK"
            self._cwd = self._cwd.parent
            self._load_entries()
        return None

    def _clamp_scroll(self, visible: int) -> None:
        idx = self._focus.index
        if idx < self._scroll:
            self._scroll = idx
        elif idx >= self._scroll + visible:
            self._scroll = idx - visible + 1

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        theme: Any = None,
        hints: list[tuple[str, str]] | None = None,
    ) -> None:
        from pixie.theme_provider import MockThemeProvider
        _t = theme if theme is not None else MockThemeProvider()
        w, h = img.width, img.height
        font = load_font(_t.font_size_sm)
        icon_font = load_icon_font(_t.font_size_sm)

        draw_tool_header(draw, img, self._title)

        crumb_h = _t.font_size_sm + _t.padding_y
        self._render_breadcrumb(draw, font, icon_font, w, HEADER_H, crumb_h, _t)

        row_h = _t.font_size_sm + _t.padding_y + 4
        top = HEADER_H + crumb_h + _t.padding_y
        bottom = h - HINT_H - _t.padding_y
        content_h = bottom - top
        visible = max(1, content_h // row_h)

        self._clamp_scroll(visible)

        # Panel geometry (60/40 split)
        left_w = int(w * 0.60)
        right_x = left_w + 1
        right_w = w - right_x

        if self._error:
            draw_alert(img, (0, top, w, top + 16), self._error, draw=draw, variant="error")
        elif not self._entries:
            self._render_empty(draw, font, top, bottom, w, _t)
        else:
            self._render_entries(draw, font, icon_font, top, row_h, visible, w, _t)
            self._render_divider(draw, left_w, top, bottom)
            draw_scrollbar(
                draw,
                x=left_w - 4,
                y_top=top,
                height=content_h,
                total=len(self._entries),
                visible=visible,
                offset=self._scroll,
                accent=_t.accent,
            )

        footer = hints if hints is not None else [("▲▼", "Scroll"), ("OK", "Open"), ("BACK", "Back")]
        render_key_hints(draw, img, hints=footer, text_color=_t.muted)

    def _render_breadcrumb(self, draw: "RenderTarget", font: Any, icon_font: Any, w: int, y_top: int, crumb_h: int, _t: Any) -> None:
        draw.rectangle([0, y_top, w, y_top + crumb_h], fill=_t.bg)

        badge = f"[{self._mode.upper()}]"
        badge_font = load_font(_t.font_size_xs)
        try:
            badge_w = int(draw.textlength(badge, font=badge_font))
        except Exception:
            badge_w = len(badge) * 5

        max_chars = max(1, (w - badge_w - 12) // max(1, int(_t.font_size_sm * 0.6)))
        crumb = str(self._cwd)
        if len(crumb) > max_chars:
            crumb = "…" + crumb[-(max_chars - 1):]

        y = y_top + (crumb_h - _t.font_size_sm) // 2
        draw.text((4, y), crumb, font=font, fill=_t.muted)

        badge_x = w - badge_w - 4
        badge_y = y_top + (crumb_h - _t.font_size_xs) // 2
        draw.text((badge_x, badge_y), badge, font=badge_font, fill=_t.accent)

    def _render_divider(self, draw: "RenderTarget", x: int, y_top: int, y_bottom: int) -> None:
        draw.line([(x, y_top), (x, y_bottom)], fill=STONE_700, width=1)

    def _render_empty(self, draw: "RenderTarget", font: Any, top: int, bottom: int, w: int, _t: Any) -> None:
        msg = "Empty directory"
        try:
            tw = draw.textlength(msg, font=font)
        except Exception:
            tw = len(msg) * 6
        x = (w - tw) // 2
        y = top + (bottom - top) // 2
        draw.text((x, y), msg, font=font, fill=_t.muted)

    def _render_entries(self, draw: "RenderTarget", font: Any, icon_font: Any, top: int, row_h: int, visible: int, w: int, _t: Any) -> None:
        for i in range(visible):
            abs_i = self._scroll + i
            if abs_i >= len(self._entries):
                break
            entry = self._entries[abs_i]
            focused = abs_i == self._focus.index
            y = top + i * row_h

            if focused:
                draw.rectangle([0, y - 2, w, y + row_h - 2], fill=BG_SECONDARY)

            color = _t.accent if focused else (_t.muted if entry.is_dir else _t.fg)
            icon = _ICON_DIR if entry.is_dir else _ICON_FILE
            label = (entry.name + "/") if entry.is_dir else entry.name

            draw.text((4, y), icon, font=icon_font, fill=color)
            draw.text((4 + row_h, y), label, font=font, fill=color)
