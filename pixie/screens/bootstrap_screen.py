from __future__ import annotations

from enum import Enum, auto
from typing import TYPE_CHECKING, Any

from PIL import Image

from pixie.font import load_font
from pixie.key_hints import render_key_hints, HINT_H
from pixie.layout import text_row_height
from pixie.tokens import (
    VOID, BG_SECONDARY, STONE_700, TEXT_PRIMARY, TEXT_MUTED, CYAN_500, ERROR, WARNING,
    TEXT_SIZE,
)
from pixie.i18n import tr

if TYPE_CHECKING:
    from pixie.render_target import RenderTarget

BOOTSTRAP_DURATION: float = 2.0

# Deps-screen header is a custom bar (TEXT_SIZE["sm"] text row starting at
# y=4, like rich_output_screen's); the deps list uses TEXT_SIZE["xs"] rows.
# Both derived from font metrics (ADR-0020).
_HEADER_H = 4 + text_row_height(TEXT_SIZE["sm"])
_PAD_X = 4
_PAD_Y = 2
_ROW_H = text_row_height(TEXT_SIZE["xs"])


class _State(Enum):
    SPLASH = auto()
    ERROR = auto()
    WARN = auto()


class BootstrapScreen:
    done: bool
    aborted: bool

    def __init__(
        self,
        missing_required: list[Any],
        missing_optional: list[Any],
        *,
        version: str = "",
        mascot: Any = None,
    ) -> None:
        self._missing_required = missing_required
        self._missing_optional = missing_optional
        self._version = version
        self._mascot = mascot
        self._elapsed = 0.0
        self._state = _State.SPLASH
        self._scroll = 0
        self.done = False
        self.aborted = False
        self._canvas_h: int = 170  # updated on each render() call

    @property
    def splash_done(self) -> bool:
        return self._elapsed >= BOOTSTRAP_DURATION

    def tick(self, dt: float) -> None:
        if self._state is not _State.SPLASH:
            return
        self._elapsed += dt
        if self._elapsed >= BOOTSTRAP_DURATION:
            self._advance_from_splash()

    def on_key(self, key: str) -> None:
        if self._state is _State.SPLASH:
            return

        if key == "BACK":
            self.aborted = True
            return

        if key == "OK":
            if self._state is _State.ERROR:
                if self._missing_optional:
                    self._state = _State.WARN
                    self._scroll = 0
                else:
                    self.done = True
            elif self._state is _State.WARN:
                self.done = True
            return

        if key == "UP":
            self._scroll = max(0, self._scroll - 1)
        elif key == "DOWN":
            deps = self._current_deps()
            max_scroll = max(0, len(deps) - self._visible_rows(self._canvas_h))
            self._scroll = min(max_scroll, self._scroll + 1)

    def render(self, draw: "RenderTarget", img: Image.Image, theme: Any = None) -> None:
        w, h = img.width, img.height
        self._canvas_h = h
        draw.rectangle([(0, 0), (w, h)], fill=VOID)

        if self._state is _State.SPLASH:
            self._render_splash(draw, img, w, h)
        else:
            self._render_deps(draw, img, w, h)

    def _advance_from_splash(self) -> None:
        if self._missing_required:
            self._state = _State.ERROR
            self._scroll = 0
        elif self._missing_optional:
            self._state = _State.WARN
            self._scroll = 0
        else:
            self.done = True

    def _current_deps(self) -> list[Any]:
        if self._state is _State.ERROR:
            return self._missing_required
        return self._missing_optional

    def _visible_rows(self, canvas_h: int = 170) -> int:
        content_h = canvas_h - _HEADER_H - _PAD_Y - HINT_H - _PAD_Y
        return max(1, content_h // _ROW_H)

    def _render_splash(self, draw: "RenderTarget", img: Image.Image, w: int, h: int) -> None:
        font_xl = load_font(TEXT_SIZE["xl"])
        font_xs = load_font(TEXT_SIZE["xs"])

        mascot_h = 0
        if self._mascot is not None:
            try:
                mascot_h = self._mascot.size[1]
            except Exception:
                mascot_h = 0

        title_h = 26
        version_h = 14
        gap = 6
        total_h = title_h + gap + mascot_h + (gap if mascot_h else 0) + version_h
        y = (h - total_h) // 2

        title = "FLINT"
        try:
            tw = int(draw.textlength(title, font=font_xl))
        except Exception:
            tw = len(title) * 12
        draw.text(((w - tw) // 2, y), title, font=font_xl, fill=CYAN_500)
        y += title_h + gap

        if self._mascot is not None:
            try:
                mw, mh = self._mascot.size
                mx = (w - mw) // 2
                bg = Image.new("RGB", img.size, VOID)
                bg.paste(self._mascot, (mx, y), self._mascot)
                img.paste(bg, (0, 0))
                y += mh + gap
            except Exception:
                pass

        if self._version:
            ver_text = f"v{self._version}"
            try:
                vw = int(draw.textlength(ver_text, font=font_xs))
            except Exception:
                vw = len(ver_text) * 6
            draw.text(((w - vw) // 2, y), ver_text, font=font_xs, fill=TEXT_MUTED)

    def _render_deps(self, draw: "RenderTarget", img: Image.Image, w: int, h: int) -> None:
        font_sm = load_font(TEXT_SIZE["sm"])
        font_xs = load_font(TEXT_SIZE["xs"])

        is_error = self._state is _State.ERROR
        header_color = ERROR if is_error else WARNING
        header_text = "MISSING REQUIRED DEPS" if is_error else "OPTIONAL DEPS MISSING"

        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        draw.text((_PAD_X, 4), header_text, font=font_sm, fill=header_color)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)

        deps = self._current_deps()
        content_top = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y
        y = content_top
        visible = self._visible_rows(h)

        for dep in deps[self._scroll: self._scroll + visible]:
            if y + _ROW_H > content_bottom:
                break
            name = getattr(dep, "name", str(dep))
            draw.text((_PAD_X, y + 1), f"  {name}", font=font_xs, fill=TEXT_PRIMARY)
            y += _ROW_H

        hints = [("OK", tr("Continue")), ("ESC", tr("Exit"))]
        render_key_hints(draw, img, hints=hints)
