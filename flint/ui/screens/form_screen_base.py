from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from PIL import Image

from flint.display.config import DISPLAY_HEIGHT, DISPLAY_WIDTH, ScaledDraw, _default_font
from flint.display.theme import (
    CYAN_500,
    STONE_700,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_SIZE,
)
from flint.ui.key_hints import HINT_H, render_key_hints
from flint.ui.primitives import HEADER_H, draw_tool_header
from flint.ui.widgets.scrollbar import draw_scrollbar
from flint.ui.widgets.string_editor import StringEditor

_ROW_H = 14
_SCROLL_W = 4
_PAD_X = 6
_PAD_Y = 4


@dataclass
class FormRow:
    key: str
    label: str
    type: str  # "string" | "int" | "bool" | "enum" | "iface" | "readonly"
    default: Any
    required: bool = False
    min: int | None = None
    max: int | None = None
    choices: list[str] = field(default_factory=list)
    description: str = ""
    flags: list[str] = field(default_factory=list)


# Backward-compat alias — ShellTool and YAML loading code use ParamDef
ParamDef = FormRow


class FormScreenBase:
    """Base class for key-value form screens.

    Owns: header (draw_tool_header), scrollable rows, focused button row,
    scrollbar, and render_key_hints footer.

    Subclasses override _key_hints() for tool-specific footer entries.
    on_key() returns "SUBMIT" | "BACK" | None.
    """

    def __init__(
        self,
        title: str,
        rows: list[FormRow],
        button_label: str | None = "RUN",
    ) -> None:
        self._title = title
        self._rows = rows
        self._button_label = button_label
        self._values: dict[str, Any] = {r.key: r.default for r in rows}
        self._index: int = 0
        self._scroll_offset: int = 0
        self._editor: StringEditor | None = None

    @property
    def values(self) -> dict[str, Any]:
        return self._values

    @property
    def selected_index(self) -> int:
        return self._index

    @property
    def at_button(self) -> bool:
        if self._button_label is None:
            return False
        return self._index == len(self._rows)

    # Alias kept for backward-compat with existing tests and ShellTool checks
    @property
    def at_run_button(self) -> bool:
        return self.at_button

    def at_row(self, key: str) -> bool:
        """True when the focused row has the given key."""
        if self.at_button or not self._rows:
            return False
        return self._rows[self._index].key == key

    def is_text_editing(self) -> bool:
        return self._editor is not None

    def set_value(self, key: str, value: Any) -> None:
        self._values[key] = value

    def _set_rows(self, rows: list[FormRow]) -> None:
        """Replace rows and reset focus/scroll. Called by subclasses on dynamic rebuild."""
        self._rows = rows
        self._values = {r.key: r.default for r in rows}
        self._index = 0
        self._scroll_offset = 0
        self._editor = None

    def _total_items(self) -> int:
        return len(self._rows) + (1 if self._button_label is not None else 0)

    def _key_hints(self) -> list[tuple[str, str]]:
        return [("▲▼", "Move"), ("◄►", "Change"), ("BACK", "Back")]

    def _follow_selection(self, visible_count: int = 0) -> None:
        if visible_count == 0:
            btn_reserve = (_ROW_H + _PAD_Y * 2) if self._button_label is not None else 0
            content_h = DISPLAY_HEIGHT - HEADER_H - HINT_H - _PAD_Y * 2 - btn_reserve
            visible_count = max(1, content_h // _ROW_H)
        if self._index < self._scroll_offset:
            self._scroll_offset = self._index
        elif self._index >= self._scroll_offset + visible_count:
            self._scroll_offset = self._index - visible_count + 1

    def on_key(self, key: str) -> str | None:
        # String editor intercepts all keys
        if self._editor is not None:
            result = self._editor.on_key(key)
            if result is True:
                row = self._rows[self._index]
                self._values[row.key] = self._editor.value
                self._editor = None
            elif result is False:
                self._editor = None
            return None

        if key == "BACK":
            return "BACK"

        n = self._total_items()

        if key == "UP":
            self._index = max(0, self._index - 1)
            self._follow_selection()
            return None

        if key == "DOWN":
            self._index = min(n - 1, self._index + 1)
            self._follow_selection()
            return None

        if key == "TAB":
            if self.at_button:
                self._index = 0
            else:
                self._index = n - 1
            self._follow_selection()
            return None

        if self.at_button:
            if key == "OK":
                return "SUBMIT"
            return None

        row = self._rows[self._index]

        if row.type == "readonly":
            return None

        if key == "OK" and row.type == "string":
            self._editor = StringEditor(str(self._values.get(row.key, "")))
            return None

        if key in ("LEFT", "RIGHT"):
            delta = 1 if key == "RIGHT" else -1
            if row.type == "int":
                v = int(self._values[row.key]) + delta
                if row.min is not None:
                    v = max(row.min, v)
                if row.max is not None:
                    v = min(row.max, v)
                self._values[row.key] = v
            elif row.type == "bool":
                self._values[row.key] = not self._values[row.key]
            elif row.type in ("enum", "iface") and row.choices:
                current = self._values[row.key]
                try:
                    idx = row.choices.index(current)
                except ValueError:
                    idx = 0
                self._values[row.key] = row.choices[(idx + delta) % len(row.choices)]

        return None

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Any = None) -> None:
        from flint.ui.theme import Theme

        t = theme or Theme()
        w, h = img.width, img.height

        draw.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(draw, img, self._title)

        font_sm = _default_font(TEXT_SIZE["sm"])
        font_xs = _default_font(TEXT_SIZE["xs"])

        btn_reserve = (_ROW_H + _PAD_Y * 2) if self._button_label else 0
        content_top = HEADER_H + _PAD_Y
        content_h = h - content_top - HINT_H - btn_reserve
        visible_count = max(1, content_h // _ROW_H)
        self._follow_selection(visible_count)

        label_x = _PAD_X
        label_w = 80
        value_right = w - _SCROLL_W - _PAD_X
        scrollbar_x = w - _SCROLL_W

        y = content_top
        visible_rows = self._rows[self._scroll_offset: self._scroll_offset + visible_count]
        for rel_i, row in enumerate(visible_rows):
            abs_i = self._scroll_offset + rel_i
            selected = (abs_i == self._index) and not self.at_button

            label_color = t.accent if selected else TEXT_SECONDARY
            draw.text((label_x, y + 2), row.label.upper(), fill=label_color, font=font_xs)

            if selected:
                draw.rectangle(
                    [label_x + label_w - 2, y, value_right, y + _ROW_H - 2],
                    fill=None, outline=STONE_700, width=1,
                )

            val = self._values.get(row.key, "")
            if self._editor is not None and selected and row.type == "string":
                val_display = self._editor.display
            elif selected and row.type not in ("readonly", "string"):
                val_display = f"◄ {val} ►"
            else:
                val_display = str(val)

            val_color = TEXT_PRIMARY if selected else TEXT_MUTED
            try:
                vw = int(draw._draw.textlength(val_display, font=font_sm))
            except Exception:
                vw = len(val_display) * 6
            vx = max(label_x + label_w, value_right - vw)
            draw.text((vx, y + 1), val_display, fill=val_color, font=font_sm)

            y += _ROW_H

        # Scrollbar
        draw_scrollbar(
            draw,
            x=scrollbar_x,
            y_top=content_top,
            height=content_h,
            total=len(self._rows),
            visible=visible_count,
            offset=self._scroll_offset,
        )

        # Scroll arrows
        if self._scroll_offset > 0:
            draw.text((scrollbar_x, content_top), "▲", font=font_xs, fill=TEXT_MUTED)
        if self._scroll_offset + visible_count < len(self._rows):
            draw.text((scrollbar_x, content_top + content_h - _ROW_H), "▼", font=font_xs, fill=TEXT_MUTED)

        # Button row
        if self._button_label:
            by = h - HINT_H - btn_reserve + _PAD_Y
            btn_color = t.accent if self.at_button else TEXT_MUTED
            btn_outline = t.accent if self.at_button else STONE_700
            bx0 = w // 4
            bx1 = w * 3 // 4
            draw.rectangle([bx0, by, bx1, by + _ROW_H], fill=None, outline=btn_outline, width=1)
            try:
                tw = int(draw._draw.textlength(self._button_label, font=font_sm))
            except Exception:
                tw = len(self._button_label) * 6
            draw.text((w // 2 - tw // 2, by + 2), self._button_label, fill=btn_color, font=font_sm)

        render_key_hints(draw, img, self._key_hints())
