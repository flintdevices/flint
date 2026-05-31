from __future__ import annotations
from typing import TYPE_CHECKING

from flint.display.config import DISPLAY_WIDTH, ScaledDraw, _default_font
from flint.display.theme import STONE_700, SUCCESS, load_icon_font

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
        status_icons: list[str] | None = None,
    ) -> None:
        # Fixed header background (discrete)
        draw.rectangle(
            [0, 0, DISPLAY_WIDTH, theme.status_bar_h],
            fill=theme.status_bg,
        )
        # Subtle bottom border for the header
        draw.line(
            [0, theme.status_bar_h, DISPLAY_WIDTH, theme.status_bar_h],
            fill=STONE_700,
            width=1,
        )

        font = _default_font(theme.font_size_sm)

        # Module name (Title) on the left
        draw.text(
            (theme.padding_x, theme.padding_y),
            module_name.upper(),  # Technical/Firmware feel
            fill=theme.fg,
            font=font,
        )

        # Time and Battery on the right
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

        # Status icons (e.g. web server running) — rendered left of the time
        # FA glyph width is approximated as font_size_sm px (bbox unreliable for icon fonts)
        if status_icons:
            icon_font = load_icon_font(theme.font_size_sm)
            glyph_w = theme.font_size_sm
            x = int(DISPLAY_WIDTH - right_w - theme.padding_x)
            for glyph in reversed(status_icons):
                x -= glyph_w + theme.padding_x
                draw.text(
                    (x, theme.padding_y),
                    glyph,
                    fill=SUCCESS,
                    font=icon_font,
                )
