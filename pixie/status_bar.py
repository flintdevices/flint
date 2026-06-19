from __future__ import annotations
from typing import TYPE_CHECKING, Literal

from pixie.font import load_font, load_icon_font
from pixie.tokens import STONE_700, SUCCESS

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider

# Font Awesome battery glyphs (fa-solid-900.ttf)
_FA_BATTERY = ["", "", "", "", ""]  # 0%→100%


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
        connectivity: list[str] | None = None,
        battery_style: Literal["text", "icon"] = "text",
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
        icon_font = load_icon_font(theme.font_size_sm)

        draw.text(
            (theme.padding_x, theme.padding_y),
            module_name.upper(),
            fill=theme.fg,
            font=font,
        )

        # Build right-side parts from right to left
        right_x = w - theme.padding_x

        # Time
        time_w = int(draw.textlength(time_str, font=font))
        right_x -= time_w
        draw.text((right_x, theme.padding_y), time_str, fill=theme.muted, font=font)
        right_x -= theme.padding_x

        # Battery
        if battery is not None:
            if battery_style == "icon":
                idx = min(4, battery * 5 // 100)
                glyph = _FA_BATTERY[idx]
                glyph_w = int(draw.textlength(glyph, font=icon_font))
                right_x -= glyph_w
                draw.text((right_x, theme.padding_y), glyph, fill=theme.fg, font=icon_font)
                right_x -= 2
                pct = f"{battery}%"
                pct_w = int(draw.textlength(pct, font=font))
                right_x -= pct_w
                draw.text((right_x, theme.padding_y), pct, fill=theme.muted, font=font)
            else:
                pct = f"{battery}%"
                pct_w = int(draw.textlength(pct, font=font))
                right_x -= pct_w
                draw.text((right_x, theme.padding_y), pct, fill=theme.muted, font=font)
            right_x -= theme.padding_x

        # Connectivity glyphs (rendered right-to-left, before battery)
        if connectivity:
            for glyph in reversed(connectivity):
                glyph_w = int(draw.textlength(glyph, font=icon_font))
                right_x -= glyph_w
                draw.text((right_x, theme.padding_y), glyph, fill=SUCCESS, font=icon_font)
                right_x -= 2

        # Legacy status_icons (FA glyphs from runtime services)
        if status_icons:
            for glyph in reversed(status_icons):
                glyph_w = int(draw.textlength(glyph, font=icon_font))
                right_x -= glyph_w
                draw.text((right_x, theme.padding_y), glyph, fill=SUCCESS, font=icon_font)
                right_x -= 2
