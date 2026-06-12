from __future__ import annotations

import os

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.display.config import _default_font
from flint.display.theme import STONE_700
from flint.config import VERSION as _VERSION
from flint.ui.key_hints import render_key_hints, HINT_H

_HEADER_H = 18
_PAD_X = 6
_PAD_Y = 4
_REPO_URL = "github.com/flintdevices/flint"
_LICENSE = "GPL-3.0"
_DESCRIPTION = "Offensive security firmware"
_PLATFORM = "M5Stack CardputerZero"

_CONTRIBUTORS = [
    "Marivaldo Junior",
]

_LOGO_SIZE = 38
_TABS = ["INFO", "CONTRIB"]

_LOGO_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "flint", "assets", "images", "flint_icon.png"
)

_logo_cache: Image.Image | None = None


def _get_logo() -> Image.Image | None:
    global _logo_cache
    if _logo_cache is not None:
        return _logo_cache
    try:
        src = Image.open(os.path.normpath(_LOGO_PATH)).convert("RGBA")
        src = src.resize((_LOGO_SIZE, _LOGO_SIZE), Image.Resampling.LANCZOS)
        _logo_cache = src
        return _logo_cache
    except Exception:
        return None


@flint_tool
class AboutTool:
    id = "about"
    name = "About"
    category = "System"
    icon = chr(0xF05A)  # fa-circle-info

    def __init__(self) -> None:
        self._tab = 0

    def init(self, ctx) -> None:
        pass

    def deinit(self, ctx) -> None:
        pass

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        from flint.ui.theme import Theme
        _t = theme or Theme()
        w, h = img.width, img.height
        font_xs = _default_font(_t.font_size_xs)
        font_sm = _default_font(_t.font_size_sm)

        draw.rectangle([(0, 0), (w, h)], fill=_t.bg)

        # --- Header ---
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=_t.status_bg)
        draw.text((_PAD_X, 4), "ABOUT", font=font_sm, fill=_t.accent)

        # Tab dots centered
        total_w = len(_TABS) * 40
        tab_x = (w - total_w) // 2
        for i, label in enumerate(_TABS):
            active = i == self._tab
            color = _t.accent if active else _t.muted
            draw.text((tab_x + i * 40, 4), label, font=font_xs, fill=color)
            if active:
                dot_cx = tab_x + i * 40 + 10
                draw.rectangle(
                    [(dot_cx, _HEADER_H - 2), (dot_cx + 20, _HEADER_H - 1)],
                    fill=_t.accent,
                )

        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700, width=1)

        # --- Content ---
        content_top = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y

        if self._tab == 0:
            self._render_info(draw, img, content_top, content_bottom, font_sm, font_xs, _t)
        else:
            self._render_contributors(draw, img, content_top, content_bottom, font_sm, font_xs, _t)

        # --- Footer ---
        render_key_hints(draw, img, hints=[("◄ ►", "Switch"), ("BACK", "Exit")], text_color=_t.muted)

    def _render_info(
        self, draw: ScaledDraw, img: Image.Image,
        top: int, bottom: int,
        font_sm, font_xs,
        _t,
    ) -> None:
        logo = _get_logo()
        logo_x = _PAD_X
        logo_y = top + 4

        if logo is not None:
            img.paste(logo, (logo_x, logo_y), logo)

        text_x = logo_x + _LOGO_SIZE + _PAD_X + 4
        y = logo_y

        draw.text((text_x, y), "FLINT", font=font_sm, fill=_t.accent)
        y += _t.font_size_sm + 4

        draw.text((text_x, y), f"v{_VERSION}", font=font_sm, fill=_t.fg)
        y += _t.font_size_sm + 4

        draw.text((text_x, y), _PLATFORM, font=font_xs, fill=_t.muted)

        # Separator below logo area
        sep_y = logo_y + _LOGO_SIZE + 6
        draw.line([(0, sep_y), (img.width, sep_y)], fill=STONE_700, width=1)

        # Info rows
        rows = [
            ("Repo", _REPO_URL),
            ("License", _LICENSE),
            ("Desc", _DESCRIPTION),
        ]
        row_y = sep_y + _PAD_Y + 4
        row_h = 14
        for label, value in rows:
            draw.text((_PAD_X, row_y), label.upper(), font=font_xs, fill=_t.muted)
            draw.text((_PAD_X + 40, row_y), value, font=font_xs, fill=_t.fg)
            row_y += row_h

    def _render_contributors(
        self, draw: ScaledDraw, img: Image.Image,
        top: int, bottom: int,
        font_sm, font_xs,
        _t,
    ) -> None:
        y = top + 4
        draw.text((_PAD_X, y), "CONTRIBUTORS", font=font_sm, fill=_t.accent)
        y += _t.font_size_sm + 6

        draw.line([(0, y), (img.width, y)], fill=STONE_700, width=1)
        y += _PAD_Y + 2

        for name in _CONTRIBUTORS:
            if y + 12 > bottom:
                break
            draw.text((_PAD_X + 8, y), name, font=font_xs, fill=_t.fg)
            y += 14

    def on_key(self, ctx, key: str) -> str | None:
        if key == "LEFT":
            self._tab = (self._tab - 1) % len(_TABS)
        elif key == "RIGHT":
            self._tab = (self._tab + 1) % len(_TABS)
        elif key == "BACK":
            return "BACK"
        return None
