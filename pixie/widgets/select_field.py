from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pixie.font import load_font
from pixie.tokens import CYAN_500, STONE_600, TEXT_MUTED, TEXT_PRIMARY, TEXT_SIZE

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget


@dataclass
class SelectField:
    """Cycle through a list of choices with LEFT/RIGHT."""
    label: str
    choices: list[str] = field(default_factory=list)
    value: str = ""

    def __post_init__(self) -> None:
        if self.choices and not self.value:
            self.value = self.choices[0]

    def on_key(self, key: str) -> bool:
        if not self.choices:
            return False
        if key == "RIGHT":
            idx = self.choices.index(self.value) if self.value in self.choices else 0
            self.value = self.choices[(idx + 1) % len(self.choices)]
            return True
        if key == "LEFT":
            idx = self.choices.index(self.value) if self.value in self.choices else 0
            self.value = self.choices[(idx - 1) % len(self.choices)]
            return True
        if len(key) == 1:
            letter = key.lower()
            matches = [c for c in self.choices if c.lower().startswith(letter)]
            if not matches:
                return False
            cur_idx = self.choices.index(self.value) if self.value in self.choices else -1
            forward = [c for c in self.choices[cur_idx + 1:] + self.choices[:cur_idx + 1] if c.lower().startswith(letter)]
            self.value = forward[0]
            return True
        return False

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
        focused: bool = False,
        accent: tuple[int, int, int] = CYAN_500,
        muted: tuple[int, int, int] = TEXT_MUTED,
    ) -> None:
        x, y, w, h = rect
        label_font = load_font(TEXT_SIZE["xs"])
        value_font = load_font(TEXT_SIZE["sm"])

        # Budget for ~14 monospace characters at the label font's current
        # size, not a flat pixel literal — see pixie.screens.form_screen_base
        # for the overlap this caused once TEXT_SIZE["xs"] grew (ADR-0020).
        label_w = int(draw.textlength("M" * 14, font=label_font))
        field_x = x + label_w

        label_color = accent if focused else muted
        draw.text((x, y + 2), self.label.upper(), fill=label_color, font=label_font)

        border_color = accent if focused else STONE_600
        draw.rectangle(
            [field_x, y, x + w - 1, y + h - 1],
            fill=None, outline=border_color, width=1,
        )

        value_color = TEXT_PRIMARY if focused else muted
        display = f"< {self.value} >" if focused and len(self.choices) > 1 else self.value
        draw.text((field_x + 4, y + 2), display, fill=value_color, font=value_font)
