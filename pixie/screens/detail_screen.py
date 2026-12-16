from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from PIL import Image

from pixie.font import load_font, load_bold_font
from pixie.key_hints import HINT_H, render_key_hints
from pixie.layout import text_row_height
from pixie.primitives import HEADER_H, draw_tool_header
from pixie.tokens import STONE_700, TEXT_ACCENT, TEXT_SIZE
from pixie.i18n import tr

# Fields carry both font_size_xs (label) and font_size_sm (value); height
# derived from the larger of the two font metrics (ADR-0020).
_ROW_H = text_row_height(TEXT_SIZE["sm"])
_PAD_X = 6
_PAD_Y = 4


@dataclass
class DetailField:
    key: str
    label: str
    value: str
    accent: bool = False


class DetailScreen:
    """Read-only key-value detail view (no edit, no submit button)."""

    def __init__(
        self,
        title: str,
        fields: list[DetailField],
        module_name: str = "",
        key_hints: list[tuple[str, str]] | None = None,
    ) -> None:
        self._title = title
        self._fields = fields
        self._module_name = module_name
        self._key_hints = key_hints
        self._scroll_offset = 0

    @property
    def module_name(self) -> str:
        return self._module_name

    def set_fields(self, fields: list[DetailField]) -> None:
        """Replace the rows (for views that update live), keeping the scroll
        position when it is still valid."""
        self._fields = fields
        self._scroll_offset = min(self._scroll_offset, max(0, len(fields) - 1))

    def on_key(self, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        if key == "DOWN":
            max_offset = max(0, len(self._fields) - 1)
            self._scroll_offset = min(self._scroll_offset + 1, max_offset)
        elif key == "UP":
            self._scroll_offset = max(0, self._scroll_offset - 1)
        return None

    def render(self, draw: Any, img: Image.Image, theme: Any = None) -> None:
        from pixie.theme_provider import MockThemeProvider
        t = theme if theme is not None else MockThemeProvider()

        w, h = img.width, img.height
        draw.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(draw, img, self._title, title_color=t.fg, bg_color=t.status_bg)

        font_sm = load_font(t.font_size_sm)
        font_xs = load_font(t.font_size_xs)
        bold_xs = load_bold_font(t.font_size_xs)

        content_top = HEADER_H + _PAD_Y
        content_h = h - content_top - HINT_H - _PAD_Y
        visible_count = max(1, content_h // _ROW_H)

        y = content_top
        for rel_i in range(visible_count):
            abs_i = self._scroll_offset + rel_i
            if abs_i >= len(self._fields):
                break
            field = self._fields[abs_i]

            draw.text((_PAD_X, y + 2), field.label.upper(), fill=t.muted, font=font_xs)

            val_color = TEXT_ACCENT if field.accent else t.fg
            val_font = bold_xs if field.accent else font_sm
            try:
                vw = int(draw.textlength(field.value, font=val_font))
            except Exception:
                vw = len(field.value) * 5

            draw.text((w - vw - _PAD_X, y + 1), field.value, fill=val_color, font=val_font)

            draw.line([(0, y + _ROW_H - 1), (w, y + _ROW_H - 1)], fill=STONE_700, width=1)
            y += _ROW_H

        hints = self._key_hints or [("▲▼", tr("Scroll")), ("ESC", tr("Back"))]
        render_key_hints(draw, img, hints, text_color=t.muted)
