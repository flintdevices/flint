from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pixie.font import load_font
from pixie.text_entry import open_text_entry
from pixie.tokens import CYAN_500, STONE_600, TEXT_MUTED, TEXT_PRIMARY, TEXT_SIZE
from pixie.widgets.string_editor import StringEditor

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget


@dataclass
class TextInput:
    """Single-line text field with dual-mode editing."""
    label: str
    value: str = ""
    mask: bool = False
    context: str = ""
    _editor: StringEditor | None = field(default=None, init=False, repr=False)

    def is_editing(self) -> bool:
        return self._editor is not None

    def on_key(self, key: str, has_keyboard: bool = True) -> bool | tuple:
        if self._editor is not None:
            result = self._editor.on_key(key)
            if result is True:
                self.value = self._editor.value
                self._editor = None
            elif result is False:
                self._editor = None
            return True

        if key == "OK":
            push = open_text_entry(
                self.label, self.value,
                lambda v: setattr(self, "value", v),
                has_keyboard,
                context=self.context,
            )
            if push is not None:
                return push
            self._editor = StringEditor(self.value)
            return True

        if has_keyboard and len(key) == 1 and key.isprintable():
            self._editor = StringEditor(self.value)
            self._editor.on_key(key)
            return True

        return False

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
        focused: bool = False,
        has_keyboard: bool = True,
        accent: tuple[int, int, int] = CYAN_500,
        muted: tuple[int, int, int] = TEXT_MUTED,
    ) -> None:
        x, y, w, h = rect
        font = load_font(TEXT_SIZE["sm"])
        label_font = load_font(TEXT_SIZE["xs"])

        # Budget for ~14 monospace characters at the label font's current
        # size, not a flat pixel literal — see pixie.screens.form_screen_base
        # for the overlap this caused once TEXT_SIZE["xs"] grew (ADR-0020).
        label_w = int(draw.textlength("M" * 14, font=label_font))
        field_x = x + label_w
        field_w = w - label_w

        label_color = accent if focused else muted
        draw.text((x, y + 2), self.label.upper(), fill=label_color, font=label_font)

        border_color = accent if focused else STONE_600
        draw.rectangle(
            [field_x, y, field_x + field_w - 1, y + h - 1],
            fill=None, outline=border_color, width=1,
        )

        if self._editor is not None:
            display_val = self._editor.display
            text_color = accent
        else:
            raw = self.value or ""
            display_val = ("*" * len(raw)) if self.mask else raw
            text_color = TEXT_PRIMARY if focused else muted

        if focused and self._editor is None and not display_val:
            placeholder = "type to edit" if has_keyboard else "[OK] edit"
            draw.text((field_x + 3, y + 2), placeholder, fill=muted, font=font)
        else:
            draw.text((field_x + 3, y + 2), display_val, fill=text_color, font=font)
