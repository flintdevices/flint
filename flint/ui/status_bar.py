from __future__ import annotations
from typing import TYPE_CHECKING

from flint.display.config import DISPLAY_WIDTH, ScaledDraw, _default_font

if TYPE_CHECKING:
    from PIL import Image
    from flint.ui.theme import Theme


class StatusBar:
    def render(
        self,
        draw: ScaledDraw,
        img: "Image.Image",
        theme: "Theme",
        *,
        time_str: str,
        battery: int | None,
        module_name: str,
    ) -> None:
        draw.rectangle(
            [0, 0, DISPLAY_WIDTH, theme.status_bar_h],
            fill=theme.status_bg,
        )

        font = _default_font(theme.font_size_sm)

        draw.text(
            (theme.padding_x, theme.padding_y),
            module_name,
            fill=theme.fg,
            font=font,
        )

        right_parts = []
        if battery is not None:
            right_parts.append(f"{battery}%")
        right_parts.append(time_str)
        right_text = "  ".join(right_parts)

        right_w = draw._draw.textlength(right_text, font=font)
        draw.text(
            (DISPLAY_WIDTH - right_w - theme.padding_x, theme.padding_y),
            right_text,
            fill=theme.muted,
            font=font,
        )
