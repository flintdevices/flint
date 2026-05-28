from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any
from PIL import Image
from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT, _default_font
from flint.display.theme import STONE_700
from flint.shell.scrollbar import draw_scrollbar
from flint.ui.theme import Theme


@dataclass
class ParamDef:
    key: str
    label: str
    type: str          # "string" | "int" | "bool" | "enum"
    default: Any
    required: bool = False
    min: int | None = None
    max: int | None = None
    choices: list[str] = field(default_factory=list)
    description: str = ""


class ParamScreen:
    def __init__(
        self,
        title: str,
        params: list[ParamDef],
        args_order: list[str] | None = None,
        binary: str = "",
    ) -> None:
        self._title = title
        self._params = params
        self._args_order = args_order or []
        self._binary = binary
        self._index = 0
        self._scroll_offset = 0
        self._editing = False
        self._edit_cursor: int = 0
        self._edit_value: list[str] = []
        self.values: dict[str, Any] = {p.key: p.default for p in params}

    @property
    def selected_index(self) -> int:
        return self._index

    @property
    def at_run_button(self) -> bool:
        return self._index == len(self._params)

    def on_key(self, key: str) -> str | None:
        """Returns 'RUN' when user confirms run, else None."""
        if self._editing:
            return self._handle_string_edit(key)

        if key == "DOWN":
            self._index = min(self._index + 1, len(self._params))
            self._follow_selection()
        elif key == "UP":
            self._index = max(self._index - 1, 0)
            self._follow_selection()
        elif key == "OK":
            if self.at_run_button:
                return "RUN"
            p = self._params[self._index]
            if p.type == "string":
                self._editing = True
                self._edit_cursor = len(str(self.values[p.key]))
                self._edit_value = list(str(self.values[p.key]))
        elif key in ("LEFT", "RIGHT"):
            if not self.at_run_button:
                self._adjust_value(key)
        return None

    def _adjust_value(self, key: str) -> None:
        p = self._params[self._index]
        delta = 1 if key == "RIGHT" else -1
        if p.type == "int":
            v = int(self.values[p.key]) + delta
            if p.min is not None:
                v = max(p.min, v)
            if p.max is not None:
                v = min(p.max, v)
            self.values[p.key] = v
        elif p.type == "bool":
            self.values[p.key] = not self.values[p.key]
        elif p.type in ("enum", "iface") and p.choices:
            idx = p.choices.index(self.values[p.key]) if self.values[p.key] in p.choices else 0
            self.values[p.key] = p.choices[(idx + delta) % len(p.choices)]

    def _handle_string_edit(self, key: str) -> str | None:
        p = self._params[self._index]
        CHARS = " abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-_/:?@#%&*()=+[]{}<>,;\"'|\\^~`"
        if key == "OK":
            self.values[p.key] = "".join(self._edit_value)
            self._editing = False
        elif key == "BACKSPACE":
            if self._edit_cursor > 0:
                self._edit_value.pop(self._edit_cursor - 1)
                self._edit_cursor -= 1
        elif key == "LEFT":
            self._edit_cursor = max(0, self._edit_cursor - 1)
        elif key == "RIGHT":
            self._edit_cursor = min(len(self._edit_value), self._edit_cursor + 1)
        elif key == "UP":
            if self._edit_cursor < len(self._edit_value):
                c = self._edit_value[self._edit_cursor]
                idx = CHARS.find(c)
                self._edit_value[self._edit_cursor] = CHARS[(idx + 1) % len(CHARS)]
            else:
                self._edit_value.append(CHARS[0])
                self._edit_cursor += 1
        elif key == "DOWN":
            if self._edit_cursor < len(self._edit_value):
                c = self._edit_value[self._edit_cursor]
                idx = CHARS.find(c)
                self._edit_value[self._edit_cursor] = CHARS[(idx - 1) % len(CHARS)]
        elif len(key) == 1:
            self._edit_value.insert(self._edit_cursor, key)
            self._edit_cursor += 1
        return None

    def _follow_selection(self, visible_count: int = 0) -> None:
        """Keep _scroll_offset so the selected row stays in the viewport."""
        if visible_count <= 0:
            return
        if self._index < self._scroll_offset:
            self._scroll_offset = self._index
        elif self._index >= self._scroll_offset + visible_count:
            self._scroll_offset = self._index - visible_count + 1

    def build_argv(self) -> list[str]:
        argv = [self._binary] if self._binary else []
        for token in self._args_order:
            if token in self.values:
                argv.append(str(self.values[token]))
            else:
                argv.append(token)
        return argv

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Theme | None = None) -> None:
        t = theme or Theme()

        row_h = t.font_size_sm + t.padding_y + 4
        content_top = t.status_bar_h + t.padding_y * 2
        # Reserve bottom area: description line + RUN button
        desc_h = t.font_size_sm + 4
        footer_h = t.font_size_sm + 10
        bottom_reserve = desc_h + footer_h
        content_h = DISPLAY_HEIGHT - content_top - bottom_reserve
        visible_count = max(1, content_h // row_h)

        self._follow_selection(visible_count)

        font = _default_font(t.font_size_sm)
        label_x = t.padding_x
        value_x = 110
        scrollbar_x = DISPLAY_WIDTH - 4

        visible_params = self._params[self._scroll_offset: self._scroll_offset + visible_count]
        y = content_top
        for rel_i, p in enumerate(visible_params):
            abs_i = self._scroll_offset + rel_i
            selected = (abs_i == self._index) and not self.at_run_button

            if selected:
                draw.rectangle(
                    [0, y - 2, DISPLAY_WIDTH, y + t.font_size_sm + 2],
                    fill=STONE_700,
                )

            label_color = t.accent if selected else t.muted
            draw.text((label_x, y), p.label.upper(), fill=label_color, font=font)

            if selected and self._editing:
                val_str = "".join(self._edit_value)
                cursor = self._edit_cursor
                display = val_str[:cursor] + "_" + val_str[cursor:]
                draw.text((value_x, y), f"[{display}]", fill=t.accent, font=font)
            else:
                val_str = str(self.values[p.key])
                draw.text(
                    (value_x, y),
                    f"[{val_str}]",
                    fill=t.fg if selected else t.muted,
                    font=font,
                )

            y += row_h

        draw_scrollbar(
            draw,
            x=scrollbar_x,
            y_top=content_top,
            height=content_h,
            total=len(self._params),
            visible=visible_count,
            offset=self._scroll_offset,
        )

        # Description of the currently selected param
        desc_y = DISPLAY_HEIGHT - footer_h - desc_h
        if not self.at_run_button and self._params:
            sel = self._params[self._index]
            if sel.description:
                desc_font = _default_font(t.font_size_xs)
                draw.text((t.padding_x, desc_y), sel.description, fill=t.muted, font=desc_font)

        # Footer: RUN button
        run_color = t.accent if self.at_run_button else t.muted
        run_font = _default_font(t.font_size_sm)
        run_text = "[OK] RUN"
        tw = draw._draw.textlength(run_text, font=run_font)

        if self.at_run_button:
            draw.rectangle(
                [DISPLAY_WIDTH - tw - t.padding_x - 4, DISPLAY_HEIGHT - t.font_size_sm - 10,
                 DISPLAY_WIDTH - t.padding_x + 4, DISPLAY_HEIGHT - 6],
                outline=t.accent,
                width=1,
            )

        draw.text(
            (DISPLAY_WIDTH - tw - t.padding_x, DISPLAY_HEIGHT - t.font_size_sm - 8),
            run_text,
            fill=run_color,
            font=run_font,
        )

    @property
    def module_name(self) -> str:
        return self._title
