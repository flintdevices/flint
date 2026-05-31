from __future__ import annotations

from PIL import Image

from flint.core.prefs import Prefs, PrefsStore
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import TEXT_SIZE
from flint.ui.focus import FocusRing
from flint.ui.key_hints import render_key_hints
from flint.ui.widgets.select_field import SelectField

_HEADER_H = 18
_PAD_X = 6
_PAD_Y = 4

_THEME_CHOICES = ["dark-cyan", "dark-green", "light", "flipper"]
_MENU_CHOICES = ["carousel", "list"]

_ROWS = ["THEME", "MENU"]


@flint_tool
class SettingsTool:
    id = "settings"
    name = "Settings"
    category = "System"
    icon = chr(0xF013)  # fa-gear

    def __init__(self) -> None:
        self._prefs: Prefs = Prefs()
        self._focus: FocusRing = FocusRing(len(_ROWS))
        self._fields: list[SelectField] = []

    def init(self, ctx) -> None:
        self._prefs = PrefsStore.load()
        self._focus = FocusRing(len(_ROWS))
        self._fields = [
            SelectField(label="Theme", choices=_THEME_CHOICES, value=self._prefs.theme),
            SelectField(label="Menu", choices=_MENU_CHOICES, value=self._prefs.menu_mode),
        ]

    def deinit(self, ctx) -> None:
        pass

    def on_key(self, ctx, key: str) -> str | None:
        if key == "OK":
            self._prefs = Prefs(
                theme=self._fields[0].value,
                menu_mode=self._fields[1].value,
            )
            PrefsStore.save(self._prefs)
            return "RELOAD"
        if key == "BACK":
            return "BACK"
        if self._focus.wrap(key):
            return None
        self._fields[self._focus.index].on_key(key)
        # Keep _prefs in sync for test introspection
        self._prefs = Prefs(
            theme=self._fields[0].value,
            menu_mode=self._fields[1].value,
        )
        return None

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        from flint.ui.theme import Theme as _Theme
        t = theme or _Theme()
        w, h = img.width, img.height
        font_sm = _default_font(TEXT_SIZE["sm"])

        draw.rectangle([(0, 0), (w, h)], fill=t.bg)

        # Header
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=t.status_bg)
        draw.text((_PAD_X, 4), "SETTINGS", font=font_sm, fill=t.accent)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=t.muted, width=1)

        # Rows
        row_h = 22
        y = _HEADER_H + _PAD_Y + 6
        for i, field in enumerate(self._fields):
            focused = self._focus.is_focused(i)
            if focused:
                draw.rectangle([0, y - 2, w, y + row_h - 4], fill=t.muted)
            field.render(draw, img, rect=(_PAD_X, y, w - _PAD_X * 2, row_h - 4), focused=focused, accent=t.accent, muted=t.muted)
            y += row_h

        render_key_hints(
            draw, img,
            hints=[("OK", "Save"), ("◄ ►", "Change"), ("BACK", "Cancel")],
        )
