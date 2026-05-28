from __future__ import annotations
from typing import Callable
from PIL import Image
from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.ui.theme import Theme

_VISIBLE_LINES = 8


class OutputScreen:
    def __init__(
        self,
        title: str,
        display_parser: Callable[[str], str | None] | None = None,
    ) -> None:
        self._title = title
        self._parser = display_parser
        self.lines: list[str] = []
        self.status: str = "running"
        self.scroll_offset: int = 0
        self.auto_scroll: bool = True
        self.kill_requested: bool = False

    def push_line(self, raw: str) -> None:
        if self._parser is not None:
            parsed = self._parser(raw)
            if parsed is None:
                return
            line = parsed
        else:
            line = raw
        self.lines.append(line.rstrip())

    def finish(self, returncode: int) -> None:
        self.status = "done" if returncode == 0 else f"err:{returncode}"

    def on_key(self, key: str) -> str | None:
        if key == "BACK":
            self.kill_requested = True
            return "BACK"
        max_offset = max(0, len(self.lines) - _VISIBLE_LINES)
        if key == "DOWN":
            if self.auto_scroll:
                # auto_scroll pins to bottom; DOWN scrolls one past current virtual bottom
                self.scroll_offset = min(self.scroll_offset + 1, max_offset)
            else:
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
        draw.rectangle([0, 0, DISPLAY_WIDTH, DISPLAY_HEIGHT], fill=t.bg)

        status_label = f"[{self.status}]"
        status_color = t.muted if self.status == "done" else (
            (255, 80, 80) if self.status.startswith("err") else t.fg
        )
        draw.text((t.padding_x, t.padding_y), self._title, fill=t.accent)
        draw.text((DISPLAY_WIDTH - 80, t.padding_y), status_label, fill=status_color)

        y = t.module_label_h + t.padding_y
        visible = self.lines[self.scroll_offset: self.scroll_offset + _VISIBLE_LINES]
        for line in visible:
            draw.text((t.padding_x, y), line[:48], fill=t.fg)
            y += t.font_size_md + 2
