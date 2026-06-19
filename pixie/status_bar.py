from __future__ import annotations
from typing import TYPE_CHECKING

from pixie.font import load_font, load_icon_font
from pixie.tokens import STONE_700, SUCCESS

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider


class StatusBar:
    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        theme: "ThemeProvider",
        *,
        time_str: str,
        battery: int | None,
        module_name: str,
        status_icons: list[str] | None = None,
    ) -> None:
        w = img.width
        draw.rectangle(
            [0, 0, w, theme.status_bar_h],
            fill=theme.status_bg,
        )
        draw.line(
            [0, theme.status_bar_h, w, theme.status_bar_h],
            fill=STONE_700,
            width=1,
        )

        font = load_font(theme.font_size_sm)

        draw.text(
            (theme.padding_x, theme.padding_y),
            module_name.upper(),
            fill=theme.fg,
            font=font,
        )

        right_parts = []
        if battery is not None:
            right_parts.append(f"{battery}%")
        right_parts.append(time_str)
        right_text = "  ".join(right_parts)

        right_w = draw.textlength(right_text, font=font)
        draw.text(
            (w - right_w - theme.padding_x, theme.padding_y),
            right_text,
            fill=theme.muted,
            font=font,
        )

        if status_icons:
            icon_font = load_icon_font(theme.font_size_sm)
            glyph_w = theme.font_size_sm
            x = int(w - right_w - theme.padding_x)
            for glyph in reversed(status_icons):
                x -= glyph_w + theme.padding_x
                draw.text(
                    (x, theme.padding_y),
                    glyph,
                    fill=SUCCESS,
                    font=icon_font,
                )
