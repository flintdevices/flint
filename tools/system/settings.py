from __future__ import annotations

from PIL import Image

from flint.core.prefs import Prefs, PrefsStore
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.ui.screens.form_screen_base import FormRow, FormScreenBase

_THEME_CHOICES = ["dark-cyan", "dark-green", "light", "flipper"]
_MENU_CHOICES = ["carousel", "list"]

_ROWS = [
    FormRow("theme", "Theme", "enum", _THEME_CHOICES[0], choices=_THEME_CHOICES),
    FormRow("menu_mode", "Menu", "enum", _MENU_CHOICES[0], choices=_MENU_CHOICES),
]


@flint_tool
class SettingsTool(FormScreenBase):
    id = "settings"
    name = "Settings"
    category = "System"
    icon = chr(0xF013)  # fa-gear

    def __init__(self) -> None:
        super().__init__("SETTINGS", list(_ROWS), button_label="SAVE")

    def init(self, ctx) -> None:
        prefs = PrefsStore.load()
        self._set_rows([
            FormRow("theme", "Theme", "enum", prefs.theme, choices=_THEME_CHOICES),
            FormRow("menu_mode", "Menu", "enum", prefs.menu_mode, choices=_MENU_CHOICES),
        ])

    def deinit(self, ctx) -> None:
        pass

    def on_key(self, ctx, key: str) -> str | None:  # type: ignore[override]
        if key == "OK" and not self.at_button:
            # OK on a row is not supported (enum rows use LEFT/RIGHT) — ignore
            pass
        result = super().on_key(key)
        if result == "SUBMIT":
            PrefsStore.save(Prefs(
                theme=self.values["theme"],
                menu_mode=self.values["menu_mode"],
            ))
            return "RELOAD"
        if result == "BACK":
            return "BACK"
        return None

    def _key_hints(self) -> list[tuple[str, str]]:
        return [("▲▼", "Move"), ("◄ ►", "Change"), ("OK", "Save"), ("BACK", "Cancel")]

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        super().render(draw, img, theme)
