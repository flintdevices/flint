from __future__ import annotations
from typing import TYPE_CHECKING, Literal

from pixie.font import load_font, load_icon_font
from pixie.i18n import N_, tr
from pixie.tokens import ERROR, STONE_500, STONE_700, STONE_800, SUCCESS, WARNING

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider

# Font Awesome battery glyphs (fa-solid-900.ttf)
_FA_BATTERY = ["", "", "", "", ""]  # 0%→100%


_FA_BOLT = ""  # fa-bolt — charging indicator


def _charge_color(pct: int, charging: bool = False) -> tuple[int, int, int]:
    if charging or pct > 60:
        return SUCCESS
    if pct > 20:
        return WARNING
    return ERROR


# Shown next to the module name when the active screen has help (`h` key).
HELP_MARKER = N_("h:help")


class StatusBar:
    @staticmethod
    def _draw_battery_pct(
        draw: "RenderTarget", theme: "ThemeProvider", battery: int, right_x: int, charging: bool = False,
    ) -> int:
        """Draw a battery outline with the percentage inside. Returns width used."""
        pct = max(0, min(100, battery))
        font = load_font(10)
        label = str(pct)
        body_w, body_h, term_w = 30, 12, 2
        total_w = body_w + term_w
        body_x = right_x - total_w
        y = (theme.status_bar_h - body_h) // 2
        base = _charge_color(pct, charging)
        color = tuple(int(c * 0.55 + b * 0.45) for c, b in zip(STONE_800, base))  # dimmed so white text stays legible

        # Terminal bump + body
        th = 5
        ty = y + (body_h - th) // 2
        draw.rectangle([(body_x + body_w, ty), (body_x + total_w - 1, ty + th - 1)], fill=STONE_500)
        draw.rectangle([(body_x, y), (body_x + body_w - 1, y + body_h - 1)], fill=STONE_800, outline=STONE_500, width=1)

        # Proportional fill inside the outline
        inner_w = body_w - 4
        fw = max(1 if pct > 0 else 0, inner_w * pct // 100)
        if fw:
            draw.rectangle([(body_x + 2, y + 2), (body_x + 1 + fw, y + body_h - 3)], fill=color)

        # Percentage centered, always white
        tw = int(draw.textlength(label, font=font))
        tx = body_x + (body_w - tw) // 2
        ty_text = y + (body_h - 10) // 2 - 1
        draw.text((tx, ty_text), label, fill=(255, 255, 255), font=font)

        left_edge = body_x
        if charging:
            icon_font = load_icon_font(theme.font_size_sm)
            glyph_w = int(draw.textlength(_FA_BOLT, font=icon_font))
            gx = body_x - glyph_w - 2
            draw.text((gx, theme.padding_y), _FA_BOLT, fill=SUCCESS, font=icon_font)
            left_edge = gx

        return right_x - left_edge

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
        battery_style: Literal["text", "icon", "icon_pct"] = "icon_pct",
        help_hint: bool = False,
        charging: bool = False,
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

        title = module_name.upper()
        draw.text(
            (theme.padding_x, theme.padding_y),
            title,
            fill=theme.fg,
            font=font,
        )

        # Help marker (ADR-0022): the active screen has help on the `h` key.
        if help_hint:
            title_w = int(draw.textlength(title, font=font))
            draw.text(
                (theme.padding_x + title_w + theme.padding_x, theme.padding_y),
                tr(HELP_MARKER),
                fill=theme.muted,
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
            if battery_style == "icon_pct":
                right_x -= self._draw_battery_pct(draw, theme, battery, right_x, charging)
            elif battery_style == "icon":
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
