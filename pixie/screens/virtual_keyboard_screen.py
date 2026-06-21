from __future__ import annotations

from typing import Callable, Any

from PIL import Image

from pixie.font import load_font, load_bold_font
from pixie.key_hints import render_key_hints
from pixie.primitives import HEADER_H, draw_tool_header
from pixie.tokens import STONE_700, TEXT_INVERSE

# Keyboard layout rows (lowercase; shift toggles uppercase)
_ROWS = [
    list("1234567890"),
    list("qwertyuiop"),
    list("asdfghjkl"),
    list("zxcvbnm"),
    ["SPC", "⌫", "OK"],
]

_KEY_W = 24
_KEY_H = 12
_KEY_GAD = 2  # gap between keys
_KB_TOP_OFFSET = 4  # px below header


class VirtualKeyboardScreen:
    """Full-screen virtual keyboard for text entry on d-pad devices."""

    def __init__(
        self,
        title: str,
        initial: str = "",
        on_submit: Callable[[str], None] = lambda _: None,
        module_name: str = "",
        context: str = "",
    ) -> None:
        self._title = title
        self._text = initial
        self._on_submit = on_submit
        self._module_name = module_name
        self._context = context
        self._row = 0
        self._col = 0
        self._shift = False

    @property
    def module_name(self) -> str:
        return self._module_name

    @property
    def text(self) -> str:
        return self._text

    def _current_key(self) -> str:
        row = _ROWS[self._row]
        col = min(self._col, len(row) - 1)
        return row[col]

    def on_key(self, key: str) -> str | None:
        if key == "BACK":
            return "BACK"

        if key == "DOWN":
            self._row = min(self._row + 1, len(_ROWS) - 1)
            self._col = min(self._col, len(_ROWS[self._row]) - 1)
        elif key == "UP":
            self._row = max(self._row - 1, 0)
            self._col = min(self._col, len(_ROWS[self._row]) - 1)
        elif key == "RIGHT":
            self._col = min(self._col + 1, len(_ROWS[self._row]) - 1)
        elif key == "LEFT":
            self._col = max(self._col - 1, 0)
        elif key == "OK":
            k = self._current_key()
            if k == "⌫":
                self._text = self._text[:-1]
            elif k == "SPC":
                self._text += " "
            elif k == "OK":
                self._on_submit(self._text)
                return "BACK"
            else:
                char = k.upper() if self._shift else k
                self._text += char
                self._shift = False
        elif key == "KEY1":
            self._shift = not self._shift

        return None

    def render(self, draw: Any, img: Image.Image, theme: Any = None) -> None:
        from pixie.theme_provider import MockThemeProvider
        t = theme if theme is not None else MockThemeProvider()

        w, h = img.width, img.height
        draw.rectangle([(0, 0), (w, h)], fill=t.bg)
        display_title = f"{self._context} › {self._title}" if self._context else self._title
        draw_tool_header(draw, img, display_title, title_color=t.fg, bg_color=t.status_bg)

        font_sm = load_font(t.font_size_sm)
        font_xs = load_font(t.font_size_xs)
        bold_xs = load_bold_font(t.font_size_xs)

        # Text input display area
        input_y = HEADER_H + 4
        input_h = t.font_size_sm + 4
        draw.rectangle([(4, input_y), (w - 4, input_y + input_h)], fill=None, outline=t.accent, width=1)
        display_text = self._text + ("_" if len(self._text) < 30 else "")
        draw.text((8, input_y + 2), display_text, fill=t.fg, font=font_sm)

        # Keyboard grid
        kb_top = input_y + input_h + _KB_TOP_OFFSET
        for row_i, row in enumerate(_ROWS):
            row_w = len(row) * (_KEY_W + _KEY_GAD) - _KEY_GAD
            row_x = (w - row_w) // 2
            y = kb_top + row_i * (_KEY_H + _KEY_GAD)

            for col_i, k in enumerate(row):
                x = row_x + col_i * (_KEY_W + _KEY_GAD)
                focused = (row_i == self._row and col_i == self._col)

                # Special wider keys on last row
                key_w = _KEY_W
                if row_i == len(_ROWS) - 1:
                    key_w = max(_KEY_W, len(k) * 6 + 4)

                fill = t.accent if focused else None
                outline = t.accent if focused else STONE_700
                draw.rectangle([x, y, x + key_w, y + _KEY_H], fill=fill, outline=outline, width=1)

                label = k.upper() if (self._shift and k.isalpha()) else k
                lf = bold_xs if focused else font_xs
                lc = TEXT_INVERSE if focused else (t.fg if k.isalpha() or k.isdigit() else t.muted)
                try:
                    lw = int(draw.textlength(label, font=lf))
                except Exception:
                    lw = len(label) * 5
                draw.text((x + (key_w - lw) // 2, y + 1), label, fill=lc, font=lf)

        hints = [("▲▼◄►", "Move"), ("OK", "Type"), ("KEY1", "Shift"), ("BACK", "Cancel")]
        render_key_hints(draw, img, hints, text_color=t.muted)
