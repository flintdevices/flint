from __future__ import annotations

from flint.core.prefs import Prefs, PrefsStore
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from pixie.screens.list_menu_screen import ListItem, ListMenuScreen

_THEME_CHOICES = ["dark-cyan", "dark-green", "light", "flipper"]
_MENU_CHOICES = ["carousel", "list"]


@flint_tool
class SettingsTool:
    id = "settings"
    name = "Settings"
    category = "System"
    icon = chr(0xF013)  # fa-gear

    def __init__(self) -> None:
        self._theme = _THEME_CHOICES[0]
        self._menu_mode = _MENU_CHOICES[0]
        self._screen: ListMenuScreen | None = None

    def _build_screen(self) -> ListMenuScreen:
        items = [
            ListItem(
                label="Theme",
                choices=_THEME_CHOICES,
                value=self._theme,
                on_change=self._on_theme_change,
            ),
            ListItem(
                label="Menu",
                choices=_MENU_CHOICES,
                value=self._menu_mode,
                on_change=self._on_menu_change,
            ),
        ]
        return ListMenuScreen(items=items, on_select=lambda i: None, module_name="Settings")

    def _on_theme_change(self, value: str) -> None:
        self._theme = value

    def _on_menu_change(self, value: str) -> None:
        self._menu_mode = value

    def init(self, ctx) -> None:
        prefs = PrefsStore.load()
        self._theme = prefs.theme
        self._menu_mode = prefs.menu_mode
        self._screen = self._build_screen()

    def deinit(self, ctx) -> None:
        pass

    def on_key(self, ctx, key: str) -> str | None:
        if self._screen is None:
            return None
        if key == "BACK":
            PrefsStore.save(Prefs(theme=self._theme, menu_mode=self._menu_mode))
            return "RELOAD"
        self._screen.on_key(key)
        return None

    def render(self, draw: ScaledDraw, img, theme=None) -> None:
        if self._screen is None:
            return
        from flint.ui.theme import Theme
        self._screen.render(draw, img, theme if theme is not None else Theme())
