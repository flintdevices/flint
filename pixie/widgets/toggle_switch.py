from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from pixie.tokens import CYAN_500, FORM_RADIUS, STONE_500, STONE_600

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget

_TRACK_W = 26
_TRACK_H = 10
_THUMB_SIZE = 8
_THUMB_MARGIN = 1


@dataclass
class ToggleSwitch:
    """Track + thumb toggle widget for bool form fields.

    Renders right-aligned inside the given rect. No outer input box.
    on_key consumes OK, LEFT, RIGHT — all three toggle the value.
    """
    value: bool
    accent: tuple[int, int, int] = CYAN_500

    def on_key(self, key: str) -> bool:
        if key in ("OK", "LEFT", "RIGHT"):
            self.value = not self.value
            return True
        return False

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
        focused: bool = False,
        accent: tuple[int, int, int] | None = None,
        muted: tuple[int, int, int] = STONE_600,
    ) -> None:
        rx, ry, rw, rh = rect
        color = accent if accent is not None else self.accent

        # Track: right-aligned, vertically centred in rect
        tx = rx + rw - _TRACK_W - _THUMB_MARGIN
        ty = ry + (rh - _TRACK_H) // 2

        border = color if self.value else muted
        draw.rounded_rectangle(
            [tx, ty, tx + _TRACK_W, ty + _TRACK_H],
            radius=FORM_RADIUS,
            fill=None,
            outline=border,
            width=1,
        )

        # Thumb
        thumb_color = color if self.value else STONE_500
        thumb_radius = max(1, FORM_RADIUS - 1)
        if self.value:
            thx = tx + _TRACK_W - _THUMB_MARGIN - _THUMB_SIZE
        else:
            thx = tx + _THUMB_MARGIN
        thy = ty + _THUMB_MARGIN

        draw.rounded_rectangle(
            [thx, thy, thx + _THUMB_SIZE, thy + _THUMB_SIZE],
            radius=thumb_radius,
            fill=thumb_color,
            outline=None,
            width=1,
        )
