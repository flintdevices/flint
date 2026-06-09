from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from flint.display.config import _default_font
from flint.display.theme import (
    CYAN_500, STONE_600, TEXT_MUTED, TEXT_PRIMARY, TEXT_SIZE,
)
from flint.ui.widgets.string_editor import StringEditor

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw


@dataclass
class TextInput:
    """Single-line text field with dual-mode editing.

    With keyboard (has_keyboard=True):
        Printable chars insert immediately when focused.
        OK commits; BACK cancels; BACKSPACE deletes.

    Without keyboard (has_keyboard=False):
        Press OK to enter edit mode.
        UP/DOWN cycle current char; LEFT/RIGHT move cursor.
        OK commits; BACK cancels.

    The underlying StringEditor handles both modes uniformly — single-char
    keys insert directly (keyboard path), UP/DOWN cycle (no-keyboard path).
    """
    label: str
    value: str = ""
    mask: bool = False
    _editor: StringEditor | None = field(default=None, init=False, repr=False)

    def is_editing(self) -> bool:
        return self._editor is not None

    def on_key(self, key: str, has_keyboard: bool = True) -> bool:
        """Returns True if the widget consumed the key."""
        if self._editor is not None:
            result = self._editor.on_key(key)
            if result is True:
                self.value = self._editor.value
                self._editor = None
            elif result is False:
                self._editor = None
            return True

        if key == "OK":
            self._editor = StringEditor(self.value)
            return True

        # In keyboard mode, printable chars open the editor and insert immediately
        if has_keyboard and len(key) == 1 and key.isprintable():
            self._editor = StringEditor(self.value)
            self._editor.on_key(key)
            return True

        return False

    def render(
        self,
        draw: "ScaledDraw",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
        focused: bool = False,
        has_keyboard: bool = True,
        accent: tuple[int, int, int] = CYAN_500,
        muted: tuple[int, int, int] = TEXT_MUTED,
    ) -> None:
        x, y, w, h = rect
        font = _default_font(TEXT_SIZE["sm"])
        label_font = _default_font(TEXT_SIZE["xs"])

        label_w = 80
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
            # Show the real value while editing so directional (no-keyboard)
            # char cycling stays usable, even on masked fields.
            display_val = self._editor.display
            text_color = accent
        else:
            raw = self.value or ""
            display_val = ("*" * len(raw)) if self.mask else raw
            text_color = TEXT_PRIMARY if focused else muted

        # Empty + focused + not editing → show an inline placeholder on the
        # value line instead of the real value. Keeps the hint aligned with the
        # field text rather than floating in a corner.
        if focused and self._editor is None and not display_val:
            placeholder = "type to edit" if has_keyboard else "[OK] edit"
            draw.text((field_x + 3, y + 2), placeholder, fill=muted, font=font)
        else:
            draw.text((field_x + 3, y + 2), display_val, fill=text_color, font=font)
