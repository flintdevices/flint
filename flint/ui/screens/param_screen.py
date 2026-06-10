from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any
from PIL import Image
from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT, _default_font
from flint.display.theme import STONE_700, TEXT_MUTED, TEXT_PRIMARY, TEXT_SECONDARY, TEXT_SIZE
from flint.ui.widgets.scrollbar import draw_scrollbar
from flint.ui.widgets.string_editor import StringEditor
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
    flags: list[str] = field(default_factory=list)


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
        self._editor: StringEditor | None = None
        self.values: dict[str, Any] = {p.key: p.default for p in params}

    @property
    def selected_index(self) -> int:
        return self._index

    @property
    def at_run_button(self) -> bool:
        return self._index == len(self._params)

    def is_text_editing(self) -> bool:
        return self._editor is not None

    def on_key(self, key: str) -> str | None:
        """Returns 'RUN' when user confirms run, else None."""
        if self._editor is not None:
            result = self._editor.on_key(key)
            if result is True:
                p = self._params[self._index]
                self.values[p.key] = self._editor.value
                self._editor = None
            elif result is False:
                self._editor = None
            return None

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
                self._editor = StringEditor(str(self.values[p.key]))
        elif key in ("LEFT", "RIGHT"):
            if not self.at_run_button:
                self._adjust_value(key)
        elif key == "TAB":
            if self.at_run_button:
                self._index = 0
            else:
                self._index = len(self._params)
            self._follow_selection()
        elif key == "BACK":
            return "BACK"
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

    def _follow_selection(self, visible_count: int = 0) -> None:
        """Keep _scroll_offset so the selected row stays in the viewport."""
        if visible_count <= 0:
            return
        if self._index < self._scroll_offset:
            self._scroll_offset = self._index
        elif self._index >= self._scroll_offset + visible_count:
            self._scroll_offset = self._index - visible_count + 1

    def build_argv(self) -> list[str]:
        # Build a reverse map: flag string -> ParamDef (for generated-YAML convention)
        flag_to_param: dict[str, "ParamDef"] = {}
        for p in self._params:
            for f in getattr(p, "flags", []):
                flag_to_param[f] = p

        # Keys whose values were already emitted via flag resolution — skip bare-key tokens for these
        emitted_keys: set[str] = set()

        argv = [self._binary] if self._binary else []
        for token in self._args_order:
            # Generated-YAML convention: token is a flag string in param.flags
            if token in flag_to_param:
                p = flag_to_param[token]
                val = self.values.get(p.key, p.default)
                if p.type == "bool":
                    if val:
                        argv.append(token)
                else:
                    if val != "" and val != 0:
                        argv.append(token)
                        argv.append(str(val))
                emitted_keys.add(p.key)
                continue

            # Bare key that was already consumed by flag resolution — skip
            if token in emitted_keys:
                continue

            # Legacy convention: bare key (value param) not yet emitted
            if token in self.values:
                argv.append(str(self.values[token]))
                continue

            # Literal token (flag in legacy mode, e.g. "-c" before key "count")
            argv.append(token)

        return argv

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Theme | None = None) -> None:
        t = theme or Theme()

        row_h = TEXT_SIZE["sm"] + t.padding_y + 4
        content_top = t.status_bar_h + t.padding_y * 2
        # Reserve bottom area: description line + RUN button
        desc_h = TEXT_SIZE["sm"] + 4
        footer_h = TEXT_SIZE["sm"] + 10
        bottom_reserve = desc_h + footer_h
        content_h = DISPLAY_HEIGHT - content_top - bottom_reserve
        visible_count = max(1, content_h // row_h)

        self._follow_selection(visible_count)

        font = _default_font(TEXT_SIZE["sm"])
        label_font = _default_font(TEXT_SIZE["xs"])
        label_x = t.padding_x
        label_w = 80
        box_x = label_x + label_w
        box_right = DISPLAY_WIDTH - 6
        scrollbar_x = DISPLAY_WIDTH - 4

        visible_params = self._params[self._scroll_offset: self._scroll_offset + visible_count]
        y = content_top
        for rel_i, p in enumerate(visible_params):
            abs_i = self._scroll_offset + rel_i
            selected = (abs_i == self._index) and not self.at_run_button

            label_color = t.accent if selected else TEXT_SECONDARY
            draw.text((label_x, y + 2), p.label.upper(), fill=label_color, font=label_font)

            border_color = t.accent if selected else STONE_700
            draw.rectangle(
                [box_x, y, box_right, y + row_h - 3],
                fill=None, outline=border_color, width=1,
            )

            if selected and self._editor is not None:
                val_display = self._editor.display
                val_color = t.accent
            else:
                val_display = str(self.values[p.key])
                val_color = TEXT_PRIMARY if selected else TEXT_SECONDARY

            draw.text((box_x + 4, y + 2), val_display, fill=val_color, font=font)

            y += row_h

        draw_scrollbar(
            draw,
            x=scrollbar_x,
            y_top=content_top,
            height=content_h,
            total=len(self._params),
            visible=visible_count,
            offset=self._scroll_offset,
            accent=t.accent,
        )

        # Description of the currently selected param
        desc_y = DISPLAY_HEIGHT - footer_h - desc_h
        if not self.at_run_button and self._params:
            sel = self._params[self._index]
            if sel.description:
                desc_font = _default_font(TEXT_SIZE["xs"])
                draw.text((t.padding_x, desc_y), sel.description, fill=TEXT_MUTED, font=desc_font)

        # Footer: RUN button
        run_color = t.accent if self.at_run_button else TEXT_SECONDARY
        run_font = _default_font(TEXT_SIZE["sm"])
        run_text = "[OK] RUN"
        tw = draw._draw.textlength(run_text, font=run_font)

        if self.at_run_button:
            draw.rectangle(
                [DISPLAY_WIDTH - tw - t.padding_x - 4, DISPLAY_HEIGHT - TEXT_SIZE["sm"] - 10,
                 DISPLAY_WIDTH - t.padding_x + 4, DISPLAY_HEIGHT - 6],
                outline=t.accent,
                width=1,
            )

        draw.text(
            (DISPLAY_WIDTH - tw - t.padding_x, DISPLAY_HEIGHT - TEXT_SIZE["sm"] - 8),
            run_text,
            fill=run_color,
            font=run_font,
        )

    @property
    def module_name(self) -> str:
        return self._title
