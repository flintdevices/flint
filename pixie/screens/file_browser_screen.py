from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, TYPE_CHECKING, Any, Sequence

from pixie.focus import FocusRing
from pixie.font import load_font, load_icon_font
from pixie.key_hints import render_key_hints, HINT_H
from pixie.action_bar import ACTION_BAR_H, render_action_bar
from pixie.primitives import draw_tool_header, draw_alert, HEADER_H
from pixie.tokens import BG_ELEVATED, STONE_700
from pixie.widgets.scrollbar import draw_scrollbar
from pixie.i18n import tr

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
        bounded: bool = False,
    ) -> None:
        self._root = root
        self._on_select = on_select
        self._mode = mode
        self._filter = filter
        self._title = title
        self._bounded = bounded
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

        at_boundary = self._bounded and self._cwd == self._root
        if self._cwd != Path("/") and not at_boundary:
            entries = [_Entry("..", self._cwd.parent, True)] + entries

        self._entries = entries
        self._focus = FocusRing(max(1, len(entries)))
        self._scroll = 0

    @property
    def focused_entry(self) -> "_Entry | None":
        if not self._entries:
            return None
        return self._entries[self._focus.index]

    @property
    def entry_names(self) -> list[str]:
        """Current directory's listing, folders suffixed with '/' — mainly for tests."""
        return [e.name + ("/" if e.is_dir else "") for e in self._entries]

    @property
    def cwd(self) -> Path:
        return self._cwd

    def open_path(self, path: Path) -> None:
        """Jump directly to `path` (a directory under root) and reload it.

        For a caller that needs to return to a specific folder from outside
        the normal OK/BACK navigation — e.g. after closing a file opened from
        here, or after a delete/download that may have changed its contents.
        """
        self._cwd = path
        self._load_entries()

    def refresh(self) -> None:
        """Reload the current directory's entries in place."""
        self._load_entries()

    def on_key(self, key: str) -> str | None:
        # Slot 1 (physical key 4, ADR-0022) or a long OK press opens the
        # host's action menu for the focused entry.
        if key in ("KEY1", "LONG_OK"):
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
        actions: Sequence[str | None] | None = None,
        slot_centers: Sequence[int] | None = None,
        slot_key_labels: Sequence[str] | None = None,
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
        # ADR-0023: the action bar is taller than the text-hint footer, so a
        # call with slot actions must reserve the larger footprint.
        footer_reserve = ACTION_BAR_H + 1 if actions is not None else HINT_H + _t.padding_y
        bottom = h - footer_reserve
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
            self._render_list_panel(draw, font, icon_font, top, row_h, visible, left_w, _t)
            self._render_divider(draw, left_w, top, bottom)
            self._render_info_panel(draw, font, right_x, right_w, top, bottom, _t)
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

        # ADR-0022: a screen draws either the positional action bar (when it
        # binds action slots) or the text hint footer — never both.
        if actions is not None:
            render_action_bar(draw, img, actions, base_centers=slot_centers, key_labels=slot_key_labels)
        else:
            footer = hints if hints is not None else [("▲▼", tr("Scroll")), ("OK", tr("Open")), ("ESC", tr("Back"))]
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

    @staticmethod
    def _format_size(n: int) -> str:
        if n < 1024:
            return f"{n} B"
        if n < 1024 * 1024:
            return f"{n // 1024} KB"
        return f"{n / (1024 * 1024):.1f} MB"

    def _render_divider(self, draw: "RenderTarget", x: int, y_top: int, y_bottom: int) -> None:
        draw.line([(x, y_top), (x, y_bottom)], fill=STONE_700, width=1)

    def _render_info_panel(
        self,
        draw: "RenderTarget",
        font: Any,
        right_x: int,
        right_w: int,
        top: int,
        bottom: int,
        _t: Any,
    ) -> None:
        entry = self.focused_entry
        if entry is None:
            return

        pad = 4
        x = right_x + pad
        font_xs = load_font(_t.font_size_xs)

        approx_char_w = max(1, int(_t.font_size_sm * 0.6))
        available_chars = max(1, (right_w - pad * 2) // approx_char_w)
        name = entry.name + ("/" if entry.is_dir else "")
        if len(name) > available_chars:
            name = name[:available_chars - 1] + "…"

        name_color = _t.accent if entry.is_dir else _t.fg
        draw.text((x, top + 2), name, font=font, fill=name_color)

        sep_y = top + _t.font_size_sm + 6
        draw.line([(right_x + 2, sep_y), (right_x + right_w - 2, sep_y)], fill=STONE_700, width=1)

        row_h = _t.font_size_xs + 4
        label_x = x
        value_x = x + 36
        y = sep_y + 4

        def _draw_row(label: str, value: str, value_color: tuple) -> None:
            nonlocal y
            draw.text((label_x, y), label, font=font_xs, fill=_t.muted)
            draw.text((value_x, y), value, font=font_xs, fill=value_color)
            y += row_h

        _draw_row("TYPE", "DIR" if entry.is_dir else "FILE",
                  _t.accent if entry.is_dir else _t.fg)

        if not entry.is_dir:
            try:
                size = entry.path.stat().st_size
                size_str = self._format_size(size)
            except OSError:
                size_str = "—"
            _draw_row("SIZE", size_str, _t.fg)

            ext = entry.path.suffix or "—"
            _draw_row("EXT", ext, _t.fg)

    def _render_empty(self, draw: "RenderTarget", font: Any, top: int, bottom: int, w: int, _t: Any) -> None:
        msg = tr("Empty directory")
        try:
            tw = draw.textlength(msg, font=font)
        except Exception:
            tw = len(msg) * 6
        x = (w - tw) // 2
        y = top + (bottom - top) // 2
        draw.text((x, y), msg, font=font, fill=_t.muted)

    def _render_list_panel(
        self,
        draw: "RenderTarget",
        font: Any,
        icon_font: Any,
        top: int,
        row_h: int,
        visible: int,
        left_w: int,
        _t: Any,
    ) -> None:
        # Find index of first file (after dirs) for dotted separator
        first_file_abs = None
        for i, e in enumerate(self._entries):
            if not e.is_dir:
                first_file_abs = i
                break
        has_both = first_file_abs is not None and any(e.is_dir for e in self._entries)

        approx_char_w = max(1, int(_t.font_size_sm * 0.6))
        prefix_w = _t.font_size_sm + 4
        available_chars = max(1, (left_w - prefix_w - 8) // approx_char_w)

        for i in range(visible):
            abs_i = self._scroll + i
            if abs_i >= len(self._entries):
                break
            entry = self._entries[abs_i]
            focused = abs_i == self._focus.index
            y = top + i * row_h

            # Dotted separator between dirs and files
            if has_both and abs_i == first_file_abs:
                sep_y = y - 2
                for sx in range(0, left_w, 4):
                    draw.rectangle([sx, sep_y, sx + 2, sep_y], fill=STONE_700)

            # Focus row background + left accent bar
            if focused:
                draw.rectangle([0, y - 2, left_w - 1, y + row_h - 2], fill=BG_ELEVATED)
                draw.rectangle([0, y - 2, 1, y + row_h - 2], fill=_t.accent)

            color = _t.accent if (focused or entry.is_dir) else _t.fg
            if not focused and not entry.is_dir:
                color = _t.muted

            icon = _ICON_DIR if entry.is_dir else _ICON_FILE
            prefix = "▸ " if entry.is_dir else "  "

            name = entry.name + ("/" if entry.is_dir else "")
            if len(name) > available_chars:
                name = name[:available_chars - 1] + "…"

            draw.text((4, y), prefix, font=font, fill=color)
            draw.text((4 + _t.font_size_sm, y), icon, font=icon_font, fill=color)
            draw.text((4 + _t.font_size_sm + prefix_w, y), name, font=font, fill=color)
