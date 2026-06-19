from __future__ import annotations
from typing import Callable, Any

from PIL import Image

from pixie.font import load_font
from pixie.tokens import WARNING, ERROR
from pixie.widgets.scrollbar import draw_scrollbar


class OutputScreen:
    def __init__(
        self,
        title: str,
        display_parser: Callable[[str], str | None] | None = None,
    ) -> None:
        self._title = title
        self._parser = display_parser
        self.lines: list[str] = []
        self.status: str = "RUNNING"
        self.scroll_offset: int = 0
        self.auto_scroll: bool = True
        self.kill_requested: bool = False

    def push_line(self, raw: str, visible_lines: int = 10) -> None:
        if self._parser is not None:
            parsed = self._parser(raw)
            if parsed is None:
                return
            line = parsed
        else:
            line = raw
        self.lines.append(line.rstrip())
        if self.auto_scroll:
            self.scroll_offset = max(0, len(self.lines) - visible_lines)

    def finish(self, returncode: int) -> None:
        self.status = "DONE" if returncode == 0 else f"ERR:{returncode}"

    def on_key(self, key: str, visible_lines: int = 10) -> str | None:
        if key == "BACK":
            self.kill_requested = True
            return "BACK"
        max_offset = max(0, len(self.lines) - visible_lines)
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
        from pixie.theme_provider import MockThemeProvider
        t = theme if theme is not None else MockThemeProvider()
        w, h = img.width, img.height

        status_font = load_font(t.font_size_xs)
        status_color = t.accent if self.status == "RUNNING" else (
            (0, 255, 157) if self.status == "DONE" else ERROR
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
        footer_h = t.font_size_xs + 6
        content_h = h - content_top - footer_h
        line_h = t.font_size_xs + 2
        visible_lines = max(1, content_h // line_h)

        font = load_font(t.font_size_xs)
        for i, line in enumerate(self.lines[self.scroll_offset: self.scroll_offset + visible_lines]):
            color = WARNING if line.startswith("warn") else (ERROR if line.startswith("error") else t.fg)
            draw.text((t.padding_x, content_top + i * line_h), line, fill=color, font=font)

        if len(self.lines) > visible_lines:
            draw_scrollbar(
                draw,
                x=w - 4,
                y_top=content_top,
                height=content_h,
                total=len(self.lines),
                visible=visible_lines,
                offset=self.scroll_offset,
                accent=t.accent,
            )

        back_text = "[BACK] Stop" if self.status == "RUNNING" else "[BACK] Back"
        back_font = load_font(t.font_size_xs)
        try:
            tw_b = int(draw.textlength(back_text, font=back_font))
        except Exception:
            tw_b = len(back_text) * 6
        draw.text(
            (w - tw_b - t.padding_x, h - t.font_size_xs - 6),
            back_text,
            fill=t.muted,
            font=back_font,
        )
