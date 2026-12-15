from __future__ import annotations
import collections
import itertools
from typing import Callable, Any

from PIL import Image

from pixie.font import load_font
from pixie.key_hints import HINT_H, render_key_hints
from pixie.theme_provider import MockThemeProvider
from pixie.tokens import WARNING, ERROR, SUCCESS
from pixie.widgets.scrollbar import draw_scrollbar
from pixie.i18n import tr

# #152: OutputScreen.lines was an unbounded list. A high-frequency tool
# (tshark, ping without -c, airodump-ng verbose mode) left running appends
# forever and slow-OOMs a Pi 3B. Bound it with a maxlen deque -- the oldest
# line is dropped automatically once full.
_MAX_LINES = 2000


class OutputScreen:
    def __init__(
        self,
        title: str,
        display_parser: Callable[[str], str | None] | None = None,
    ) -> None:
        self._title = title
        self._parser = display_parser
        self._lines: collections.deque[str] = collections.deque(maxlen=_MAX_LINES)
        self.status: str = "RUNNING"
        self.scroll_offset: int = 0
        self.auto_scroll: bool = True
        self.kill_requested: bool = False

    @property
    def lines(self) -> list[str]:
        """Snapshot of the bounded buffer as a plain list.

        Callers (render, tests, other tools) index/slice/compare this like a
        list; `collections.deque` does not support slicing, so the windowed
        read in `render()` uses `itertools.islice` against `self._lines`
        directly instead of slicing this snapshot.
        """
        return list(self._lines)

    def push_line(self, raw: str, visible_lines: int = 10) -> None:
        if self._parser is not None:
            parsed = self._parser(raw)
            if parsed is None:
                return
            line = parsed
        else:
            line = raw
        self._lines.append(line.rstrip())
        if self.auto_scroll:
            self.scroll_offset = max(0, len(self._lines) - visible_lines)

    def finish(self, returncode: int) -> None:
        self.status = "DONE" if returncode == 0 else f"ERR:{returncode}"

    def on_key(self, key: str, visible_lines: int = 10) -> str | None:
        if key == "BACK":
            self.kill_requested = True
            return "BACK"
        max_offset = max(0, len(self._lines) - visible_lines)
        if key == "DOWN":
            self.scroll_offset = min(self.scroll_offset + 1, max_offset)
        elif key == "UP":
            self.auto_scroll = False
            if self.scroll_offset > 0:
                self.scroll_offset -= 1
        return None

    @property
    def module_name(self) -> str:
        return self._title

    def render(self, draw: Any, img: Image.Image, theme: Any = None) -> None:
        t = theme if theme is not None else MockThemeProvider()
        w, h = img.width, img.height

        status_font = load_font(t.font_size_xs)
        status_color = t.accent if self.status == "RUNNING" else (
            SUCCESS if self.status == "DONE" else ERROR
        )
        status_text = f"[{self.status}]"
        try:
            tw_s = int(draw.textlength(status_text, font=status_font))
        except Exception:
            tw_s = len(status_text) * 6
        draw.text(
            (w - tw_s - t.padding_x, t.status_bar_h + 2),
            status_text,
            fill=status_color,
            font=status_font,
        )

        content_top = t.status_bar_h + t.font_size_xs + 4
        content_h = h - content_top - HINT_H
        line_h = t.font_size_xs + 2
        visible_lines = max(1, content_h // line_h)

        font = load_font(t.font_size_xs)
        window = itertools.islice(self._lines, self.scroll_offset, self.scroll_offset + visible_lines)
        for i, line in enumerate(window):
            color = WARNING if line.startswith("warn") else (ERROR if line.startswith("error") else t.fg)
            draw.text((t.padding_x, content_top + i * line_h), line, fill=color, font=font)

        if len(self._lines) > visible_lines:
            draw_scrollbar(
                draw,
                x=w - 4,
                y_top=content_top,
                height=content_h,
                total=len(self._lines),
                visible=visible_lines,
                offset=self.scroll_offset,
                accent=t.accent,
            )

        back_label = tr("Stop") if self.status == "RUNNING" else tr("Back")
        render_key_hints(draw, img, [("ESC", back_label)], text_color=t.muted)
