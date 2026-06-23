"""Flint adapter for pixie's generic BootstrapScreen.

Renders an animated procedural logo in the splash screen instead of a static PNG.
"""
from __future__ import annotations

from pixie.screens.bootstrap_screen import BootstrapScreen as _PixieBootstrapScreen, BOOTSTRAP_DURATION  # noqa: F401

from flint.display.config import _default_font
from flint.gotchi.logo import draw_flint_logo
from flint.ui.theme import Theme

_LOGO_H = 84
_FPS    = 20


class BootstrapScreen(_PixieBootstrapScreen):
    """BootstrapScreen with animated Flint logo in the splash screen."""

    def __init__(self, missing_required, missing_optional):
        # Deferred import avoids a circular dependency at module load time
        from flint.config import VERSION
        super().__init__(
            missing_required,
            missing_optional,
            version=VERSION,
            mascot=None,
        )
        self._theme: Theme = Theme()

    def render(self, draw, img, theme=None) -> None:
        self._theme = theme or Theme()
        super().render(draw, img, theme)

    def _render_splash(self, draw, img, w: int, h: int) -> None:
        _t = self._theme
        font_xl = _default_font(_t.font_size_lg)
        font_xs = _default_font(_t.font_size_xs)

        title_h  = 26
        version_h = 14
        gap      = 6
        total_h  = title_h + gap + _LOGO_H + gap + version_h
        y        = (h - total_h) // 2

        title = "FLINT"
        try:
            tw = int(draw.textlength(title, font=font_xl))
        except Exception:
            tw = len(title) * 12
        draw.text(((w - tw) // 2, y), title, font=font_xl, fill=_t.accent)
        y += title_h + gap

        frame = int(self._elapsed * _FPS)
        draw_flint_logo(draw, w // 2, y + _LOGO_H // 2, frame)
        y += _LOGO_H + gap

        if self._version:
            ver_text = f"v{self._version}"
            try:
                vw = int(draw.textlength(ver_text, font=font_xs))
            except Exception:
                vw = len(ver_text) * 6
            draw.text(((w - vw) // 2, y), ver_text, font=font_xs, fill=_t.muted)
