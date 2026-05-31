from __future__ import annotations
from typing import Callable
from PIL import Image
from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT, _default_font
from flint.display.theme import WARNING, ERROR
from flint.ui.widgets.scrollbar import draw_scrollbar
from flint.ui.theme import Theme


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

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Theme | None = None) -> None:
        t = theme or Theme()

        status_font = _default_font(t.font_size_xs)
        status_color = t.accent if self.status == "RUNNING" else (
            WARNING if self.status == "DONE" else ERROR
        )
        status_text = f"[{self.status}]"
        tw_s = draw._draw.textlength(status_text, font=status_font)
        draw.text(
            (DISPLAY_WIDTH - tw_s - t.padding_x, t.status_bar_h + 2),
            status_text, fill=status_color, font=status_font,
        )

        row_h = t.font_size_xs + 2
        content_top = t.status_bar_h + t.padding_y + 4
        footer_h = t.font_size_xs + 8
        content_h = DISPLAY_HEIGHT - content_top - footer_h
        visible_lines = max(1, content_h // row_h)

        visible = self.lines[self.scroll_offset: self.scroll_offset + visible_lines]
        y = content_top
        font = _default_font(t.font_size_xs)
        for line in visible:
            draw.text((t.padding_x, y), line[:60], fill=t.fg, font=font)
            y += row_h

        draw_scrollbar(
            draw,
            x=DISPLAY_WIDTH - 4,
            y_top=content_top,
            height=content_h,
            total=len(self.lines),
            visible=visible_lines,
            offset=self.scroll_offset,
            accent=t.accent,
        )

        footer_font = _default_font(t.font_size_xs)
        back_text = "[BACK] EXIT" if self.status != "RUNNING" else "[BACK] STOP"
        tw_b = draw._draw.textlength(back_text, font=footer_font)
        draw.text(
            (DISPLAY_WIDTH - tw_b - t.padding_x, DISPLAY_HEIGHT - t.font_size_xs - 6),
            back_text, fill=t.muted, font=footer_font,
        )
